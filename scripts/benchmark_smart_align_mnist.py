"""Offline benchmark on user-supplied public MNIST test files. No uploads/downloads."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import struct
import time

import numpy as np

from pdf_works.core.smart_align.digits import MnistOnnx, propose_number

MODEL_SHA="5c688690f8bacf667d4c2074af5ad0646ca328d7ab03eccf944a65b320171bdd"
IMAGE_SHA="8d422c7b0a1c1c79245a5bcf07fe86e33eeafee792b84584aec276f5a2dbc4e6"
LABEL_SHA="f7ae60f92e00ec6debd23a6088c31dbd2371eca3ffa0defaefb259924204aec6"


def checked(path,digest,maximum):
    data=Path(path).read_bytes()
    if len(data)>maximum or sha256(data).hexdigest()!=digest:
        raise ValueError("public dataset checksum mismatch")
    return gzip.decompress(data)


def number_benchmark(images,labels,model):
    """Compose numbers 1–40 from public isolated digits; not real answer sheets."""
    rng=np.random.default_rng(5005)
    pools=[np.flatnonzero(labels==n) for n in range(10)]
    results={}
    for gap in (2,6):
        correct=wrong=abstained=0
        for n in range(1,41):
            for _ in range(25):
                glyphs=[]
                for char in str(n):
                    glyph=images[rng.choice(pools[int(char)])]
                    xs=np.flatnonzero(np.any(glyph>16,axis=0))
                    glyphs.append(glyph[:,xs[0]:xs[-1]+1])
                width=sum(g.shape[1] for g in glyphs)+gap*(len(glyphs)-1)
                ink=np.zeros((36,width+8),np.uint8)
                offset=4
                for glyph in glyphs:
                    dy=int(rng.integers(2,7))
                    ink[dy:dy+28,offset:offset+glyph.shape[1]]=glyph
                    offset+=glyph.shape[1]+gap
                result=propose_number(255-ink,model,max_digits=2)
                if result.text is None:
                    abstained+=1
                elif result.text==str(n):
                    correct+=1
                else:
                    wrong+=1
        results[f"gap_{gap}px"]={"samples":1000,"correct":correct,"wrong":wrong,
                                  "abstained":abstained}
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("images")
    p.add_argument("labels")
    p.add_argument("--limit",type=int,default=1000)
    args=p.parse_args()
    if not 1<=args.limit<=10000:
        p.error("limit must be 1–10000")
    model=MnistOnnx(args.model,MODEL_SHA)
    images=checked(args.images,IMAGE_SHA,2_000_000)
    labels=checked(args.labels,LABEL_SHA,10_000)
    if struct.unpack(">4I",images[:16])!=(2051,10000,28,28) or struct.unpack(">2I",labels[:8])!=(2049,10000):
        raise ValueError("unexpected IDX header")
    x=np.frombuffer(images[16:],np.uint8).reshape(10000,28,28)
    y=np.frombuffer(labels[8:],np.uint8)
    baseline=correct=wrong=abstained=0
    start=time.perf_counter()
    for image,label in zip(x[:args.limit],y[:args.limit]):
        baseline+=int(np.argmax(model(image.astype(np.float32)[None,None]/255))==label)
        # Full preprocessing pipeline: simulate a white paper ROI.
        roi=np.pad(255-image,((4,4),(4,4)),constant_values=255)
        result=propose_number(roi,model,max_digits=1)
        if result.text is None:
            abstained+=1
        elif result.text==str(label):
            correct+=1
        else:
            wrong+=1
    report={"samples":args.limit,"direct_correct":baseline,"pipeline_correct":correct,
            "pipeline_wrong":wrong,"pipeline_abstained":abstained,
            "elapsed_seconds":round(time.perf_counter()-start,3),
            "scope":"public MNIST isolated digits, not actual scanned school answers"}
    report["composed_numbers_1_to_40"]=number_benchmark(x,y,model)
    print(json.dumps(report,indent=2))
    if baseline/args.limit<.90 or correct/args.limit<.70:
        raise SystemExit("basic inference/preprocessing gate failed")


if __name__=="__main__":
    main()
