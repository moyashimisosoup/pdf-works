"""Standalone frozen trial entry point; no application release or network."""
import multiprocessing as mp
import sys


def smoke():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import cv2
    import fitz
    import numpy
    import onnxruntime
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from pdf_works.ui.smart_align_trial import Job, Trial

    app=QApplication([])
    with TemporaryDirectory(prefix="smart-align-smoke-") as folder:
        path=Path(folder)/"synthetic.pdf"
        with fitz.open() as doc:
            page=doc.new_page(width=300,height=400)
            page.insert_text((50,60),"Artificial smoke fixture")
            doc.save(path)
        window=Trial()
        window.show()
        state={"ok":False}
        job=Job("reference",{"path":str(path)},window)
        def received(value):
            state["ok"]=bool(value["sha256"] and value["image"]["samples"])
        job.result.connect(received)
        job.finished.connect(app.quit)
        timer=QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(job.cancelled.set)
        timer.start(25000)
        job.start()
        app.exec()
        job.wait(5000)
        return 0 if state["ok"] and job.isFinished() else 1


def smoke_model(model_path, image_path, label_path):
    """Full frozen-process smoke using a checksum-verified public digit only."""
    import gzip
    from hashlib import sha256
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import cv2
    import fitz
    import numpy as np
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from pdf_works.ui.smart_align_trial import Job
    from pdf_works.core.smart_align.export import fingerprint

    def read_checked(path,expected):
        data=Path(path).read_bytes()
        if sha256(data).hexdigest()!=expected:
            raise ValueError("public fixture digest mismatch")
        return gzip.decompress(data)

    images=read_checked(image_path,"8d422c7b0a1c1c79245a5bcf07fe86e33eeafee792b84584aec276f5a2dbc4e6")
    labels=read_checked(label_path,"f7ae60f92e00ec6debd23a6088c31dbd2371eca3ffa0defaefb259924204aec6")
    # First MNIST test sample, label 7. Never use real school documents.
    assert labels[8]==7
    glyph=np.frombuffer(images[16:16+784],np.uint8).reshape(28,28)
    app=QApplication([])

    def task(action,args):
        state={}
        job=Job(action,args)
        job.result.connect(lambda value:state.update(result=value))
        job.error.connect(lambda value:state.update(error=value))
        job.finished.connect(app.quit)
        timer=QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(job.cancelled.set)
        timer.start(35000)
        job.start()
        app.exec()
        timer.stop()
        if not job.wait(5000) or "result" not in state:
            raise RuntimeError("frozen task failed: "+str(state.get("error","timeout")))
        return state["result"]

    with TemporaryDirectory(prefix="smart-align-model-smoke-") as folder:
        ref,scan,dest=(Path(folder)/n for n in ("ref.pdf","scan.pdf","out.pdf"))
        h,w=720,520
        anchors=((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))
        base=np.full((h,w),255,np.uint8)
        for (x,y,xx,yy),label in zip(anchors,("FORM A","ID BOX","Q 12","END 7")):
            cv2.rectangle(base,(x+4,y+4),(xx-5,yy-5),0,2)
            cv2.putText(base,label,(x+7,y+32),cv2.FONT_HERSHEY_SIMPLEX,.55,0,1,cv2.LINE_AA)
        sample=base.copy()
        sample[210:238,240:268]=255-glyph
        for path,image,angle in ((ref,base,0),(scan,sample,180)):
            with fitz.open() as doc:
                page=doc.new_page(width=w,height=h)
                page.insert_image(page.rect,stream=cv2.imencode(".png",image)[1].tobytes())
                page.set_rotation(angle)
                doc.save(path)
        original=fingerprint(scan)
        report=task("analyze",dict(reference_path=str(ref),scan_paths=[str(scan)],
                   reference_sha256=fingerprint(ref),
                   anchors=[(x/w,y/h,xx/w,yy/h) for x,y,xx,yy in anchors],
                   number_roi=(230/w,200/h,280/w,250/h),model=model_path,dpi=72))
        p=report["pages"][0]
        assert p["registration"]["rotation_cw"]==180
        assert p["number"]["text"]=="7",p["number"]["reason"]
        preview=task("preview",dict(reference_path=str(ref),scan_paths=[str(scan)],
                                    report=report,source=1,page=1,dpi=72))
        assert preview["corrected"] is not None
        result=task("export",dict(reference_path=str(ref),scan_paths=[str(scan)],report=report,
                    reviews=[dict(source=1,page=1,confirmed=True,
                                  allow_paper_clipping=preview["paper_clipping"])],
                    destination=str(dest)))
        assert result["pages"]==1 and fingerprint(scan)==original
        with fitz.open(dest) as out:
            pix=out[0].get_pixmap(colorspace=fitz.csGRAY,alpha=False,annots=False)
            assert bytes(pix.samples)==preview["corrected"]["samples"]
    return 0


if __name__=="__main__":
    mp.freeze_support()
    if len(sys.argv)==5 and sys.argv[1]=="--smoke-model":
        raise SystemExit(smoke_model(*sys.argv[2:]))
    if "--smoke" in sys.argv:
        raise SystemExit(smoke())
    from pdf_works.ui.smart_align_trial import main
    raise SystemExit(main())
