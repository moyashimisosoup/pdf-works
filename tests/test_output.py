import pytest
from pdf_works.core.output import split_edited


def test_split_edited_order_rotation_and_exclusive_output(tmp_path):
    import pymupdf as fitz
    from pdf_works.core.source_registry import SourceRegistry
    source=tmp_path/"source.pdf"
    with fitz.open() as doc:
        doc.new_page(width=200,height=300).insert_text((20,30),"ONE")
        doc.new_page(width=200,height=300).insert_text((20,30),"TWO")
        doc.save(source)
    original=source.read_bytes()
    registry=SourceRegistry()
    with fitz.open(source) as doc:
        registry.register_initial(source,doc)
    args=(registry,[(1,90),(0,0)],[0,10],[None,None],tmp_path,"test")
    files=split_edited(*args)
    assert len(files)==2
    with fitz.open(files[0]) as first:
        assert first[0].rotation==90
        assert "TWO" in first[0].get_text()
    with fitz.open(files[1]) as second:
        assert "ONE" in second[0].get_text()
    with pytest.raises(FileExistsError):
        split_edited(*args)
    assert source.read_bytes()==original
