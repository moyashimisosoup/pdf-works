"""Synthetic A4 40-page geometry and handwritten-number throughput benchmark.

Uses only public MNIST test fixtures (same pinned hashes as single-digit CI).
No school data, no output uploads, no claim of real scanner accuracy.
"""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import cv2
import pymupdf as fitz
import numpy as np

from benchmark_smart_align_mnist import checked, IMAGE_SHA, LABEL_SHA, MODEL_SHA
from pdf_works.core.smart_align.digits import MnistOnnx
from pdf_works.core.smart_align.pdf_probe import analyze
from pdf_works.core.smart_align.export import export_reviewed, fingerprint

W,H=1190,1684
DPI=144
ANCHORS=((100,90,340,205),(820,100,1060,215),
         (90,1100,330,1215),(820,1460,1060,1575))
ROI=(460,290,730,395)


def sheet():
    base=np.full((H,W),255,np.uint8)
    for (x,y,xx,yy),text in zip(ANCHORS,("FORM A 2026","CLASS ID","QUESTION 12","END 40")):
        cv2.rectangle(base,(x+8,y+8),(xx-9,yy-9),0,3)
        cv2.putText(base,text,(x+14,y+58),cv2.FONT_HERSHEY_SIMPLEX,.78,0,2,cv2.LINE_AA)
        cv2.circle(base,(x+35,y+83),8,0,2)
    x,y,xx,yy=ROI
    cv2.rectangle(base,(x+4,y+4),(xx-5,yy-5),0,2)
    for y in range(470,1400,125):
        cv2.rectangle(base,(390,y),(790,y+75),120,1)
        cv2.putText(base,str(y//125),(350,y+35),cv2.FONT_HERSHEY_SIMPLEX,.7,0,2)
    return base


def put_digit(canvas,number,x,y,images,pools,rng):
    for char in str(number):
        glyph=images[rng.choice(pools[int(char)])]
        glyph=cv2.resize(glyph,(56,56),interpolation=cv2.INTER_LINEAR)
        target=canvas[y:y+56,x:x+56]
        np.minimum(target,255-glyph,out=target)
        x+=65


def page(doc,image,rotation):
    p=doc.new_page(width=W/2,height=H/2)
    p.insert_image(p.rect,stream=cv2.imencode(".png",image)[1].tobytes())
    p.set_rotation(rotation)


def benchmark(model_path,images_path,labels_path):
    images=np.frombuffer(checked(images_path,IMAGE_SHA,2_000_000)[16:],np.uint8).reshape(10000,28,28)
    labels=np.frombuffer(checked(labels_path,LABEL_SHA,10_000)[8:],np.uint8)
    pools=[np.flatnonzero(labels==i) for i in range(10)]
    predictor=MnistOnnx(model_path,MODEL_SHA)
    rng=np.random.default_rng(500540)
    base=sheet()
    numbers=rng.permutation(np.arange(1,41)).tolist()
    transforms=[]
    rotations=[]
    with TemporaryDirectory(prefix="smart-align-batch-") as directory:
        reference,scan,dest=(Path(directory)/name for name in ("reference.pdf","scan.pdf","out.pdf"))
        with fitz.open() as doc:
            page(doc,base,0)
            doc.save(reference)
        with fitz.open() as doc:
            for i,n in enumerate(numbers):
                image=base.copy()
                put_digit(image,n,500,315,images,pools,rng)
                for y in range(490,1400,125):
                    cv2.putText(image,"answer",(420,y+40),cv2.FONT_HERSHEY_SIMPLEX,.65,50,2)
                angle=(0,1.2,-1.8,2.4)[i%4]
                scale=(1.,.99,1.015,1.025)[(i//4)%4]
                transform=cv2.getRotationMatrix2D(((W-1)/2,(H-1)/2),angle,scale)
                transform[:,2]+=[int(rng.integers(-16,17)),int(rng.integers(-16,17))]
                warped=cv2.warpAffine(image,transform,(W,H),borderValue=255)
                rotation=180 if i%3==0 else 0
                page(doc,warped,rotation)
                transforms.append(transform)
                rotations.append(rotation)
            doc.save(scan,deflate=True)
        original=fingerprint(scan)
        normalize=lambda r:(r[0]/W,r[1]/H,r[2]/W,r[3]/H)
        t=time.perf_counter()
        report=analyze(reference,[scan],tuple(map(normalize,ANCHORS)),
                       number_roi=normalize(ROI),dpi=DPI,predictor=predictor)
        duration=time.perf_counter()-t
        # Independent points in reference physical coordinates, not anchor residuals.
        landmarks=np.array([[35,35,1],[W/2-35,35,1],[W/4,H/4,1],
                            [35,H/2-35,1],[W/2-35,H/2-35,1]],float).T
        pixel=np.array([[2,0,-.5],[0,2,-.5],[0,0,1]],float)
        errors=[]
        orientation_correct=orientation_wrong=geometry_hold=correct=wrong=hold=0
        for n,rotation,m,p in zip(numbers,rotations,transforms,report["pages"]):
            if p["display_points_matrix"] is None:
                geometry_hold+=1
            else:
                r=p["registration"]["rotation_cw"]
                orientation_correct+=int(r==rotation)
                orientation_wrong+=int(r!=rotation)
                warp=np.vstack([m,[0,0,1]])
                display=np.eye(3) if not rotation else np.array([[-1,0,W/2],[0,-1,H/2],[0,0,1]])
                scan_points=display@np.linalg.inv(pixel)@warp@pixel@landmarks
                actual=np.asarray(p["display_points_matrix"])@scan_points
                errors.extend((np.linalg.norm(actual-landmarks[:2],axis=0)*25.4/72).tolist())
            suggestion=(p.get("number") or {}).get("text")
            if suggestion is None:
                hold+=1
            elif suggestion==str(n):
                correct+=1
            else:
                wrong+=1
        result={"pages":40,"analysis_seconds":round(duration,3),
                "orientation_correct":orientation_correct,"orientation_wrong":orientation_wrong,
                "geometry_hold":geometry_hold,"number_correct":correct,"number_wrong":wrong,
                "number_hold":hold,"landmark_count":len(errors),
                "landmark_median_mm":round(float(np.median(errors)),4) if errors else None,
                "landmark_p95_mm":round(float(np.percentile(errors,95)),4) if errors else None,
                "scope":"synthetic A4, public MNIST digits, known geometry; not actual scanner data"}
        if geometry_hold==0:
            # Simulate review with fixture ground truth, not automatic user approval.
            indices=sorted(range(40),key=numbers.__getitem__)
            reviews=[dict(source=1,page=i+1,confirmed=True,allow_paper_clipping=True) for i in indices]
            t=time.perf_counter()
            output=export_reviewed([scan],report,reviews,dest)
            result["export_seconds"]=round(time.perf_counter()-t,3)
            result["export_pages"]=output["pages"]
            assert fingerprint(scan)==original
        print(json.dumps(result,indent=2),flush=True)
        if orientation_wrong or orientation_correct<32 or not errors:
            raise SystemExit("synthetic geometry regression gate failed")
        return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("images")
    p.add_argument("labels")
    args=p.parse_args()
    benchmark(args.model,args.images,args.labels)
