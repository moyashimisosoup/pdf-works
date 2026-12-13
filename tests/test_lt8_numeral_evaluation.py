from pathlib import Path
import sys
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lt8_numeral_evaluation import prepare,recognize_vertical,combine,read_labels

def test_input_contract():
    a=np.full((20,70),210,np.uint8);a[8:12,8:62]=10
    x=prepare(a)
    assert x.shape==(1,1,128,128) and x.dtype==np.float32
    assert x[0,0,0,0]==210 and x.min()<40
    with pytest.raises(ValueError):prepare(a.astype(float))

def test_literal_no_coercion():
    a=np.full((40,80),255,np.uint8);a[18:22,8:72]=0
    assert recognize_vertical(a,lambda im:("一",.91))=="一"
    assert recognize_vertical(a,lambda im:("ニ",.99)) is None
    assert recognize_vertical(a,lambda im:("一",.69)) is None
    assert recognize_vertical(np.full_like(a,255),lambda im:("一",.99)) is None

def test_conflicts():
    assert combine("二",{"raw":"二","classwise":"二"},{},"二")["lt8_mixed_agree"]=="二"
    assert combine("二",{"raw":"二","classwise":"二"},{"classwise":"2"},"二")["lt8_mixed_agree"] is None
    assert combine("二",{"raw":"二","classwise":"二"},{},"三")["lt8_mixed_baseline_guard"] is None
    assert combine(None,{},{"classwise":"2"},None)["lt8_mixed_agree"]=="2"
    with pytest.raises(ValueError):read_labels(b"[]")
