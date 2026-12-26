"""Spawn-safe, local Smart Align tasks. No network or GUI imports."""
from .model_assets import MODEL_SHA256


def execute(action, args, progress=lambda *_:None):
    from .pdf_probe import _open, analyze
    from .review import _image, preview_page
    from .export import export_reviewed, fingerprint
    if action.startswith("sort_"):
        from . import sort_only
        if action == "sort_open":
            return sort_only.open_sources(**args)
        if action == "sort_images":
            return sort_only.page_images(**args)
        if action == "sort_analyze":
            return sort_only.analyze(**args, progress=progress)
        if action == "sort_align":
            return sort_only.align(**args, progress=progress)
        if action == "sort_export":
            return sort_only.export_sorted(**args)
        raise ValueError("unknown sort-only task")
    if action=="reference":
        path=args["path"]
        digest=fingerprint(path)
        with _open(path) as doc:
            image=_image(doc[0],120)
        if fingerprint(path)!=digest:
            raise ValueError("reference changed")
        return {"image":image,"sha256":digest}
    if action=="analyze":
        from .digits import MnistOnnx
        cfg=dict(args)
        model=cfg.pop("model",None)
        expected=cfg.pop("reference_sha256")
        if fingerprint(cfg["reference_path"])!=expected:
            raise ValueError("reference changed; choose it again")
        predictor=MnistOnnx(model,MODEL_SHA256) if model else None
        report=analyze(**cfg,predictor=predictor,progress=progress)
        if report["reference_sha256"]!=expected:
            raise ValueError("reference changed; choose it again")
        return report
    if action=="preview":
        return preview_page(**args)
    if action=="export":
        cfg=dict(args)
        reference=cfg.pop("reference_path")
        if fingerprint(reference)!=cfg["report"]["reference_sha256"]:
            raise ValueError("reference changed; reanalyze")
        return export_reviewed(**cfg)
    raise ValueError("unknown local task")


def child(connection, action, args):
    try:
        result=execute(action,args,lambda done,total:connection.send(("progress",(done,total))))
        connection.send(("result",result))
    except Exception as exc:
        # Avoid logging file paths or answer data to disk/telemetry.
        connection.send(("error",f"{type(exc).__name__}: {exc}"))
    finally:
        connection.close()
