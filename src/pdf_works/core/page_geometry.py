"""Worker-only vector geometry output; preview and export use identical math."""
from collections import OrderedDict
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from math import isfinite
from .alignment import POINTS_PER_MM as P
from .file_access import partial_file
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


def validate_sources(registry, pages):
    import pymupdf as fitz
    used = {registry.locate(index)[0] for index,_ in pages}
    for source in used:
        source.verify()
        if source.path is not None:
            with fitz.open(source.path) as doc:
                validate_plain(doc)
    return used


def validate_application(registry, pages, fine, config, context_pages):
    if not pages or len(pages) > 500 or len(pages) != len(fine):
        raise ValueError("一度の加工対象は1〜500ページです")
    validate_sources(registry, context_pages)
    for (index,rotation), ticks in zip(pages,fine):
        source,local=registry.locate(index)
        w,h=source.sizes[local]
        if rotation in (90,270):
            w,h=h,w
        geometry((w,h),config)


@contextmanager
def transformed(registry, pages, fine, config):
    if not pages or len(pages) > 500:
        raise ValueError("対象は1〜500ページです")
    with transformed_many(registry,pages,fine,[config]*len(pages)) as output:
        yield output


@contextmanager
def transformed_many(registry, pages, fine, configs):
    import pymupdf as fitz
    if (not pages or len(pages)>10000 or len(fine)!=len(pages)
            or len(configs)!=len(pages)):
        raise ValueError("ページ加工の指定が不正です")
    used = validate_sources(registry,pages)
    with _staged(registry,pages,fine) as stage:
        with fitz.open(stage) as original, fitz.open() as output:
            _compose(original,output,configs)
            for source in used:
                source.verify()
            yield output


@contextmanager
def _staged(registry, pages, fine):
    with TemporaryDirectory(prefix="pdfworks-geometry-") as folder:
        stage = Path(folder)/"edited.pdf"
        with registry.export_source(pages) as (src,specs):
            save_edited_pdf(src,stage,specs,fine_angles=fine)
        yield stage


def _compose(original, output, configs):
    import pymupdf as fitz
    for i,config in enumerate(configs):
        if config is None:
            output.insert_pdf(original,from_page=i,to_page=i,final=0)
            continue
        page = original[i]
        page.remove_rotation()
        size,clip,target = geometry((page.rect.width,page.rect.height),config)
        dest = output.new_page(width=size[0],height=size[1])
        if page.get_contents():
            dest.show_pdf_page(fitz.Rect(*target),original,i,
                               clip=fitz.Rect(*clip),keep_proportion=False)


def single_page(registry, page, fine, config):
    """One edited page as an open document without files; the caller closes it."""
    import pymupdf as fitz
    used = validate_sources(registry,[page])
    with _staged(registry,[page],[fine]) as stage:
        data = stage.read_bytes()
    output = fitz.open()
    try:
        with fitz.open("pdf",data) as original:
            _compose(original,output,[config])
        for source in used:
            source.verify()
    except BaseException:
        output.close()
        raise
    return output


class EditedPages:
    """Recently shown edited pages, so that zooming does not build them again."""
    def __init__(self, limit=8):
        self.limit = limit
        self._pages = OrderedDict()

    def draw(self, registry, page, fine, config, render, *, keep=True):
        """Pass a one-page document to render(). It is built only if needed."""
        registry.locate(page[0])[0].verify()
        key = (tuple(page),fine,json.dumps(config,sort_keys=True))
        document = self._pages.pop(key,None)
        if document is None:
            document = single_page(registry,page,fine,config)
            if not keep:
                with document:
                    return render(document)
        self._pages[key] = document
        while len(self._pages)>self.limit:
            self._pages.popitem(last=False)[1].close()
        return render(document)

    def clear(self):
        while self._pages:
            self._pages.popitem()[1].close()


@contextmanager
def session_source(registry,pages,fine=None,configs=None):
    """A fully edited temporary source for legacy exclusive save/split paths."""
    fine = [0]*len(pages) if fine is None else fine
    configs = [None]*len(pages) if configs is None else configs
    if len(fine)!=len(pages) or len(configs)!=len(pages):
        raise ValueError("ページ加工の指定が不正です")
    if not any(c is not None for c in configs):
        with registry.export_source(pages) as (source,specs):
            yield source,specs,fine
        return
    with TemporaryDirectory(prefix="pdfworks-session-") as folder:
        path=Path(folder)/"session.pdf"
        import pymupdf as fitz
        with transformed_many(registry,pages,fine,configs) as doc:
            expected=[(p.rect.width,p.rect.height,p.rotation) for p in doc]
            doc.save(str(path),garbage=1,deflate=False)
        with fitz.open(path) as check:
            if len(check)!=len(expected) or any(
                abs(p.rect.width-w)>.1 or abs(p.rect.height-h)>.1 or p.rotation!=r
                for p,(w,h,r) in zip(check,expected)):
                raise RuntimeError("編集中PDFの用紙寸法または回転が一致しません")
        yield str(path),[(i,0) for i in range(len(pages))],[0]*len(pages)


def preview(registry,pages,fine,config):
    import pymupdf as fitz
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
    import pymupdf as fitz
    target=Path(destination).resolve()
    registry.protect_target(target)
    if target.suffix.lower() != ".pdf" or target.exists() or not target.parent.is_dir():
        raise ValueError("既存ファイルと異なるPDF保存先を指定してください")
    temporary=None
    try:
        with transformed(registry,pages,fine,config) as doc:
            expected=[(p.rect.width,p.rect.height) for p in doc]
            with partial_file(dir=target.parent,prefix=".pdfworks-geometry-",suffix=".pdf") as file:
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
