"""Research-only tests; dedicated CI installs all dependencies explicitly."""
from pathlib import Path
import sys
import numpy as np
import pytest
torch=pytest.importorskip("torch",reason="isolated CTC research dependency")
pytest.importorskip("onnxruntime",reason="isolated CTC research dependency")
pytest.importorskip("onnx",reason="isolated CTC research dependency")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from numeral_sequence import ALPHABET,TOKENS,greedy,apply,merge_sequences,SequenceNet,calibrate

def test_axis_and_shape():
    for vertical in (True,False):
        model=SequenceNet(vertical)
        x=torch.zeros(2,1,160,48) if vertical else torch.zeros(2,1,48,160)
        logits,v=model(x)
        assert logits.shape==(2,40,len(ALPHABET)+1) and v.shape==(2,)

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
    # Exercise the actual local worker with the same verified ONNX fixtures,
    # including a rotated PDF page, blank ROI, review gate and separate output.
    # Constant logits test wiring only, NOT recognition accuracy.
    import fitz
    from pdf_works.core.smart_align.task import execute
    from pdf_works.core.smart_align.export import fingerprint
    height,width=720,520
    anchors=((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))
    base=np.full((height,width),255,np.uint8)
    for (x,y,xx,yy),label in zip(anchors,("FORM A","ID BOX","Q 12","END 7")):
        cv2.rectangle(base,(x+4,y+4),(xx-5,yy-5),0,2)
        cv2.putText(base,label,(x+7,y+32),cv2.FONT_HERSHEY_SIMPLEX,.55,0,1,cv2.LINE_AA)
    marked=base.copy()
    marked[211:214,230:260]=0
    marked[226:229,230:260]=0
    ref,scan,dest=(tmp_path/n for n in ("ref.pdf","scan.pdf","result.pdf"))
    for path,pages in ((ref,[(base,0)]),(scan,[(marked,180),(base,0)])):
        with fitz.open() as doc:
            for image,angle in pages:
                page=doc.new_page(width=width,height=height)
                page.insert_image(page.rect,stream=cv2.imencode(".png",image)[1].tobytes())
                page.set_rotation(angle)
            doc.save(path)
    original=(fingerprint(ref),fingerprint(scan))
    progress=[]
    args=dict(reference_path=str(ref),scan_paths=[str(scan)],
              reference_sha256=original[0],anchors=[(x/width,y/height,xx/width,yy/height) for x,y,xx,yy in anchors],
              number_roi=(215/width,195/height,275/width,245/height),
              dpi=72,number_mode="sequence_local",sequence_bundle=str(root),number_maximum=40)
    report=execute("analyze",args,lambda done,total:progress.append((done,total)))
    assert progress==[(1,2),(2,2)]
    assert report["experimental_sequence_receipt"]==receipt
    assert all(p["review_required"] and p["display_points_matrix"] is not None for p in report["pages"])
    assert report["pages"][0]["number"]["text"]=="二"
    assert report["pages"][1]["number"]["text"] is None
    export_args=dict(reference_path=str(ref),scan_paths=[str(scan)],report=report,
                     reviews=[{"source":1,"page":1,"confirmed":True,"allow_paper_clipping":True}],
                     destination=str(dest))
    # Export signature verified separately below; incomplete review must not save.
    from pdf_works.core.smart_align.export import export_reviewed
    with pytest.raises(ValueError):
        export_reviewed([str(scan)],report,export_args["reviews"],dest)
    assert not dest.exists()
    reviews=[{"source":1,"page":i,"confirmed":True,"allow_paper_clipping":True} for i in (2,1)]
    assert export_reviewed([str(scan)],report,reviews,dest)["pages"]==2
    with fitz.open(dest) as out:assert len(out)==2
    assert (fingerprint(ref),fingerprint(scan))==original
    p=root/"sequence-horizontal.onnx"
    p.write_bytes(p.read_bytes()+b"x")
    with pytest.raises(ValueError,match="receipt mismatch"):load_bundle(root)

