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
