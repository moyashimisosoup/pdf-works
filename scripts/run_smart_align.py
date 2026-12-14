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


from pdf_works.core.smart_align.packaged_smoke import smoke_model, smoke_local_sequence


if __name__=="__main__":
    mp.freeze_support()
    if len(sys.argv)==5 and sys.argv[1]=="--smoke-model":
        raise SystemExit(smoke_model(*sys.argv[2:]))
    if len(sys.argv)==3 and sys.argv[1]=="--smoke-local-sequence":
        raise SystemExit(smoke_local_sequence(sys.argv[2]))
    if "--smoke" in sys.argv:
        raise SystemExit(smoke())
    from pdf_works.ui.smart_align_trial import main
    if sys.argv[1:]==["--local-ctc-evaluation"]:
        raise SystemExit(main(local_ctc_evaluation=True))
    raise SystemExit(main())
