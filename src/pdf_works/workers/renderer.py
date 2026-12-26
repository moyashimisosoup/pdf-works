"""PyMuPDF operations run exclusively in a separate spawned process."""
from __future__ import annotations
import math
import queue
from collections import deque
from typing import Any

MAX_PIXELS = 6_000_000
MAX_SCALE = 3.0
PARTIALS = "partials.txt"

def page_metadata(document: Any) -> list[tuple[float,float]]:
    return [(float(p.rect.width),float(p.rect.height)) for p in document]

def render_region(document: Any, page_no: int, clip: tuple[float,float,float,float], scale: float) -> dict:
    import pymupdf as fitz
    if not 0 <= page_no < len(document):
        raise ValueError("Page index out of range")
    if not math.isfinite(scale) or not 0 < scale <= MAX_SCALE:
        raise ValueError("Invalid image scale")
    page = document[page_no]
    box = fitz.Rect(*clip) & page.rect
    if box.is_empty or box.width < 0.5 or box.height < 0.5:
        raise ValueError("Empty visible region")
    if math.ceil(box.width*scale)*math.ceil(box.height*scale) > MAX_PIXELS:
        raise ValueError("Visible region exceeds image budget")
    pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=box,alpha=False,colorspace=fitz.csRGB)
    if pix.n != 3 or pix.alpha:
        raise RuntimeError("Unexpected pixmap format")
    return {"width":pix.width,"height":pix.height,"stride":pix.stride,
            "samples":bytes(pix.samples),"x":pix.x/scale,"y":pix.y/scale,"scale":scale}

def render_thumbnail(document: Any, page_no: int, target_width: int=104) -> dict:
    if not 0 <= page_no < len(document):
        raise ValueError("Page index out of range")
    if not 40 <= target_width <= 200:
        raise ValueError("Thumbnail width out of range")
    page = document[page_no]
    # Bound height as well as width for unusually tall scan pages.
    scale=min(MAX_SCALE,target_width/max(page.rect.width,1.0),
              (2*target_width)/max(page.rect.height,1.0))
    return render_region(document,page_no,tuple(page.rect),scale)

def exit_with_parent(temp_dir: str|None, grace: float=2.0) -> None:
    """End this process when the window's process is gone, even while waiting."""
    import multiprocessing
    import os
    import shutil
    import threading
    import time
    parent=multiprocessing.parent_process()
    if parent is None:
        return
    def watch():
        parent.join()
        time.sleep(grace)
        if temp_dir:
            shutil.rmtree(temp_dir,ignore_errors=True)
        os._exit(0)
    threading.Thread(target=watch,daemon=True).start()

def open_document(path: str) -> tuple[Any, Any]:
    """Open and register a PDF completely before the caller switches to it."""
    import pymupdf as fitz
    from ..core.file_access import why_unreadable
    from ..core.source_registry import SourceRegistry
    try:
        document=fitz.open(path)
    except Exception as exc:
        raise ValueError(why_unreadable(path)) from exc
    try:
        if document.needs_pass:
            raise ValueError("パスワード保護されたPDFには対応していません")
        if not document.is_pdf:
            raise ValueError("PDFを選択してください")
        registry=SourceRegistry()
        registry.register_initial(path,document)
    except Exception:
        document.close()
        raise
    return document,registry

def form_pages(document: Any) -> list[int]:
    if not document.is_form_pdf:
        return []
    return [p.number for p in document if any(True for _ in p.widgets() or ())]

def restore_documents(journal: list[dict]) -> tuple[Any, Any]:
    """Register the same originals in the same order, or fail as a whole."""
    document,registry=open_document(journal[0]["path"])
    try:
        for entry in journal:
            start=0 if entry["op"]=="open" else len(registry.sources)
            if entry["op"]=="add_sources":
                registry.add(entry["paths"],entry["remaining"])
            elif entry["op"]=="add_blank":
                registry.add_blank(entry["width"],entry["height"],entry["remaining"])
            if [s.stamp for s in registry.sources[start:]]!=[tuple(s) for s in entry["stamps"]]:
                raise ValueError("元PDFが変更されたため、編集を続けられません")
    except Exception:
        document.close()
        raise
    return document,registry

def run_worker(requests: Any, results: Any, active: Any=None, temp_dir: str|None=None) -> None:
    """Communicate via dictionaries and bounded image bytes; no Qt objects."""
    import pymupdf as fitz
    if temp_dir:
        import tempfile
        from pathlib import Path
        from ..core import file_access
        tempfile.tempdir=temp_dir
        file_access.partial_log=Path(temp_dir)/PARTIALS
    exit_with_parent(temp_dir)
    document=None
    generation=-1
    from ..core.source_registry import SourceRegistry
    from ..core.page_geometry import EditedPages
    registry = SourceRegistry()
    edited = EditedPages()
    deferred=deque()
    while True:
        if active is not None:
            active.value=0
        try:
            req=deferred.popleft() if deferred else requests.get()
        except (EOFError,OSError):
            break
        op=req.get("op")
        if op=="render":
            # Drop obsolete viewport requests, never leapfrog open/stop commands.
            while True:
                try: later=requests.get_nowait()
                except queue.Empty: break
                if later.get("op") in ("open","restore","stop"):
                    deferred.append(later)
                    break
                if later.get("op")=="render" and later.get("generation")==req.get("generation"):
                    req=later
                else:
                    deferred.append(later)
        op=req.get("op")
        if op=="stop":
            break
        if active is not None:
            active.value=req.get("id") or 0  # Names the culprit if this process dies.
        response={"id":req.get("id"),"op":op,"generation":req.get("generation"),
                  "slot":req.get("slot"),"epoch":req.get("epoch")}
        try:
            if op == "align_single":
                from ..core.alignment import _check_pdf
                with fitz.open(req["path"]) as single:
                    _check_pdf(single)
                    page = single[0]
                    w, h = max(page.rect.width, 1.0), max(page.rect.height, 1.0)
                    scale = min(MAX_SCALE, 1050 / w, 1600 / h, (3_900_000 / (w * h)) ** .5)
                    response.update(status="ok", image=render_region(single, 0, tuple(page.rect), scale))
            elif op in ("align_preview", "align_detail"):
                from ..core.alignment import render_pair
                response.update(
                    status="ok",
                    **render_pair(req["source"], req["reference"],
                                  width=2400 if op=="align_detail" else 1050),
                )
            elif op=="align_export":
                from ..core.alignment import export_aligned
                details = export_aligned(
                    req["source"], req["reference"], req["destination"],
                    percent=float(req["percent"]),
                    x_mm=float(req["x_mm"]), y_mm=float(req["y_mm"]),
                    allow_visual_only=bool(req.get("allow_visual_only", False)),
                )
                response.update(
                    status="ok", destination=req["destination"], **details,
                )
            elif op=="images_to_pdf":
                from ..core.image_io import images_to_pdf
                count=images_to_pdf(req["paths"],req["destination"],req["paper"],
                                    req["orientation"],req["margin"],req["dpi"])
                response.update(status="ok",count=count,destination=req["destination"])
            elif op in ("print_inspect","print_render"):
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.printing import inspect_print, inspect_print_choices, render_print
                args=(registry,req["pages"],req["fine_angles"],req["geometries"],
                      req["area"],req["mode"])
                if op=="print_inspect":
                    if req.get("alternate_area") is not None:
                        plans, indices=inspect_print_choices(*args[:4], [req["area"],req["alternate_area"]],req["mode"])
                        response.update(status="ok",plans=plans,layout_indices=indices)
                    else:
                        response.update(status="ok",plans=inspect_print(*args))
                else:
                    response.update(status="ok",**render_print(*args,req["dpi"]))
            elif op in ("process_preview","process_export"):
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.processing import preview,export_processed
                args=(registry,req["pages"],req["fine_angles"],req["geometries"],req["settings"])
                if op=="process_preview":
                    response.update(status="ok",**preview(*args,req["index"]))
                else:
                    count=export_processed(*args,req["destination"],req.get("apply_indices"))
                    response.update(status="ok",count=count,destination=req["destination"])
            elif op=="output_split":
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.output import split_edited
                files=split_edited(registry,req["pages"],req["fine_angles"],req["geometries"],
                                   req["destination_dir"],req["prefix"])
                response.update(status="ok",count=len(files),files=[str(p) for p in files])
            elif op=="page_check":
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.page_check import find_pages
                response.update(status="ok",found=find_pages(registry,req["pages"],req["turnable"]))
            elif op=="export_images":
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.image_io import export_images
                files=export_images(registry,req["pages"],req["fine_angles"],req["geometries"],
                                    req["rows"],req["directory"],req["prefix"],req["fmt"],
                                    req["dpi"],req["quality"])
                response.update(status="ok",count=len(files),files=[str(p) for p in files])
            elif op in ("geometry_preview", "geometry_source", "geometry_export", "geometry_validate"):
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                from ..core import page_geometry
                if op == "geometry_validate":
                    page_geometry.validate_application(registry,req["pages"],req["fine"],
                                                       req["config"],req["context_pages"])
                    response.update(status="ok")
                elif op == "geometry_source":
                    response.update(status="ok", **page_geometry.source_preview(
                        registry, req["pages"], req["fine"]))
                elif op == "geometry_preview":
                    response.update(status="ok", **page_geometry.preview(
                        registry, req["pages"], req["fine"], req["config"]))
                else:
                    count = page_geometry.export(registry, req["pages"], req["fine"],
                                                 req["config"], req["destination"])
                    response.update(status="ok", count=count, destination=req["destination"])
            elif op == "add_blank":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                sizes, labels = registry.add_blank(req["width"], req["height"], req["remaining"])
                response.update(status="ok", sizes=sizes, labels=labels,
                                stamps=[registry.sources[-1].stamp])
            elif op == "add_sources":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                before = len(registry.sources)
                sizes, labels = registry.add(req["paths"], req["remaining"])
                response.update(status="ok", sizes=sizes, labels=labels,
                                stamps=[s.stamp for s in registry.sources[before:]])
            elif op=="open":
                # Keep the current document until the new one is fully usable.
                opened,opened_registry=open_document(req["path"])
                try:
                    import os
                    response.update(status="ok",sizes=page_metadata(opened),
                                    count=len(opened),form_pages=form_pages(opened),
                                    stamps=[opened_registry.sources[0].stamp],
                                    file_bytes=os.path.getsize(opened.name))
                except Exception:
                    opened.close()
                    raise
                if document is not None:
                    document.close()
                edited.clear()
                document,registry,generation=opened,opened_registry,req["generation"]
            elif op=="restore":
                edited.clear()
                document,registry=restore_documents(req["journal"])
                generation=req["journal"][0]["generation"]
                response.update(status="ok")
            elif op in ("render","thumb"):
                if document is None or req.get("generation")!=generation:
                    continue
                page_no=req["page"]
                delta=req.get("rotation",0)
                if delta not in (0,90,180,270):
                    raise ValueError("Invalid page rotation")
                if req.get("geometry") is not None:
                    # Thumbnails would push the page on screen out of the memory.
                    image=edited.draw(registry,(page_no,delta),req.get("fine",0),req["geometry"],
                        lambda page: render_region(page,0,tuple(req["clip"]),float(req["scale"]))
                                     if op=="render" else render_thumbnail(page,0),
                        keep=op=="render")
                    response.update(status="ok",page=page_no,image=image)
                    try: results.put(response,timeout=1.0)
                    except (queue.Full,ValueError,OSError): pass
                    continue
                source, local = registry.locate(page_no)
                source.verify()
                if source.path is None:
                    opened = fitz.open()
                    width, height = source.sizes[local]
                    opened.new_page(width=width, height=height)
                else:
                    opened = document if source.number == 0 else fitz.open(source.path)
                try:
                    opened[local].set_rotation((source.rotations[local]+delta)%360)
                    image=(render_region(opened,local,tuple(req["clip"]),float(req["scale"]))
                           if op=="render" else render_thumbnail(opened,local))
                finally:
                    if opened is not document:
                        opened.close()
                response.update(status="ok",page=page_no,image=image)
            elif op in ("export","output_pdf"):
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                registry.protect_target(req["destination"])
                if req.get("purpose")=="document":
                    from ..core.document_save import save_document
                    response.update(save_document(registry,req["pages"],req.get("fine_angles"),
                        req.get("geometries"),req["destination"],req.get("approved"),req.get("token","")))
                else:
                    from ..core.export import save_edited_pdf
                    from ..core.page_geometry import session_source
                    with session_source(registry,req["pages"],req.get("fine_angles"),req.get("geometries")) as (path,pages,fine):
                        count=save_edited_pdf(path,req["destination"],pages,fine_angles=fine,
                                              temporary_token=req.get("token",""))
                    response.update(status="ok",count=count)
                response.update(destination=req["destination"])
            elif op=="optimize_lossless":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.optimize import optimize_pdf_lossless
                details = optimize_pdf_lossless(
                    document.name, req["destination"],
                )
                response.update(status="ok", destination=req["destination"],
                                **details)
            elif op=="extract_selected":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.export import save_edited_pdf
                registry.protect_target(req["destination"])
                from ..core.page_geometry import session_source
                with session_source(registry,req["pages"],configs=req.get("geometries")) as (path,pages,fine):
                    count = save_edited_pdf(path, req["destination"], pages)
                response.update(status="ok", count=count,
                                destination=req["destination"])
            elif op=="split_selected":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.page_extract import split_selected_pdf
                from ..core.page_geometry import session_source
                with session_source(registry,req["pages"],configs=req.get("geometries")) as (path,pages,fine):
                    files = split_selected_pdf(path, req["destination_dir"], pages, req["prefix"])
                response.update(status="ok", count=len(files),
                                files=[str(p) for p in files])
            elif op=="split_groups":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.page_partition import export_partitioned_pdf
                from ..core.page_geometry import session_source
                with session_source(registry,req["pages"],configs=req.get("geometries")) as (path,pages,fine):
                    parts = export_partitioned_pdf(path, req["destination_dir"], pages, req["prefix"], req["mode"],
                                                   size=req.get("size"), boundaries=req.get("boundaries"))
                response.update(status="ok",count=len(parts),
                                files=[str(p) for p in parts])
            elif op=="roi_export":
                if document is None or req.get("generation")!=generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.crop import NormalizedROI, export_region_pngs
                # Read only the already-opened source file, never an untrusted
                # path supplied by the exporting caller.
                source_path = document.name
                roi=NormalizedROI(*req["roi"])
                paths=export_region_pngs(source_path,req["destination_dir"],
                                          roi,req["pages"],dpi=req.get("dpi",200))
                response.update(status="ok",count=len(paths),
                                files=[str(path) for path in paths])
            elif op=="roi_sheet_export":
                if document is None or req.get("generation") != generation:
                    raise RuntimeError("PDF document is not open")
                from ..core.roi_sheet import save_roi_contact_sheet
                sheets = save_roi_contact_sheet(
                    req["files"], req["sources"], req["destination"],
                )
                response.update(status="ok",count=sheets,
                                destination=req["destination"])
            else:
                raise ValueError(f"Unknown operation {op!r}")
        except Exception as exc:
            response.update(status="error",message=str(exc))
        try: results.put(response,timeout=1.0)
        except (queue.Full,ValueError,OSError): pass
    if document is not None:
        document.close()
