"""Reviewed fallback for unresolved registrations, using display point coordinates."""
import math


def centered_matrix(source_size, reference_size, rotation_cw, percent, x_mm, y_mm):
    sw,sh=map(float,source_size)
    rw,rh=map(float,reference_size)
    if not all(math.isfinite(v) for v in (sw,sh,rw,rh,rotation_cw,percent,x_mm,y_mm)):
        raise ValueError("nonfinite adjustment")
    if min(sw,sh,rw,rh)<=0 or not -360<=rotation_cw<=360 or not 25<=percent<=400:
        raise ValueError("invalid manual adjustment")
    if max(abs(x_mm),abs(y_mm))>100:
        raise ValueError("manual offset outside bounds")
    angle=math.radians(rotation_cw)
    scale=percent/100
    a,b=scale*math.cos(angle),-scale*math.sin(angle)
    c,d=-b,a
    tx=rw/2-a*sw/2-b*sh/2+x_mm*72/25.4
    ty=rh/2-c*sw/2-d*sh/2+y_mm*72/25.4
    return [[a,b,tx],[c,d,ty]]


def parameters(matrix,source_size,reference_size):
    a,b,tx=matrix[0]
    c,d,ty=matrix[1]
    sw,sh=source_size
    rw,rh=reference_size
    return (math.degrees(math.atan2(c,a)),100*math.hypot(a,c),
            (a*sw/2+b*sh/2+tx-rw/2)*25.4/72,
            (c*sw/2+d*sh/2+ty-rh/2)*25.4/72)


CORRECTIONS=("both","position","size")


def corrected_matrix(matrix,correction,source_size,reference_size,focus):
    """Apply only the requested part of a position, tilt and size match.

    position: tilt and place, but keep the printed size exactly. The focus (a
              point on the reference, the middle of the anchors) stays matched,
              so the remaining size difference spreads evenly around it.
    size:     match the size around the middle of the paper. The paper is only
              turned upright; its tilt and offset stay as scanned.
    """
    if correction not in CORRECTIONS:
        raise ValueError("unknown correction")
    (a,b,tx),(c,d,ty)=matrix
    if correction=="both":
        return [[a,b,tx],[c,d,ty]]
    scale=math.hypot(a,c)
    if correction=="size":
        turn=round(math.degrees(math.atan2(c,a))/90)*90
        return centered_matrix(source_size,reference_size,turn,scale*100,0,0)
    fx,fy=focus
    # Source point shown at the focus: inverse of a uniform similarity.
    sx=(a*(fx-tx)+c*(fy-ty))/scale**2
    sy=(b*(fx-tx)+d*(fy-ty))/scale**2
    a,b,c,d=(v/scale for v in (a,b,c,d))
    return [[a,b,fx-a*sx-b*sy],[c,d,fy-c*sx-d*sy]]


def correct_page(report,page,correction):
    """Derive the placement from the full match; no new analysis is needed."""
    h,w=report["reference_shape"]
    size=report["reference_size_points"]
    boxes=report["anchors_pixels"]
    focus=(sum(b[0]+b[2] for b in boxes)/len(boxes)/2/w*size[0],
           sum(b[1]+b[3] for b in boxes)/len(boxes)/2/h*size[1])
    page["display_points_matrix"]=corrected_matrix(
        page["matched_matrix"],correction,page["source_size_points"],size,focus)


def place(report,page,correction):
    """Placement for the chosen correction; an unmatched page stays as it is."""
    if page["matched_matrix"] is None:
        page["display_points_matrix"]=centered_matrix(
            page["source_size_points"],report["reference_size_points"],0,100,0,0)
    else:
        correct_page(report,page,correction)


def moved_box(box,matched,applied,reference_size):
    """Where a box on the reference (fractions of it) lies after `applied`."""
    w,h=reference_size
    (a,b,tx),(c,d,ty)=matched
    (e,f,ux),(g,i,uy)=applied
    k=a*a+c*c
    points=[]
    for x,y in ((box[0],box[1]),(box[2],box[1]),(box[0],box[3]),(box[2],box[3])):
        x,y=x*w-tx,y*h-ty
        sx,sy=(a*x+c*y)/k,(b*x+d*y)/k
        points.append(((e*sx+f*sy+ux)/w,(g*sx+i*sy+uy)/h))
    xs,ys=zip(*points)
    return tuple(min(1.,max(0.,v)) for v in (min(xs),min(ys),max(xs),max(ys)))
