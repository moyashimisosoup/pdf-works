"""Worker-only vector geometry output; preview and export use identical math."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from math import isfinite
from .alignment import POINTS_PER_MM as P
from .file_commit import publish_new_file
from .source_registry import validate_plain
from .export import save_edited_pdf

PAPERS = {"A3": (297,420), "A4": (210,297), "A5": (148,210),
          "B4": (257,364), "B5": (182,257)}


def _numbers(values, count, low, high):
    if len(values) != count or any(type(x) not in (int,float) or not isfinite(x)
                                    or not low <= x <= high for x in values):
        raise ValueError("寸法または数値が範囲外です")
    return tuple(float(x) for x in values)


def geometry(size, config):
    """All crop distances are measured from the visible, rotated sheet edges."""
    w,h = _numbers(size,2,1,14400)
    l,t,r,b = (v*P for v in _numbers(config["crop"],4,0,1000))
    cw,ch = w-l-r,h-t-b
    if min(cw,ch) < P:
        raise ValueError("トリミング後の寸法は1mm以上必要です")
    paper = config["paper"]
    if paper == "cropped":
        ow,oh = cw,ch
    elif paper == "custom":
        ow,oh = (v*P for v in _numbers(config["custom"],2,10,1000))
    elif paper in PAPERS:
        ow,oh = (v*P for v in PAPERS[paper])
    else:
        raise ValueError("用紙指定が不正です")
    if paper != "cropped" and config["landscape"]:
        ow,oh = max(ow,oh),min(ow,oh)
    elif paper != "cropped":
        ow,oh = min(ow,oh),max(ow,oh)
    margin = _numbers([config["margin"]],1,0,200)[0]*P
    aw,ah = ow-2*margin,oh-2*margin
    if min(aw,ah) < P:
        raise ValueError("余白が用紙に収まりません")
    mode = config["mode"]
    if mode == "fit":
        factor = min(aw/cw,ah/ch)
    elif mode == "width":
        factor = aw/cw
    elif mode == "actual":
        factor = 1
    elif mode == "percent":
        factor = _numbers([config["percent"]],1,10,400)[0]/100
    else:
        raise ValueError("倍率指定が不正です")
    dx,dy = (v*P for v in _numbers(config["offset"],2,-500,500))
    x,y = (ow-cw*factor)/2+dx,(oh-ch*factor)/2+dy
    rect = (x,y,x+cw*factor,y+ch*factor)
    if rect[2] <= 0 or rect[3] <= 0 or x >= ow or y >= oh:
        raise ValueError("内容が用紙の外にあります")
    clipped = x < margin-0.01 or y < margin-0.01 or rect[2] > ow-margin+0.01 or rect[3] > oh-margin+0.01
    if clipped and not config.get("allow_clip",False):
        raise ValueError("内容が指定余白を超えます。はみ出しを許可するか倍率・位置を変更してください")
    return (ow,oh),(l,t,w-r,h-b),rect


@contextmanager
def transformed(registry, pages, fine, config):
    import fitz
    if not pages or len(pages) > 500 or len(fine) != len(pages):
        raise ValueError("対象は1〜500ページです")
    # Inspect original document structures BEFORE the legacy staging export.
    used = {registry.locate(index)[0] for index,_ in pages}
    for source in used:
        source.verify()
        if source.path is not None:
            with fitz.open(source.path) as doc:
                validate_plain(doc)
    with TemporaryDirectory(prefix="pdfworks-geometry-") as folder:
        stage = Path(folder)/"edited.pdf"
        with registry.export_source(pages) as (src,specs):
            save_edited_pdf(src,stage,specs,fine_angles=fine)
        with fitz.open(stage) as original, fitz.open() as output:
            for i in range(len(original)):
                page = original[i]
                page.remove_rotation()
                size,clip,target = geometry((page.rect.width,page.rect.height),config)
                dest = output.new_page(width=size[0],height=size[1])
                if page.get_contents():
                    dest.show_pdf_page(fitz.Rect(*target),original,i,
                                       clip=fitz.Rect(*clip),keep_proportion=False)
            for source in used:
                source.verify()
            yield output


def preview(registry,pages,fine,config):
    import fitz
    with transformed(registry,pages,fine,config) as doc:
        p=doc[0]
        w,h=p.rect.width,p.rect.height
        scale=min(1000/w,1200/h,2.0)
        pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False,colorspace=fitz.csRGB)
        return {"size_mm":(w/P,h/P),"image":{"width":pix.width,"height":pix.height,
                "stride":pix.stride,"samples":bytes(pix.samples)}}


def source_preview(registry,pages,fine):
    # Identity geometry on the same post-rotation, post-fine-tilt sheet.
    config={"crop":[0,0,0,0],"paper":"cropped","custom":[210,297],
            "landscape":False,"margin":0,"mode":"actual","percent":100,
            "offset":[0,0],"allow_clip":False}
    return preview(registry,pages,fine,config)


def export(registry,pages,fine,config,destination):
    import fitz
    target=Path(destination).resolve()
    registry.protect_target(target)
    if target.suffix.lower() != ".pdf" or target.exists() or not target.parent.is_dir():
        raise ValueError("既存ファイルと異なるPDF保存先を指定してください")
    import tempfile
    temporary=None
    try:
        with transformed(registry,pages,fine,config) as doc:
            expected=[(p.rect.width,p.rect.height) for p in doc]
            with tempfile.NamedTemporaryFile(dir=target.parent,prefix=".pdfworks-geometry-",suffix=".pdf",delete=False) as file:
                temporary=Path(file.name)
            doc.save(str(temporary),garbage=1,deflate=False)
        with fitz.open(temporary) as check:
            if len(check)!=len(expected) or any(abs(p.rect.width-w)>0.1 or abs(p.rect.height-h)>0.1
                                               for p,(w,h) in zip(check,expected)):
                raise RuntimeError("出力用紙の寸法が一致しません")
        publish_new_file(temporary,target)
        return len(expected)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
