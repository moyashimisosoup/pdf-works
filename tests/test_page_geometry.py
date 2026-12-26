import multiprocessing as mp
from pathlib import Path
import pymupdf as fitz
import pytest
from pdf_works.core.page_geometry import geometry,export,preview
from pdf_works.core.source_registry import SourceRegistry
from pdf_works.workers.renderer import run_worker


def config(**kw):
    return dict(crop=[0,0,0,0],paper="A4",custom=[210,297],landscape=False,
                margin=10,mode="fit",percent=100,offset=[0,0],allow_clip=False,**{}) | kw


def test_geometry_math():
    size,clip,rect=geometry((400,600),config(crop=[10,20,10,20]))
    assert size[0]*25.4/72==pytest.approx(210)
    assert clip[0]*25.4/72==pytest.approx(10)
    assert rect[0]>=10*72/25.4-0.01
    with pytest.raises(ValueError):
        geometry((400,600),config(crop=[1000,0,0,0]))
    with pytest.raises(ValueError):
        geometry((400,600),config(mode="percent",percent=400))


def test_worker_geometry_mixed(tmp_path):
    a,b=tmp_path/"a.pdf",tmp_path/"b.pdf"
    for path,word in [(a,"ALPHA"),(b,"BETA")]:
        with fitz.open() as doc:
            p=doc.new_page(width=400,height=600)
            p.insert_text((100,200),word)
            doc.save(path)
    old=[p.read_bytes() for p in (a,b)]
    ctx=mp.get_context("spawn")
    requests,results=ctx.Queue(24),ctx.Queue(12)
    worker=ctx.Process(target=run_worker,args=(requests,results))
    worker.start()
    def send(op,**kw):
        requests.put(dict(op=op,id=1,generation=1,**kw))
        reply=results.get(timeout=25)
        assert reply["status"]=="ok",reply
        return reply
    try:
        send("open",path=str(a))
        send("add_sources",paths=[str(b)],remaining=100)
        options=dict(config=config(crop=[5,5,5,5]),pages=[(1,90),(0,0)],fine=[0,0])
        src=send("geometry_source",pages=[(1,90)],fine=[0])
        assert src["size_mm"][0]==pytest.approx(600*25.4/72,abs=.1)
        pre=send("geometry_preview",**(options|{"pages":[(1,90)],"fine":[0]}))
        assert pre["size_mm"][0]==pytest.approx(210,abs=.1)
        dest=tmp_path/"out.pdf"
        send("geometry_export",destination=str(dest),**options)
        with fitz.open(dest) as doc:
            assert len(doc)==2
            assert [p.get_text().strip() for p in doc]==["BETA","ALPHA"]
            assert doc[0].rect.width*25.4/72==pytest.approx(210,abs=.1)
        assert old==[p.read_bytes() for p in (a,b)]
        requests.put(dict(op="geometry_export",id=2,generation=1,destination=str(a),**options))
        assert results.get(timeout=25)["status"]=="error"
    finally:
        requests.put({"op":"stop"})
        worker.join(10)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        requests.close()
        results.close()
    assert worker.exitcode==0


def test_reject_outline_before_export(tmp_path):
    a=tmp_path/"a.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.set_toc([[1,"bookmark",1]])
        doc.save(a)
    reg=SourceRegistry()
    with fitz.open(a) as doc:
        reg.register_initial(a,doc)
    with pytest.raises(ValueError):
        export(reg,[(0,0)],[0],config(),tmp_path/"out.pdf")
    assert not (tmp_path/"out.pdf").exists()


def test_session_geometry_history_and_output(tmp_path):
    from pdf_works.core.page_edit import EditSession
    from pdf_works.core.page_geometry import session_source
    from pdf_works.core.export import save_edited_pdf
    import pymupdf as fitz
    source=tmp_path/"source.pdf"
    with fitz.open() as doc:
        for text in ("ONE","TWO"):
            doc.new_page(width=400,height=600).insert_text((100,150),text)
        doc.save(source)
    original=source.read_bytes()
    reg=SourceRegistry()
    with fitz.open(source) as doc: reg.register_initial(source,doc)
    model=EditSession(2)
    options=config(paper="A4",margin=10)
    model.set_geometry_many([0],options)
    assert model.geometry_snapshot()[1] is None
    options["margin"]=99
    assert model.geometry_snapshot()[0]["margin"]==10
    model.duplicate_many([0])
    assert model.geometry_snapshot()[1]==model.geometry_snapshot()[0]
    model.set_geometry_many([1],None)
    assert model.undo()
    assert model.geometry_snapshot()[1] is not None
    assert model.redo()
    assert model.geometry_snapshot()[1] is None
    target=tmp_path/"out.pdf"
    with session_source(reg,model.snapshot(),model.fine_snapshot(),model.geometry_snapshot()) as (path,pages,fine):
        save_edited_pdf(path,target,pages,fine)
    with fitz.open(target) as doc:
        assert [p.get_text().strip() for p in doc]==["ONE","ONE","TWO"]
        assert doc[0].rect.width==pytest.approx(210*72/25.4,abs=.1)
        assert doc[1].rect.width==pytest.approx(400)
    assert source.read_bytes()==original


def test_worker_session_geometry_render_save_split(tmp_path):
    from pdf_works.workers.renderer import render_region
    a=tmp_path/"one.pdf"
    with fitz.open() as doc:
        for size,word in [((400,600),"FIRST"),((120,150),"SECOND")]:
            doc.new_page(width=size[0],height=size[1]).insert_text((20,35),word)
        doc.save(a)
    original=a.read_bytes()
    ctx=mp.get_context("spawn")
    requests,results=ctx.Queue(24),ctx.Queue(12)
    worker=ctx.Process(target=run_worker,args=(requests,results))
    worker.start()
    def send(op,expected="ok",**kw):
        requests.put(dict(op=op,id=1,generation=1,**kw))
        reply=results.get(timeout=30)
        assert reply["status"]==expected,reply
        return reply
    try:
        send("open",path=str(a))
        pages=[(0,0),(1,0)]
        cfg=config(paper="A4",margin=12,crop=[0,0,0,0])
        send("geometry_validate",pages=pages,fine=[0,0],config=cfg,context_pages=pages)
        send("geometry_validate",expected="error",pages=pages,fine=[0,0],
             config=config(crop=[50,0,0,0]),context_pages=pages)
        clip=(0,0,595,842)
        pre=send("render",page=0,rotation=0,fine=0,geometry=cfg,clip=clip,scale=1)["image"]
        assert pre["width"]==595
        dest=tmp_path/"session.pdf"
        send("export",path=str(a),destination=str(dest),pages=pages,
             fine_angles=[0,0],geometries=[cfg,None])
        with fitz.open(dest) as saved:
            after=render_region(saved,0,clip,1)
            assert pre==after
            assert saved[0].get_text().strip()=="FIRST"
            assert saved[1].get_text().strip()=="SECOND"
            assert saved[1].rect.width==120
        chosen=tmp_path/"selected.pdf"
        send("extract_selected",destination=str(chosen),pages=[(0,0)],geometries=[cfg])
        with fitz.open(chosen) as selected:
            assert selected[0].rect.width==pytest.approx(210*72/25.4,abs=.1)
        folder=tmp_path/"parts"
        folder.mkdir()
        reply=send("split_groups",destination_dir=str(folder),pages=pages,
                   geometries=[cfg,None],prefix="session",mode="fixed",size=1)
        assert reply["count"]==2
        for file,width in zip(reply["files"],(210*72/25.4,120)):
            with fitz.open(file) as part: assert part[0].rect.width==pytest.approx(width,abs=.1)
        assert a.read_bytes()==original
    finally:
        requests.put({"op":"stop"})
        worker.join(10)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        requests.close()
        results.close()
    assert worker.exitcode==0


def test_shown_pages_are_built_once_until_something_changes(tmp_path,monkeypatch):
    from pdf_works.core import page_geometry as g
    path=tmp_path/"a.pdf"
    with fitz.open() as doc:
        for i in range(4):
            doc.new_page(width=400,height=600).insert_text((100,200),f"PAGE{i}")
        doc.save(path)
    registry=SourceRegistry()
    with fitz.open(path) as doc:
        registry.register_initial(path,doc)
    built=[]
    original=g.single_page
    monkeypatch.setattr(g,"single_page",lambda *a: built.append(a[1:]) or original(*a))
    shown=g.EditedPages(limit=2)
    def text(page,fine=0,keep=True,**kw):
        return shown.draw(registry,page,fine,config(**kw),lambda d:(len(d),d[0].get_text().strip()),keep=keep)
    assert text((0,0))==text((0,0))==(1,"PAGE0") and len(built)==1
    # Every setting that changes the picture builds it again.
    text((0,90)); text((0,0),fine=5); text((0,0),margin=5)
    assert len(built)==4 and len(shown._pages)==2
    text((0,0),margin=5)
    assert len(built)==4
    # A thumbnail neither stays nor pushes the shown page out.
    assert text((1,0),keep=False)==(1,"PAGE1") and len(built)==5
    text((0,0),margin=5)
    assert len(built)==5
    documents=list(shown._pages.values())
    shown.clear()
    assert all(d.is_closed for d in documents) and not shown._pages
    text((0,0))
    with fitz.open() as doc:
        doc.new_page().insert_text((100,200),"CHANGED")
        doc.save(path)
    with pytest.raises(ValueError,match="変更されました"):
        text((0,0))
