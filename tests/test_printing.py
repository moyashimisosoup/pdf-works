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
