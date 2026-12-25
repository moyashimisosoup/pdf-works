"""Local image conversion; only called in the spawned PDF worker."""
from pathlib import Path
from tempfile import TemporaryDirectory, NamedTemporaryFile
from math import ceil
import struct
from .file_commit import FLUSH_BYTES, publish_new_file, require_free_space, write_batch
from .page_partition import safe_output_prefix
from .page_geometry import session_source, PAPERS
from .source_registry import fingerprint
from .export import save_edited_pdf

MAX_PIXELS = 30_000_000
MAX_PAGES = 500
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_INPUT_BYTES = 256 * 1024 * 1024


def export_images(registry, pages, fine, configs, rows, directory, prefix, fmt, dpi, quality=90):
    import fitz
    if (not pages or len(pages)>MAX_PAGES or len(rows)!=len(pages)
            or any(type(i) is not int or i<1 or i>10000 for i in rows)
            or rows!=sorted(set(rows))):
        raise ValueError("対象ページは1〜500枚です")
    if fmt not in ("png","jpg") or dpi not in (96,150,200,300,400,600):
        raise ValueError("画像形式または解像度が不正です")
    if type(quality) is not int or not 50<=quality<=100:
        raise ValueError("JPEG品質が不正です")
    folder=Path(directory).resolve(strict=True)
    if not folder.is_dir() or prefix!=safe_output_prefix(prefix):
        raise ValueError("保存先またはファイル名が不正です")
    targets=[folder/f"{prefix}_{i:04d}.{fmt}" for i in rows]
    if any(p.exists() or p.is_symlink() for p in targets):
        raise FileExistsError("同名の画像が存在します。別フォルダを選択してください")
    created=[]
    try:
        with TemporaryDirectory(prefix="pdfworks-images-") as tmp:
            stage=Path(tmp)/"edited.pdf"
            with session_source(registry,pages,fine,configs) as (src,specs,ticks):
                save_edited_pdf(src,stage,specs,fine_angles=ticks)
            with fitz.open(stage) as doc:
                scale=dpi/72
                counts=[ceil(p.rect.width*scale)*ceil(p.rect.height*scale) for p in doc]
                if max(counts)>MAX_PIXELS:
                    raise ValueError("1ページの画素数上限を超えます。解像度を下げてください")
                for page,target,count in zip(doc,targets,counts):
                    require_free_space(folder,count*3)
                    pix=page.get_pixmap(dpi=dpi,colorspace=fitz.csRGB,alpha=False)
                    temporary=None
                    try:
                        with NamedTemporaryFile(dir=folder,prefix=".pdfworks-image-",suffix="."+fmt,delete=False) as out:
                            temporary=Path(out.name)
                        if fmt=="png":
                            pix.save(str(temporary),output="png")
                        else:
                            pix.save(str(temporary),output="jpeg",jpg_quality=quality)
                        # Read the generated image, verifying dimensions before publish.
                        with fitz.open(temporary) as check:
                            if len(check)!=1:
                                raise RuntimeError("画像の再読込に失敗しました")
                        publish_new_file(temporary,target)
                        created.append(target)
                    finally:
                        if temporary is not None: temporary.unlink(missing_ok=True)
        return created
    except Exception:
        for target in created: target.unlink(missing_ok=True)
        raise


def image_dimensions(path):
    """Check PNG IHDR / JPEG SOF dimensions before native pixel allocation."""
    with Path(path).open("rb") as stream:
        magic=stream.read(8)
        if magic==b"\x89PNG\r\n\x1a\n":
            header=stream.read(16)
            if len(header)!=16 or header[:8]!=b"\x00\x00\x00\rIHDR":
                raise ValueError("PNGヘッダーが不正です")
            width,height=struct.unpack(">II",header[8:])
        elif magic.startswith(b"\xff\xd8"):
            stream.seek(2)
            while True:
                if stream.read(1)!=b"\xff":
                    raise ValueError("JPEGヘッダーが不正です")
                marker=stream.read(1)
                while marker==b"\xff": marker=stream.read(1)
                if not marker or marker in (b"\x00",b"\xd9",b"\xda"):
                    raise ValueError("JPEG画像寸法を取得できません")
                code=marker[0]
                if code==1 or 0xd0<=code<=0xd7:
                    continue
                raw=stream.read(2)
                if len(raw)!=2: raise ValueError("JPEGヘッダーが不正です")
                length=int.from_bytes(raw,"big")
                if length<2: raise ValueError("JPEGセグメントが不正です")
                if code in (0xc0,0xc1,0xc2,0xc3,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcd,0xce,0xcf):
                    data=stream.read(5)
                    if length<8 or len(data)!=5:
                        raise ValueError("JPEG画像寸法が不正です")
                    height,width=struct.unpack(">HH",data[1:5])
                    break
                stream.seek(length-2,1)
        else:
            raise ValueError("PNG/JPEG以外のファイルです")
    if min(width,height)<1 or width*height>MAX_PIXELS:
        raise ValueError("画像の画素数上限を超えます")
    return width,height


def images_to_pdf(paths,destination,paper="A4",orientation="auto",margin=10,dpi=300):
    import fitz
    if not paths or len(paths)>MAX_PAGES:
        raise ValueError("画像は1〜500枚です")
    if paper not in (*PAPERS,"image") or orientation not in ("auto","portrait","landscape"):
        raise ValueError("用紙指定が不正です")
    if type(margin) not in (int,float) or not 0<=margin<=50 or dpi not in (96,150,200,300,400,600):
        raise ValueError("余白または解像度が不正です")
    originals=[Path(p).resolve(strict=True) for p in paths]
    if any(not p.is_file() or p.suffix.lower() not in (".png",".jpg",".jpeg") for p in originals):
        raise ValueError("PNGまたはJPEG画像を指定してください")
    stamps=[fingerprint(p) for p in originals]
    if any(s[0]>MAX_IMAGE_BYTES for s in stamps) or sum(s[0] for s in stamps)>MAX_INPUT_BYTES:
        raise ValueError("画像容量上限（1枚32MiB、合計256MiB）を超えます")
    dimensions=[image_dimensions(p) for p in originals]
    target=Path(destination).absolute()
    if target.suffix.lower()!=".pdf" or target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise ValueError("既存ファイルと異なるPDF保存先を指定してください")
    temporary=None
    try:
        with NamedTemporaryFile(dir=target.parent,prefix=".pdfworks-import-",suffix=".pdf",delete=False) as out:
            temporary=Path(out.name)
        doc=fitz.open()
        try:
            gathered=0
            for path,stamp,expected in zip(originals,stamps,dimensions):
                if fingerprint(path)!=stamp:
                    raise ValueError("処理中に画像が変更されました")
                pix=fitz.Pixmap(str(path))
                iw,ih=pix.width,pix.height
                if (iw,ih)!=expected:
                    raise ValueError("画像ヘッダーとデコード後の寸法が一致しません")
                if iw*ih>MAX_PIXELS:
                    raise ValueError("画像の画素数上限を超えます")
                gathered+=pix.stride*ih
                require_free_space(target.parent,gathered)
                m=margin*72/25.4
                if paper=="image":
                    w,h=iw*72/dpi+2*m,ih*72/dpi+2*m
                else:
                    w,h=(v*72/25.4 for v in PAPERS[paper])
                    if orientation=="landscape" or (orientation=="auto" and iw>ih):
                        w,h=h,w
                if min(w-2*m,h-2*m)<1 or max(w,h)>14400:
                    raise ValueError("用紙寸法が範囲外です")
                page=doc.new_page(width=w,height=h)
                # Use original file stream; retain JPEG compression where supported.
                page.insert_image(fitz.Rect(m,m,w-m,h-m),filename=str(path),keep_proportion=True)
                if fingerprint(path)!=stamp:
                    raise ValueError("処理中に画像が変更されました")
                del pix,page
                if gathered>=FLUSH_BYTES:
                    doc=write_batch(doc,temporary)
                    gathered=0
            if gathered:
                doc=write_batch(doc,temporary)
        finally:
            if not doc.is_closed:
                doc.close()
        with fitz.open(temporary) as check:
            if len(check)!=len(originals) or any(not p.get_images() for p in check):
                raise RuntimeError("画像PDFの検証に失敗しました")
        if [fingerprint(p) for p in originals]!=stamps:
            raise ValueError("処理中に画像が変更されました")
        publish_new_file(temporary,target)
        return len(originals)
    finally:
        if temporary is not None: temporary.unlink(missing_ok=True)
