from pathlib import Path
import sys
import numpy as np
import torch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from numeral_sequence import ALPHABET,TOKENS,greedy,apply,merge_sequences,SequenceNet,calibrate

def test_ctc_preserves_symbols_and_repeats():
    ids=[TOKENS["二"],TOKENS["二"],0,TOKENS["二"],TOKENS["+"],0,TOKENS["十"]]
    p=np.eye(len(ALPHABET)+1)[ids]
    assert greedy(p)==("二二+十",1.)
    assert apply(("二二+十",1.,1.),["二十"],(4,.5,.5),{})["raw"] is None

def test_axis_and_shape():
    for vertical in (True,False):
        model=SequenceNet(vertical)
        x=torch.zeros(2,1,160,48) if vertical else torch.zeros(2,1,48,160)
        logits,v=model(x)
        assert logits.shape==(2,40,len(ALPHABET)+1) and v.shape==(2,)

def test_route_conflict():
    assert merge_sequences({"classwise":"十","raw":"十"},{"classwise":"10","raw":"10"})["sequence_mixed"] is None
    assert merge_sequences({"classwise":"十","raw":"十"},{"raw":"10"})["sequence_mixed_guarded"] is None
    assert merge_sequences({"classwise":"十","raw":"十"},{})["sequence_mixed"]=="十"

def test_calibration_negative_is_not_correct():
    readings=[("二十",.99,.99)]*6+[("二十",.99,.99)]
    overall,rules=calibrate(readings,["二十"]*6+["二十+"],torch.tensor([1.]*6+[0.]),["二十"])
    assert not rules and overall[0]==0

def test_alignment_preserves_order_and_blank():
    from numeral_sequence import aligned_sample,make_data,input_digest
    def make(text,ori,pool,rng):
        im=np.full((52,52),255,np.uint8)
        if text:im[10:42,17:36]=0
        return im
    for direction in ("vertical","horizontal"):
        im,labels=aligned_sample("二十六",direction,make,None,np.random.default_rng(12))
        assert im.shape==((160,48) if direction=="vertical" else (48,160))
        assert labels[labels>0].tolist()==[TOKENS[c] for c in "二十六"]
        blank,bl=aligned_sample("",direction,make,None,np.random.default_rng(12))
        assert not blank.any() and not bl.any()
    def normal(im,w,h):return np.zeros((h,w),np.float32)
    args=("horizontal",["1","2"],make,None,123,2,8,normal)
    x,t,y,axis,al=make_data(*args)
    assert axis.sum()<len(axis) and (al[~axis]==-100).all()
    assert input_digest(x,t,y,axis,al)==input_digest(*make_data(*args))

def test_multiview_no_conflict_and_no_raw_only_rescue():
    from sequence_local_bundle import sequence_views
    image=np.full((30,30),180,np.uint8)
    yes=lambda im:{"raw":"二十六","classwise":"二十六"}
    no=lambda im:{}
    assert sequence_views(image,yes,no)["sequence_stable"]=="二十六"
    assert sequence_views(image,yes,lambda im:{"raw":"26","classwise":"26"})["sequence_supported"] is None
    assert sequence_views(image,lambda im:{"raw":"二十六"},no)["sequence_supported"] is None
    assert sequence_views(None,yes,no)==dict.fromkeys(("sequence_stable","sequence_vote","sequence_supported"))

def test_local_bundle_destination_guard(tmp_path,monkeypatch):
    from sequence_local_bundle import check_local_destination
    import pytest
    monkeypatch.setenv("CI","true")
    with pytest.raises(ValueError):check_local_destination(tmp_path/"new")
    monkeypatch.delenv("CI",raising=False);monkeypatch.delenv("GITHUB_ACTIONS",raising=False)
    assert check_local_destination(tmp_path/"new")==tmp_path/"new"
    with pytest.raises(FileExistsError):check_local_destination(tmp_path)

def test_local_bundle_roundtrip_and_tamper(tmp_path,monkeypatch):
    # Constant synthetic ONNX fixtures only, never trained weights or real crops.
    import hashlib
    import json
    import cv2
    import onnx
    from onnx import helper,TensorProto,numpy_helper
    import pytest
    from sequence_local_bundle import load_bundle,local_predictor
    root=tmp_path/"fixture";root.mkdir()
    models={}
    for direction,shape in (("vertical",[1,1,160,48]),("horizontal",[1,1,48,160])):
        logits=np.full((1,40,len(ALPHABET)+1),-15,np.float32)
        logits[:,:,0]=15
        if direction=="vertical":
            logits[0,10,0]=-15
            logits[0,10,TOKENS["二"]]=15
        v=np.array([15.],np.float32)
        graph=helper.make_graph([
            helper.make_node("Constant",[],["logits"],value=numpy_helper.from_array(logits)),
            helper.make_node("Constant",[],["validity"],value=numpy_helper.from_array(v))
        ],"synthetic_fixture",[helper.make_tensor_value_info("ink",TensorProto.FLOAT,shape)],
        [helper.make_tensor_value_info("logits",TensorProto.FLOAT,list(logits.shape)),
         helper.make_tensor_value_info("validity",TensorProto.FLOAT,[1])])
        model=helper.make_model(graph,opset_imports=[helper.make_opsetid("",17)])
        model.ir_version=10
        raw=model.SerializeToString()
        (root/f"sequence-{direction}.onnx").write_bytes(raw)
        models[direction]={"direction":direction,"alphabet":list(ALPHABET),"bytes":len(raw),
            "sha256":hashlib.sha256(raw).hexdigest(),"onnx_parity":True,"global_rule":[0,1.1,1.1],
            "classwise_rules":{"二":[6,.8,.8]} if direction=="vertical" else {}}
    (root/"receipt.json").write_text(json.dumps({"schema":1,"models":models}),encoding="utf-8")
    crop=tmp_path/"synthetic.png"
    im=np.full((40,40),255,np.uint8);im[10:13,5:35]=0;im[25:28,5:35]=0
    assert cv2.imwrite(str(crop),im)
    predict,receipt=local_predictor(root)
    assert predict(crop,"kanji_vertical")==predict(crop,"arabic_horizontal")==predict(crop,"negative_vertical")==2
    assert receipt["vertical"]==models["vertical"]["sha256"]
    p=root/"sequence-horizontal.onnx"
    p.write_bytes(p.read_bytes()+b"x")
    with pytest.raises(ValueError,match="receipt mismatch"):load_bundle(root)

def test_local_sequence_review_reader_preserves_and_holds():
    from pdf_works.core.smart_align.sequence_runtime import propose_local_sequence
    im=np.full((40,40),255,np.uint8);im[10:13,5:35]=0;im[25:28,5:35]=0
    ref=np.full_like(im,255);before=im.copy()
    v=lambda x:{"classwise":"二","raw":"二"}
    h=lambda x:{}
    r=propose_local_sequence(im,ref,v,h)
    assert r.text=="二" and r.reason=="sequence_local_review_required"
    assert np.array_equal(im,before)
    assert propose_local_sequence(im,ref,v,lambda x:{"classwise":"2"}).text is None
    assert propose_local_sequence(im,ref,v,h,maximum=1).text is None
    assert propose_local_sequence(ref,ref,v,h).text is None
