import pytest
from pdf_works.core.printing import placement,pixel_budget,PRINT_DPI,PREVIEW_DPI


def test_print_fit_centers_and_preserves_proportions():
    assert placement((200,400),(300,300),"fit")==pytest.approx((75,0,150,300))
    assert placement((200,100),(300,300),"actual")==pytest.approx((50,100,200,100))


def test_print_actual_rejects_clipping():
    with pytest.raises(ValueError):
        placement((301,100),(300,300),"actual")


@pytest.mark.parametrize("size",[(0,100),(float("nan"),100),(float("inf"),100)])
def test_print_invalid_size(size):
    with pytest.raises(ValueError):
        placement(size,(300,300),"fit")


def test_print_pixel_budget():
    rect=placement((595,842),(595,842),"actual")
    assert pixel_budget(rect,PRINT_DPI)>pixel_budget(rect,PREVIEW_DPI)
    with pytest.raises(ValueError):
        pixel_budget((0,0,14400,14400),PRINT_DPI)


def test_print_edited_snapshot(tmp_path):
    import pymupdf as fitz
    from pdf_works.core.source_registry import SourceRegistry
    from pdf_works.core.printing import inspect_print, render_print
    src=tmp_path/"artificial.pdf"
    with fitz.open() as doc:
        doc.new_page(width=200,height=400)
        p=doc.new_page(width=400,height=200)
        p.draw_rect(fitz.Rect(20,20,80,80),color=(0,0,0),fill=(0,0,0))
        doc.save(src)
    original=src.read_bytes()
    registry=SourceRegistry()
    with fitz.open(src) as doc:
        registry.register_initial(src,doc)
    pages=[(1,0),(0,0)]
    plans=inspect_print(registry,pages,[0,0],[None,None],(300,300),"fit")
    assert plans[0]==pytest.approx((0,75,300,150))
    assert plans[1]==pytest.approx((75,0,150,300))
    result=render_print(registry,[pages[0]],[0],[None],(300,300),"fit",PREVIEW_DPI)
    assert result["rect"]==pytest.approx(plans[0])
    assert result["image"]["width"]==400
    assert result["image"]["height"]==200
    assert len(result["image"]["samples"])==result["image"]["stride"]*200
    assert src.read_bytes()==original


def test_auto_orientation_fits_both_shapes():
    from pdf_works.core.printing import choose_placement
    areas=[(300,500),(500,300)]
    assert choose_placement((100,200),areas,"fit")[1]==0
    assert choose_placement((200,100),areas,"fit")[1]==1
    assert choose_placement((400,200),areas,"actual")[1]==1
    assert choose_placement((100,100),areas,"fit")[1]==0
    with pytest.raises(ValueError):
        choose_placement((600,600),areas,"actual")
