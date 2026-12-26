import pytest
from pdf_works.core.processing import tone_table,preview,export_processed


def quality(**kw):
    return dict(kind="quality",mode="gray",brightness=15,contrast=120,
                white=230,threshold=160,edge=0,dpi=150)|kw


def stamp(**kw):
    return dict(kind="stamp",position="footer",text="COPY",number=True,
                start=4,size=12,opacity=70)|kw


@pytest.fixture
def source(tmp_path):
    import pymupdf as fitz
    from pdf_works.core.source_registry import SourceRegistry
    path=tmp_path/"source.pdf"
    with fitz.open() as doc:
        for _ in range(2):
            page=doc.new_page(width=240,height=320)
            page.insert_text((20,40),"ORIGINAL")
            page.draw_rect(fitz.Rect(20,80,120,120),color=(.5,.5,.5),fill=(.5,.5,.5))
        doc.save(path)
    registry=SourceRegistry()
    with fitz.open(path) as doc:
        registry.register_initial(path,doc)
    return registry,path


def test_tone_table():
    table=tone_table(quality())
    assert len(table)==256 and table[255]==255 and table[128]==143
    assert set(tone_table(quality(mode="binary")))=={0,255}
    with pytest.raises(ValueError):
        tone_table(quality(dpi=10000))


def test_quality_preview_and_output(source,tmp_path):
    import pymupdf as fitz
    registry,path=source
    original=path.read_bytes()
    config=quality()
    data=preview(registry,[(0,0)],[0],[None],config,0)
    assert data["before"]["width"]==data["after"]["width"]
    assert data["before"]["samples"]!=data["after"]["samples"]
    target=tmp_path/"quality.pdf"
    assert export_processed(registry,[(1,0),(0,90)],[0,0],[None,None],config,target)==2
    with fitz.open(target) as doc:
        assert len(doc)==2 and doc[1].rect.width==320
        assert doc[0].get_text().strip()==""
        assert len(doc[0].get_images())==1
    assert path.read_bytes()==original
    with pytest.raises(ValueError):
        export_processed(registry,[(0,0)],[0],[None],config,target)


@pytest.mark.parametrize("text",["COPY","確認用"])
def test_vector_stamp_preserves_text(source,tmp_path,text):
    import pymupdf as fitz
    registry,path=source
    original=path.read_bytes()
    target=tmp_path/"stamp.pdf"
    config=stamp(text=text)
    data=preview(registry,[(0,0)],[0],[None],config,0)
    assert data["before"]["samples"]!=data["after"]["samples"]
    assert export_processed(registry,[(0,0),(1,90)],[0,0],[None,None],config,target)==2
    with fitz.open(target) as doc:
        assert "ORIGINAL" in doc[0].get_text()
        assert text in doc[0].get_text().replace(" ","")
        assert "4" in doc[0].get_text()
        assert "5" in doc[1].get_text()
        assert doc[1].rect.width==320
        assert not doc[0].get_images()
    assert path.read_bytes()==original


@pytest.mark.parametrize("settings",[quality(),stamp()])
def test_partial_processing_keeps_other_pages(source,tmp_path,settings):
    import pymupdf as fitz
    registry,path=source
    target=tmp_path/"partial.pdf"
    assert export_processed(registry,[(0,0),(1,0)],[0,0],[None,None],settings,target,[1])==2
    with fitz.open(target) as doc:
        assert "ORIGINAL" in doc[0].get_text()
        assert len(doc[0].get_images())==0
        if settings["kind"]=="quality":
            assert not doc[1].get_text().strip()
            assert len(doc[1].get_images())==1
        else:
            assert "COPY" not in doc[0].get_text()
            assert "COPY" in doc[1].get_text()
            assert "4" in doc[1].get_text()


def test_partial_invalid_indices(source,tmp_path):
    registry,path=source
    target=tmp_path/"bad.pdf"
    with pytest.raises(ValueError):
        export_processed(registry,[(0,0),(1,0)],[0,0],[None,None],quality(),target,[1,1])
    assert not target.exists()
