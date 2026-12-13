from pathlib import Path
import sys
import numpy as np
import pytest
pytest.importorskip("PIL",reason="isolated LT8 research dependency")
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

def test_fixed_routes_and_thresholds():
    from lt8_numeral_evaluation import vertical_diagnostics,fixed_routes
    a=np.full((40,80),255,np.uint8);a[18:22,8:72]=0
    calls=[]
    def model(im):
        calls.append(im.shape)
        return "一",.75
    d=vertical_diagnostics(a,model)
    assert len(calls)==1
    assert d["reason"]=="unique"
    assert fixed_routes(d,None)["lt8_fixed_70"]=="一"
    assert fixed_routes(d,None)["lt8_fixed_85"] is None
    assert fixed_routes(d,"1")["lt8_fixed_mixed"] is None
    assert fixed_routes(d,"二")["lt8_fixed_mixed_guard"] is None
    assert fixed_routes({"candidates":{},"reason":"blank_or_no_ink"},"12")["lt8_fixed_mixed"]=="12"
    ambiguous={"candidates":{"0.5":["一","二"],"0.7":["一","二"],"0.85":["一"]},"reason":"ambiguous"}
    assert fixed_routes(ambiguous,"1")["lt8_fixed_mixed"] is None
    assert recognize_vertical(a,lambda im:("一",.75),.76) is None

def test_layout_views_conflict_holds_and_no_duplicate_vote():
    from lt8_numeral_evaluation import layout_views,vertical_diagnostics,deskew_view
    a=np.full((40,80),255,np.uint8);a[18:22,8:72]=0
    model=lambda im:("一",.91)
    base=vertical_diagnostics(a,model)
    rotated,angle=deskew_view(a)
    assert angle==0 and np.array_equal(rotated,a)
    assert layout_views(a,model,base)["lt8_layout_consensus"]=="一"
    different=lambda im:("二",.91)
    assert layout_views(a,different,base)["lt8_layout_support"] is None
    assert all(v is None for v in layout_views(None,model,base).values())

def test_glyph_diagnostics_never_rescue_top5():
    from lt8_numeral_evaluation import glyph_benchmark
    a=np.full((40,80),255,np.uint8);a[18:22,8:72]=0
    class Fake:
        def top(self,img):return [("ニ",.9),("二",.05)]
    result=glyph_benchmark([("二","procedural",a),("ニ","negative",a)],Fake())
    assert result["counts"]["procedural"]["top5"]==1
    assert result["counts"]["procedural"]["held"]==1
    assert result["counts"]["negative"]["wrong"]==0
