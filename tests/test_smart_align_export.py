import pytest

np=pytest.importorskip("numpy")
fitz=pytest.importorskip("pymupdf")
cv2=pytest.importorskip("cv2")

from pdf_works.core.smart_align.export import export_reviewed, fingerprint, placement


def sample(tmp_path):
    path=tmp_path/"scan.pdf"
    with fitz.open() as doc:
        for i in (1,2):
            p=doc.new_page(width=300,height=400)
            p.insert_text((70,100),f"PAGE {i}",fontsize=20)
            p.draw_rect(fitz.Rect(40,180,80,210),color=(0,0,0),fill=(0,0,0))
            if i==2:
                p.set_rotation(180)
        doc.save(path)
    report={"schema":2,"source_sha256":[fingerprint(path)],
            "reference_size_points":(300,400),"pages":[
                {"source":1,"page":1,"registration":{"reason":"proposal"},
                 "display_points_matrix":[[1,0,0],[0,1,0]]},
                {"source":1,"page":2,"registration":{"reason":"proposal"},
                 "display_points_matrix":[[-1,0,300],[0,-1,400]]}]}
    reviews=[{"source":1,"page":i,"confirmed":True} for i in (2,1)]
    return path,report,reviews


def test_order_orientation_and_vector_preservation(tmp_path):
    path,report,reviews=sample(tmp_path)
    dest=tmp_path/"aligned.pdf"
    before=fingerprint(path)
    assert export_reviewed([path],report,reviews,dest)["pages"]==2
    assert fingerprint(path)==before
    with fitz.open(path) as src,fitz.open(dest) as out:
        assert "PAGE 2" in out[0].get_text() and "PAGE 1" in out[1].get_text()
        for i,j in [(0,1),(1,0)]:
            p=src[j]
            p.set_rotation(0)
            a=p.get_pixmap(colorspace=fitz.csGRAY,alpha=False)
            b=out[i].get_pixmap(colorspace=fitz.csGRAY,alpha=False)
            assert (a.width,a.height)==(b.width,b.height)
            assert np.mean(np.abs(np.frombuffer(a.samples,np.uint8).astype(float)
                                  -np.frombuffer(b.samples,np.uint8)))<1
    with pytest.raises(FileExistsError):
        export_reviewed([path],report,reviews,dest)


def test_unconfirmed_missing_and_clipping_block_export(tmp_path):
    path,report,reviews=sample(tmp_path)
    dest=tmp_path/"aligned.pdf"
    with pytest.raises(ValueError):
        export_reviewed([path],report,reviews[:1],dest)
    with pytest.raises(ValueError):
        export_reviewed([path],report,[dict(reviews[0],confirmed=False),reviews[1]],dest)
    report["pages"][0]["display_points_matrix"][0][2]=10
    with pytest.raises(ValueError,match="clipping"):
        export_reviewed([path],report,reviews,dest)
    assert not dest.exists()
    reviews[1]["allow_paper_clipping"]=True
    export_reviewed([path],report,reviews,dest)


def test_similarity_rotation_and_shift(tmp_path):
    path,report,reviews=sample(tmp_path)
    theta=np.deg2rad(3.)
    a,c=.98*np.cos(theta),.98*np.sin(theta)
    m=np.array([[a,-c,13],[c,a,-7]],dtype=float)
    report["pages"][0]["display_points_matrix"]=m.tolist()
    reviews[1]["allow_paper_clipping"]=True
    dest=tmp_path/"skew.pdf"
    export_reviewed([path],report,reviews,dest)
    with fitz.open(path) as src,fitz.open(dest) as out:
        pixels=src[0].get_pixmap(colorspace=fitz.csGRAY,alpha=False)
        img=np.frombuffer(pixels.samples,np.uint8).reshape(400,300)
        # Compare the same physical mapping in pixel-center coordinates.
        pixm=m.copy()
        pixm[:,2]+=m[:,:2]@np.array([.5,.5])-.5
        expected=cv2.warpAffine(img,pixm,(300,400),borderValue=255)
        actual=np.frombuffer(out[1].get_pixmap(colorspace=fitz.csGRAY,alpha=False).samples,np.uint8).reshape(400,300)
        assert np.mean(np.abs(expected.astype(float)-actual))<2.
        assert "PAGE 1" in out[1].get_text()


def test_reject_reflection_and_changed_source(tmp_path):
    with pytest.raises(ValueError):
        placement([[-1,0,300],[0,1,0]],(300,400),(300,400))
    path,report,reviews=sample(tmp_path)
    with open(path,"ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError,match="source changed"):
        export_reviewed([path],report,reviews,tmp_path/"out.pdf")
