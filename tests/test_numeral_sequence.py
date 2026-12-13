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
