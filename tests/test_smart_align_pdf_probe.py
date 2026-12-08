import hashlib

import pytest

np=pytest.importorskip("numpy")
cv2=pytest.importorskip("cv2")
fitz=pytest.importorskip("fitz")

from pdf_works.core.smart_align.pdf_probe import analyze


def test_pdf_rotation_metadata_and_source_integrity(tmp_path):
    h,w=720,520
    anchors=((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))
    im=np.full((h,w),255,np.uint8)
    for (x,y,xx,yy),label in zip(anchors,("FORM A","ID BOX","Q 12","END 7")):
        cv2.rectangle(im,(x+4,y+4),(xx-5,yy-5),0,2)
        cv2.putText(im,label,(x+7,y+32),cv2.FONT_HERSHEY_SIMPLEX,.55,0,1,cv2.LINE_AA)
    png=cv2.imencode(".png",im)[1].tobytes()
    ref,scan=tmp_path/"reference.pdf",tmp_path/"scan.pdf"
    for path,angles in ((ref,[0]),(scan,[180,0])):
        with fitz.open() as doc:
            for angle in angles:
                p=doc.new_page(width=w,height=h)
                p.insert_image(p.rect,stream=png)
                p.set_rotation(angle)
            doc.save(path)
    before=[hashlib.sha256(p.read_bytes()).digest() for p in (ref,scan)]
    normalized=[(x/w,y/h,xx/w,yy/h) for x,y,xx,yy in anchors]
    result=analyze(ref,[scan],normalized,dpi=72)
    assert [p["registration"]["rotation_cw"] for p in result["pages"]]==[180,0]
    assert all(p["review_required"] for p in result["pages"])
    assert not result["export_supported"]
    assert [hashlib.sha256(p.read_bytes()).digest() for p in (ref,scan)]==before
    # Physical mapping is for the displayed 180-degree page, not raw content.
    matrix=np.asarray(result["pages"][0]["display_points_matrix"])
    assert np.allclose(matrix,[[-1,0,w],[0,-1,h]],atol=2)
