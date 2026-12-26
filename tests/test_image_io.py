import multiprocessing as mp
import pymupdf as fitz
import pytest
from pdf_works.core.image_io import export_images,images_to_pdf
from pdf_works.core.source_registry import SourceRegistry
from pdf_works.workers.renderer import run_worker


def sample(path):
    with fitz.open() as doc:
        for width,height,word in [(144,216,"FIRST"),(216,144,"SECOND")]:
            doc.new_page(width=width,height=height).insert_text((20,40),word)
        doc.save(path)


def test_image_roundtrip_and_existing_file(tmp_path):
    src=tmp_path/"sample.pdf"
    sample(src)
    old=src.read_bytes()
    reg=SourceRegistry()
    with fitz.open(src) as doc: reg.register_initial(src,doc)
    paths=export_images(reg,[(1,90),(0,0)],[0,0],[None,None],[1,3],tmp_path,"sample","png",150)
    assert [p.name for p in paths]==["sample_0001.png","sample_0003.png"]
    pix=fitz.Pixmap(str(paths[0]))
    assert (pix.width,pix.height)==(300,450)
    with pytest.raises(FileExistsError):
        export_images(reg,[(1,90)],[0],[None],[1],tmp_path,"sample","png",150)
    jpg=export_images(reg,[(0,0)],[0],[None],[1],tmp_path,"sample","jpg",150,85)
    assert jpg[0].read_bytes().startswith(b"\xff\xd8")
    before=[p.read_bytes() for p in paths+jpg]
    target=tmp_path/"images.pdf"
    assert images_to_pdf([jpg[0],paths[0]],target,"A4","auto",10,300)==2
    with fitz.open(target) as doc:
        assert all(p.get_images() for p in doc)
        assert doc[0].rect.width==pytest.approx(210*72/25.4,abs=.1)
    with pytest.raises(ValueError):
        images_to_pdf(paths,target)
    assert before==[p.read_bytes() for p in paths+jpg]
    assert old==src.read_bytes()


def test_worker_image_conversion_geometry(tmp_path):
    src=tmp_path/"sample.pdf"
    sample(src)
    ctx=mp.get_context("spawn")
    q,r=ctx.Queue(24),ctx.Queue(12)
    proc=ctx.Process(target=run_worker,args=(q,r))
    proc.start()
    def send(op,**kw):
        q.put(dict(op=op,id=1,generation=1,**kw))
        reply=r.get(timeout=30)
        assert reply["status"]=="ok",reply
        return reply
    try:
        send("open",path=str(src))
        cfg=dict(crop=[0,0,0,0],paper="A4",custom=[210,297],landscape=False,
                 margin=10,mode="fit",percent=100,offset=[0,0],allow_clip=False)
        reply=send("export_images",pages=[(0,0)],fine_angles=[0],geometries=[cfg],
                   rows=[2],directory=str(tmp_path),prefix="edited",fmt="png",dpi=150,quality=90)
        pix=fitz.Pixmap(reply["files"][0])
        assert (pix.width,pix.height)==(1241,1754)
        target=tmp_path/"import.pdf"
        send("images_to_pdf",paths=reply["files"],destination=str(target),
             paper="image",orientation="auto",margin=0,dpi=150)
        with fitz.open(target) as doc:
            assert doc[0].rect.width==pytest.approx(pix.width*72/150,abs=.1)
    finally:
        q.put({"op":"stop"})
        proc.join(10)
        if proc.is_alive(): proc.terminate(); proc.join(3)
        q.close(); r.close()
    assert proc.exitcode==0


def test_oversized_image_header_rejected(tmp_path):
    import struct
    from pdf_works.core.image_io import image_dimensions
    path=tmp_path/"huge.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+b"\x00\x00\x00\rIHDR"+struct.pack(">II",100000,100000))
    with pytest.raises(ValueError,match="画素数"):
        image_dimensions(path)
    with pytest.raises(ValueError,match="画素数"):
        images_to_pdf([path],tmp_path/"out.pdf")
    assert not (tmp_path/"out.pdf").exists()
