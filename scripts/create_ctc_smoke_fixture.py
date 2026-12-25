"""Generate constant synthetic ONNX wiring fixtures, never learned weights.
Requires onnx only in the external test environment, not the frozen app.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from onnx import helper,TensorProto,numpy_helper
from pdf_works.core.smart_align.sequence_runtime import ALPHABET,TOKENS

def main():
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    args=p.parse_args()
    root=args.output.resolve()
    checkout=Path(__file__).resolve().parents[1]
    if root==checkout or root.is_relative_to(checkout):raise ValueError("fixture outside checkout required")
    root.mkdir(parents=True,exist_ok=False)
    models={}
    for direction,shape in (("vertical",[1,1,160,48]),("horizontal",[1,1,48,160])):
        logits=np.full((1,40,len(ALPHABET)+1),-15,np.float32);logits[:,:,0]=15
        if direction=="vertical":
            logits[0,10,0]=-15;logits[0,10,TOKENS["二"]]=15
        validity=np.array([15.],np.float32)
        graph=helper.make_graph([
            helper.make_node("Constant",[],["logits"],value=numpy_helper.from_array(logits)),
            helper.make_node("Constant",[],["validity"],value=numpy_helper.from_array(validity))],
            "synthetic_fixture",[helper.make_tensor_value_info("ink",TensorProto.FLOAT,shape)],
            [helper.make_tensor_value_info("logits",TensorProto.FLOAT,list(logits.shape)),
             helper.make_tensor_value_info("validity",TensorProto.FLOAT,[1])])
        model=helper.make_model(graph,opset_imports=[helper.make_opsetid("",17)])
        model.ir_version=10
        raw=model.SerializeToString()
        (root/f"sequence-{direction}.onnx").write_bytes(raw)
        models[direction]={"direction":direction,"alphabet":list(ALPHABET),"bytes":len(raw),
            "sha256":hashlib.sha256(raw).hexdigest(),"onnx_parity":True,"global_rule":[0,1.1,1.1],
            "classwise_rules":{"二":[6,.8,.8]} if direction=="vertical" else {}}
    (root/"receipt.json").write_text(json.dumps({"schema":1,"scope":"constant fixture only","models":models}),encoding="utf-8")
if __name__=="__main__":main()
