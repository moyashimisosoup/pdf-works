"""Suggest anchors from an unfilled, same-form reference.

All suggestions require visual review. No promise that printed content is fixed.
"""
import cv2
import numpy as np

from .registration import _gray


def suggest_anchors(reference, excluded=()):
    ref=_gray(reference)
    h,w=ref.shape
    # Choose one textured patch per quadrant, spread the fit/holdout across paper.
    tw,th=max(16,round(w*.20)),max(16,round(h*.10))
    if tw>=w//2 or th>=h//2:
        raise ValueError("reference too small for automatic anchors")
    chosen=[]
    for qx,qy in ((0,0),(1,0),(0,1),(1,1)):
        xlo,xhi=qx*w//2,(qx+1)*w//2
        ylo,yhi=qy*h//2,(qy+1)*h//2
        candidates=[]
        for y in np.linspace(ylo,yhi-th,9,dtype=int):
            for x in np.linspace(xlo,xhi-tw,7,dtype=int):
                rect=(int(x),int(y),int(x+tw),int(y+th))
                if any(max(x,a)<min(x+tw,c) and max(y,b)<min(y+th,d)
                       for a,b,c,d in excluded):
                    continue
                p=ref[y:y+th,x:x+tw]
                if p.std()<12:
                    continue
                corners=cv2.goodFeaturesToTrack(p,maxCorners=80,qualityLevel=.025,
                                                  minDistance=max(3,min(tw,th)/15))
                if corners is None or len(corners)<6:
                    continue
                candidates.append((len(corners),rect))
        if not candidates:
            raise ValueError("not enough distinct printed regions; choose anchors manually")
        best=None
        # Check local uniqueness for the strongest candidates. Reject repetition.
        for count,rect in sorted(candidates,reverse=True)[:8]:
            x,y,xx,yy=rect
            radius=round(.12*min(w,h))
            sx,sy=max(0,x-radius),max(0,y-radius)
            search=ref[sy:min(h,yy+radius),sx:min(w,xx+radius)]
            response=cv2.matchTemplate(search,ref[y:yy,x:xx],cv2.TM_CCOEFF_NORMED)
            dx,dy=x-sx,y-sy
            gap=max(3,round(min(tw,th)*.12))
            response[max(0,dy-gap):dy+gap+1,max(0,dx-gap):dx+gap+1]=-1
            other=float(response.max())
            quality=(1-other)*min(count,50)
            if other<.88 and (best is None or quality>best[0]):
                best=(quality,rect)
        if best is None:
            raise ValueError("repetitive printed regions; choose anchors manually")
        chosen.append(best[1])
    return tuple(chosen)
