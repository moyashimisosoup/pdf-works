"""Local scan enhancement and text stamping as new PDF outputs."""
from math import ceil
from pathlib import Path
from .printing import edited_document, MAX_PAGES, MAX_PIXELS
from .source_registry import validate_plain
from .file_access import partial_file
from .file_commit import FLUSH_BYTES, publish_new_file, require_free_space, write_batch


def validate_settings(c):
    kind=c.get("kind")
    if kind=="quality":
        if c.get("mode") not in ("color","gray","binary") or c.get("dpi") not in (150,200,300):
            raise ValueError("色または解像度が不正です")
        ranges=(("brightness",-100,100),("contrast",50,200),("white",128,255),
                ("threshold",0,255),("edge",0,10))
    elif kind=="stamp":
        if c.get("position") not in ("header","footer","center"):
            raise ValueError("配置が不正です")
        text=c.get("text")
        if (not isinstance(text,str) or len(text)>120 or any(ord(x)<32 for x in text)
                or type(c.get("number")) is not bool or not (text.strip() or c["number"])):
            raise ValueError("文字を入力するか連番を選択してください")
        ranges=(("start",1,99999),("size",8,72),("opacity",10,100))
    else:
        raise ValueError("加工種類が不正です")
    for key,lo,hi in ranges:
        if type(c.get(key)) is not int or not lo<=c[key]<=hi:
            raise ValueError("数値が範囲外です")
    return kind


def tone_table(c):
    validate_settings(c)
    values=[]
    for x in range(256):
        y=max(0,min(255,round((x-128)*c["contrast"]/100+128+c["brightness"])))
        if y>=c["white"]:
            y=255
        if c["mode"]=="binary":
            y=255 if y>=c["threshold"] else 0
        values.append(y)
    return bytes(values)


def check_sources(registry,pages):
    import pymupdf as fitz
    seen=set()
    for slot,_ in pages:
        source,_=registry.locate(slot)
        if source.path is None or source.path in seen:
            continue
        source.verify()
        with fitz.open(source.path) as doc:
            validate_plain(doc)
        seen.add(source.path)


def pixel_count(page,dpi):
    scale=dpi/72
    return (ceil(page.rect.width*scale)+2)*(ceil(page.rect.height*scale)+2)


def corrected_pixmap(page,c,dpi):
    import pymupdf as fitz
    if pixel_count(page,dpi)>MAX_PIXELS:
        raise ValueError("1ページの画素数上限を超えます")
    cs=fitz.csRGB if c["mode"]=="color" else fitz.csGRAY
    pix=page.get_pixmap(dpi=dpi,colorspace=cs,alpha=False)
    data=pix.samples.translate(tone_table(c))
    edge=round(c["edge"]*dpi/25.4)
    if edge:
        if edge*2>=min(pix.width,pix.height):
            raise ValueError("四辺の白化幅が広すぎます")
        buf=bytearray(data)
        stride=pix.width*pix.n
        white=b"\xff"*(edge*pix.n)
        buf[:edge*stride]=b"\xff"*(edge*stride)
        buf[-edge*stride:]=b"\xff"*(edge*stride)
        for y in range(edge,pix.height-edge):
            start=y*stride
            buf[start:start+len(white)]=white
            buf[start+stride-len(white):start+stride]=white
        data=bytes(buf)
    return fitz.Pixmap(cs,pix.width,pix.height,data,False)


def stamp_page(page,c,index):
    import pymupdf as fitz
    if page.rotation:
        page.remove_rotation()
    text=c["text"].strip()
    if c["number"]:
        text=(text+"  " if text else "")+str(c["start"]+index)
    rect=page.rect
    margin=18
    h=c["size"]*2.5
    top={"header":margin,"footer":rect.height-margin-h,"center":(rect.height-h)/2}[c["position"]]
    box=fitz.Rect(margin,top,rect.width-margin,top+h)
    if box.is_empty or not rect.contains(box):
        raise ValueError("用紙が小さすぎます")
    font="helv" if text.isascii() else "japan"
    remaining=page.insert_textbox(box,text,fontname=font,fontsize=c["size"],color=(.15,.15,.15),
        align=1,fill_opacity=c["opacity"]/100,overlay=True)
    if remaining<0:
        raise ValueError("文字が収まりません。文字サイズを下げてください")


def image_data(pix):
    import pymupdf as fitz
    if pix.n==1:
        pix=fitz.Pixmap(fitz.csRGB,pix)
    return dict(width=pix.width,height=pix.height,stride=pix.stride,samples=pix.samples)


def preview(registry,pages,fine,configs,settings,index):
    import pymupdf as fitz
    kind=validate_settings(settings)
    if len(pages)!=1 or type(index) is not int or not 0<=index<MAX_PAGES:
        raise ValueError("プレビュー対象が不正です")
    check_sources(registry,pages)
    with edited_document(registry,pages,fine,configs) as doc:
        p=doc[0]
        if pixel_count(p,96)>8_000_000:
            raise ValueError("プレビュー画素数上限を超えます")
        before=image_data(p.get_pixmap(dpi=96,colorspace=fitz.csRGB,alpha=False))
        if kind=="quality":
            after=image_data(corrected_pixmap(p,settings,96))
        else:
            stamp_page(p,settings,index)
            after=image_data(p.get_pixmap(dpi=96,colorspace=fitz.csRGB,alpha=False))
    return dict(before=before,after=after)


def _write_corrected(doc,settings,sizes,targets,path):
    """Write corrected pages in batches, so that memory use stays bounded."""
    import pymupdf as fitz
    output=fitz.open()
    try:
        for i,(width,height) in enumerate(sizes):
            if i in targets:
                output.new_page(width=width,height=height)
            else:
                output.insert_pdf(doc,from_page=i,to_page=i,links=False,annots=False,final=0)
        output=write_batch(output,path)
        gathered=0
        for i in sorted(targets):
            pix=corrected_pixmap(doc[i],settings,settings["dpi"])
            size=pix.stride*pix.height
            require_free_space(Path(path).parent,gathered+size)
            page=output[i]
            page.insert_image(page.rect,pixmap=pix,keep_proportion=False)
            gathered+=size
            del page,pix
            if gathered>=FLUSH_BYTES:
                output=write_batch(output,path)
                gathered=0
        if gathered:
            output=write_batch(output,path)
    finally:
        if not output.is_closed:
            output.close()


def export_processed(registry,pages,fine,configs,settings,destination,apply_indices=None):
    import pymupdf as fitz
    kind=validate_settings(settings)
    if not 1<=len(pages)<=MAX_PAGES:
        raise ValueError("対象は1〜500ページです")
    indices=list(range(len(pages))) if apply_indices is None else list(apply_indices)
    if (not indices or any(type(i) is not int or not 0<=i<len(pages) for i in indices)
            or indices!=sorted(set(indices))):
        raise ValueError("加工対象ページの指定が不正です")
    order={i:n for n,i in enumerate(indices)}
    registry.protect_target(destination)
    dst=Path(destination).absolute()
    if dst.suffix.lower()!=".pdf" or dst.exists() or dst.is_symlink() or not dst.parent.is_dir():
        raise ValueError("既存ファイルと異なるPDF保存先を指定してください")
    check_sources(registry,pages)
    temp=None
    try:
        with edited_document(registry,pages,fine,configs) as doc:
            sizes=[(p.rect.width,p.rect.height) for p in doc]
            with partial_file(dir=dst.parent,prefix=".pdfworks-process-",suffix=".pdf") as fh:
                temp=Path(fh.name)
            if kind=="quality":
                if max(pixel_count(doc[i],settings["dpi"]) for i in indices)>MAX_PIXELS:
                    raise ValueError("1ページの画素数上限を超えます。解像度を下げてください")
                _write_corrected(doc,settings,sizes,set(order),temp)
            else:
                for i in indices:
                    stamp_page(doc[i],settings,order[i])
                doc.save(temp,garbage=1,deflate=False)
            with fitz.open(temp) as check:
                if len(check)!=len(sizes) or any(abs(p.rect.width-w)>.2 or abs(p.rect.height-h)>.2
                                               for p,(w,h) in zip(check,sizes)):
                    raise RuntimeError("加工後PDFのページ数または寸法が一致しません")
            publish_new_file(temp,dst)
        return len(pages)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
