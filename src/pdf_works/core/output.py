"""Scope-aware split using the same edited snapshot as Save As."""
from pathlib import Path
from tempfile import TemporaryDirectory
from .page_geometry import session_source
from .export import save_edited_pdf
from .page_partition import export_partitioned_pdf


def split_edited(registry,pages,fine,configs,folder,prefix):
    if not 1<=len(pages)<=500:
        raise ValueError("対象は1〜500ページです")
    with TemporaryDirectory(prefix="pdfworks-output-") as tmp:
        stage=Path(tmp)/"edited.pdf"
        with session_source(registry,pages,fine,configs) as (source,specs,ticks):
            save_edited_pdf(source,stage,specs,fine_angles=ticks)
        return export_partitioned_pdf(stage,folder,[(i,0) for i in range(len(pages))],
                                      prefix,"fixed",size=1)
