import hashlib

import pytest

np=pytest.importorskip("numpy")
cv2=pytest.importorskip("cv2")
fitz=pytest.importorskip("pymupdf")

from pdf_works.core.smart_align.pdf_probe import analyze
from pdf_works.core.smart_align.review import preview_page
from pdf_works.core.smart_align.export import export_reviewed


def test_analyze_preview_export_same_geometry(tmp_path):
    h,w=720,520
    anchors=((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))
    im=np.full((h,w),255,np.uint8)
    for (x,y,xx,yy),label in zip(anchors,("FORM A","ID BOX","Q 12","END 7")):
        cv2.rectangle(im,(x+4,y+4),(xx-5,yy-5),0,2)
        cv2.putText(im,label,(x+7,y+32),cv2.FONT_HERSHEY_SIMPLEX,.55,0,1,cv2.LINE_AA)
    ref,scan,dest=(tmp_path/name for name in ("ref.pdf","scan.pdf","out.pdf"))
    for path,shift,rotation in [(ref,0,0),(scan,7,180)]:
        image=cv2.warpAffine(im,np.float32([[1,0,shift],[0,1,-shift]]),(w,h),borderValue=255)
        with fitz.open() as doc:
            p=doc.new_page(width=w,height=h)
            p.insert_image(p.rect,stream=cv2.imencode(".png",image)[1].tobytes())
            p.set_rotation(rotation)
            doc.save(path)
    before=[hashlib.sha256(p.read_bytes()).digest() for p in (ref,scan)]
    normalized=[(x/w,y/h,xx/w,yy/h) for x,y,xx,yy in anchors]
    report=analyze(ref,[scan],normalized,dpi=72)
    assert report["pages"][0]["registration"]["rotation_cw"]==180
    preview=preview_page(ref,[scan],report,1,1,dpi=72)
    assert preview["paper_clipping"] and preview["corrected"] is not None
    assert not preview["unsupported_features"]
    export_reviewed([scan],report,[{"source":1,"page":1,"confirmed":True,
                                    "allow_paper_clipping":True}],dest)
    with fitz.open(dest) as out:
        p=out[0].get_pixmap(colorspace=fitz.csGRAY,alpha=False,annots=False)
        assert bytes(p.samples)==preview["corrected"]["samples"]
    ref_img=np.frombuffer(preview["reference"]["samples"],np.uint8).astype(float)
    actual=np.frombuffer(preview["corrected"]["samples"],np.uint8)
    assert np.mean(np.abs(ref_img-actual))<2
    assert [hashlib.sha256(p.read_bytes()).digest() for p in (ref,scan)]==before
    with open(ref,"ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError,match="reference changed"):
        preview_page(ref,[scan],report,1,1,dpi=72)
