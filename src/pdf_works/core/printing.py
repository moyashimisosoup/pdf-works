"""Shared physical print placement and bounded worker rasterization."""
from contextlib import contextmanager
from math import ceil, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from .page_geometry import session_source
from .export import save_edited_pdf

MAX_PAGES = 500
MAX_PIXELS = 30_000_000
MAX_TOTAL_PIXELS = 500_000_000
PRINT_DPI = 300
PREVIEW_DPI = 96


def placement(size, area, mode):
    """Center a page in the printable area; all units are PDF points."""
    w, h = size
    aw, ah = area
    if any(not isfinite(v) or not 0 < v <= 14400 for v in (w,h,aw,ah)):
        raise ValueError("用紙または印刷可能領域の寸法が不正です")
    if mode not in ("fit", "actual"):
        raise ValueError("印刷倍率の指定が不正です")
    scale = min(aw/w, ah/h) if mode == "fit" else 1.0
    # Allow tiny floating point rounding, not intentional cropping.
    if w*scale > aw+0.01 or h*scale > ah+0.01:
        raise ValueError("原寸では印刷可能領域に収まりません。用紙に合わせる設定を選択してください")
    tw, th = min(aw,w*scale), min(ah,h*scale)
    return ((aw-tw)/2, (ah-th)/2, tw, th)


def pixel_budget(rect, dpi):
    if dpi not in (PREVIEW_DPI, PRINT_DPI):
        raise ValueError("印刷解像度が不正です")
    _, _, w, h = rect
    count = ceil(w*dpi/72)*ceil(h*dpi/72)
    if count > MAX_PIXELS:
        raise ValueError("印刷画素数の上限を超えます")
    return count


@contextmanager
def edited_document(registry, pages, fine, configs):
    import fitz
    if not 1 <= len(pages) <= MAX_PAGES or len(fine)!=len(pages) or len(configs)!=len(pages):
        raise ValueError("印刷対象は1〜500ページです")
    with TemporaryDirectory(prefix="pdfworks-print-") as folder:
        stage = Path(folder)/"edited.pdf"
        with session_source(registry,pages,fine,configs) as (src,specs,ticks):
            save_edited_pdf(src,stage,specs,fine_angles=ticks)
        with fitz.open(stage) as doc:
            if len(doc)!=len(pages):
                raise RuntimeError("印刷ページ数が一致しません")
            yield doc


def choose_placement(size, areas, mode):
    """Choose greatest fitted scale, preferring the driver's initial orientation on ties."""
    choices = []
    for i, area in enumerate(areas):
        try:
            rect = placement(size,area,mode)
        except ValueError:
            continue
        choices.append((rect[2]/size[0], -i, rect))
    if not choices:
        raise ValueError("いずれの用紙方向でも印刷可能領域に収まりません")
    _, negative_index, rect = max(choices)
    return rect, -negative_index


def inspect_print_choices(registry,pages,fine,configs,areas,mode):
    if not 1 <= len(areas) <= 2:
        raise ValueError("用紙方向の指定が不正です")
    with edited_document(registry,pages,fine,configs) as doc:
        result=[choose_placement((p.rect.width,p.rect.height),areas,mode) for p in doc]
        plans=[rect for rect,_ in result]
        if sum(pixel_budget(rect,PRINT_DPI) for rect in plans)>MAX_TOTAL_PIXELS:
            raise ValueError("印刷の合計画素数上限を超えます。対象ページを減らしてください")
        return plans,[i for _,i in result]


def inspect_print(registry,pages,fine,configs,area,mode):
    """Validate every edited page before offering the print confirmation."""
    with edited_document(registry,pages,fine,configs) as doc:
        plans = [placement((p.rect.width,p.rect.height),area,mode) for p in doc]
        if sum(pixel_budget(rect,PRINT_DPI) for rect in plans)>MAX_TOTAL_PIXELS:
            raise ValueError("印刷の合計画素数上限を超えます。対象ページを減らしてください")
        return plans


def render_print(registry,pages,fine,configs,area,mode,dpi):
    """Render one edited page at target physical size, never the whole job."""
    import fitz
    if len(pages)!=1:
        raise ValueError("印刷描画は1ページずつ行います")
    with edited_document(registry,pages,fine,configs) as doc:
        p=doc[0]
        rect=placement((p.rect.width,p.rect.height),area,mode)
        pixel_budget(rect,dpi)
        scale=min(rect[2]/p.rect.width,rect[3]/p.rect.height)*dpi/72
        # Pixmap rounding at non-zero origins can add a pixel; guard first.
        if (ceil(p.rect.width*scale)+2)*(ceil(p.rect.height*scale)+2)>MAX_PIXELS:
            raise ValueError("印刷画素数の上限を超えます")
        pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csRGB,alpha=False)
        return {"rect":rect,"image":{"width":pix.width,"height":pix.height,
                "stride":pix.stride,"samples":bytes(pix.samples)}}
