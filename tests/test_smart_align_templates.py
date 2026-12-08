import json
import pytest
from pdf_works.core.smart_align.templates import load_template, save_template

SHA="a"*64
ANCHORS=[(.05,.05,.2,.15),(.7,.05,.9,.15),(.05,.7,.2,.8),(.7,.8,.9,.9)]
ROI=(.4,.1,.6,.2)

def test_reuse_exact_reference_and_no_overwrite(tmp_path):
    path=tmp_path/"template.json"
    save_template(path,SHA,ROI,ANCHORS)
    assert load_template(path,SHA)["anchors"]==tuple(ANCHORS)
    assert load_template(path,SHA)["roi"]==ROI
    assert set(json.loads(path.read_text()))=={"schema","reference_sha256","roi","anchors"}
    original=path.read_bytes()
    with pytest.raises((ValueError,FileExistsError)):
        save_template(path,SHA,None,[])
    assert path.read_bytes()==original
    with pytest.raises(ValueError):
        load_template(path,"b"*64)

def test_reject_overlapping_and_invalid_template(tmp_path):
    path=tmp_path/"template.json"
    with pytest.raises(ValueError):
        save_template(path,SHA,ANCHORS[0],ANCHORS)
    assert not path.exists()
    with pytest.raises(ValueError):
        save_template(path,SHA,ROI,[ANCHORS[0]]*4)
    path.write_text('{"schema":1,"reference_sha256":"'+SHA+'","roi":[0,0,NaN,1],"anchors":[]}')
    with pytest.raises(ValueError):
        load_template(path,SHA)
    path.write_bytes(b" "*16385)
    with pytest.raises(ValueError):
        load_template(path,SHA)
