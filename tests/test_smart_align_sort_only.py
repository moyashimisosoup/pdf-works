import pytest

np=pytest.importorskip("numpy")
cv2=pytest.importorskip("cv2")
fitz=pytest.importorskip("pymupdf")
from pdf_works.core.smart_align.sort_only import inventory, page_preview, analyze, export_sorted, find_boxes


def test_boxes_and_reference_free_sort(tmp_path):
    gray=np.full((720,520),255,np.uint8)
    cv2.rectangle(gray,(40,45),(140,100),0,2)
    cv2.rectangle(gray,(165,45),(265,100),0,2)
    boxes=find_boxes(gray)
    assert len(boxes)>=2
    assert any(r[0]<.12<r[2] and r[1]<.10<r[3] for r in boxes)
    source=tmp_path/"source.pdf"; dest=tmp_path/"sorted.pdf"
    with fitz.open() as d:
        for n,rotation,size in ((12,90,(520,720)),(3,0,(500,700)),(8,180,(520,720))):
            page=d.new_page(width=size[0],height=size[1])
            page.insert_text((40,100),str(n))
            page.draw_rect(fitz.Rect(35,60,100,125))
            page.set_rotation(rotation)
        d.save(source)
    original=source.read_bytes()
    report=inventory([source])
    data=page_preview([source],report,0,(.05,.05,.4,.4))
    assert data["crop"]["width"]<data["image"]["width"]
    assert len(analyze([source],report,(.05,.05,.4,.4)))==3
    assert all(r["text"] is None for r in analyze([source],report,(.05,.05,.4,.4)))
    reviews=[{"number":n,"confirmed":True} for n in (12,3,8)]
    with pytest.raises(ValueError):
        export_sorted([source],report,[dict(r,confirmed=False) for r in reviews],dest)
    with pytest.raises(ValueError):
        export_sorted([source],report,[dict(r,number=1) for r in reviews],dest)
    with pytest.raises(ValueError):
        export_sorted([source],report,reviews,source)
    assert not dest.exists()
    export_sorted([source],report,reviews,dest)
    with fitz.open(source) as src, fitz.open(dest) as out:
        assert len(out)==3
        for i,j in enumerate((1,2,0)):
            assert out[i].get_text()==src[j].get_text()
            assert out[i].rotation==src[j].rotation
            assert out[i].rect==src[j].rect
            assert out[i].get_pixmap().samples==src[j].get_pixmap().samples
    assert source.read_bytes()==original
    with pytest.raises(ValueError):
        export_sorted([source],report,reviews,dest)


def test_changed_source_is_refused(tmp_path):
    path=tmp_path/"source.pdf"
    with fitz.open() as d:
        d.new_page(); d.save(path)
    report=inventory([path])
    with fitz.open(path) as d:
        d[0].insert_text((30,30),"changed")
        d.saveIncr()
    with pytest.raises(ValueError):
        page_preview([path],report,0)
    with pytest.raises(ValueError):
        export_sorted([path],report,[{"number":1,"confirmed":True}],tmp_path/"out.pdf")


@pytest.mark.parametrize("kind, reason", [("broken","開けません"),("missing","見つかりません"),
                                          ("locked","パスワード"),("outline","しおり")])
def test_refused_file_is_named_with_the_reason(tmp_path,kind,reason):
    path=tmp_path/"answer.pdf"
    if kind=="broken":
        path.write_bytes(b"not a pdf")
    elif kind!="missing":
        with fitz.open() as d:
            d.new_page()
            if kind=="outline":
                d.set_toc([[1,"x",1]])
            d.save(path,**(dict(encryption=fitz.PDF_ENCRYPT_AES_256,user_pw="u",owner_pw="o") if kind=="locked" else {}))
    with pytest.raises(ValueError,match=reason) as caught:
        inventory([path])
    assert "answer.pdf" in str(caught.value)


def test_shared_image_is_written_once(tmp_path):
    source=tmp_path/"s.pdf"; dest=tmp_path/"d.pdf"
    noise=np.random.default_rng(1).integers(0,256,(400,400,3),np.uint8)
    image=cv2.imencode(".png",noise)[1].tobytes()
    with fitz.open() as d:
        xref=0
        for _ in range(20):
            xref=d.new_page().insert_image(fitz.Rect(0,0,200,200),stream=image,xref=xref)
        d.save(source,garbage=3,deflate=True)
    reviews=[{"number":20-i,"confirmed":True} for i in range(20)]
    export_sorted([source],inventory([source]),reviews,dest)
    assert dest.stat().st_size<source.stat().st_size*1.2


def test_touched_but_identical_source_is_still_accepted(tmp_path):
    import os
    path=tmp_path/"source.pdf"
    with fitz.open() as d:
        d.new_page(); d.save(path)
    report=inventory([path]); os.utime(path,(10**9,10**9))
    from pdf_works.core.smart_align.sort_only import page_images
    assert set(page_images([path],report,[0]))=={0}
    export_sorted([path],report,[{"number":1,"confirmed":True}],tmp_path/"out.pdf")
