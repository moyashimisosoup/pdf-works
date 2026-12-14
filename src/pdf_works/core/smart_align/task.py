"""Spawn-safe, local Smart Align tasks. No network or GUI imports."""
from .model_assets import MODEL_SHA256


def execute(action, args, progress=lambda *_:None):
    from .pdf_probe import _open, analyze
    from .review import _image, preview_page
    from .export import export_reviewed, fingerprint
    if action.startswith("sort_"):
        from . import sort_only
        if action == "sort_inventory":
            return sort_only.inventory(**args)
        if action == "sort_preview":
            return sort_only.page_preview(**args)
        if action == "sort_analyze":
            return sort_only.analyze(**args, progress=progress)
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
        mode=cfg.pop("number_mode","arabic")
        numeral_model=cfg.pop("numeral_model",None)
        sequence_bundle=cfg.pop("sequence_bundle",None)
        maximum=cfg.pop("number_maximum",9999)
        if mode not in ("arabic","kanji","mixed_pages","sequence_local"):
            raise ValueError("unknown recognition mode")
        expected=cfg.pop("reference_sha256")
        if fingerprint(cfg["reference_path"])!=expected:
            raise ValueError("reference changed; choose it again")
        if mode=="arabic":
            predictor=MnistOnnx(model,MODEL_SHA256) if model else None
            report=analyze(**cfg,predictor=predictor,progress=progress)
        elif mode=="sequence_local":
            if not sequence_bundle:raise ValueError("ローカルCTC評価モデルのフォルダを指定してください。")
            if not 1<=maximum<=40:raise ValueError("CTC評価は番号1〜40のみ対応します。")
            from functools import partial
            from .sequence_runtime import load_bundle,propose_local_sequence
            v,h,receipt=load_bundle(sequence_bundle)
            reader=partial(propose_local_sequence,vertical=v,horizontal=h,maximum=maximum)
            report=analyze(**cfg,number_reader=reader,progress=progress)
            report["experimental_sequence_receipt"]=receipt
        else:
            if not numeral_model:
                raise ValueError("検証用漢数字モデルを指定してください。")
            if mode=="mixed_pages" and not model:
                raise ValueError("混在認識には検証済み数字モデルも必要です。")
            from functools import partial
            from .numerals import NumeralOnnx, propose_numeral
            recognizer=NumeralOnnx(numeral_model)
            predictor=MnistOnnx(model,MODEL_SHA256) if mode=="mixed_pages" else None
            reader=partial(propose_numeral,recognizer=recognizer,digit_predictor=predictor,
                           mode=mode,maximum=maximum)
            report=analyze(**cfg,number_reader=reader,progress=progress)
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
