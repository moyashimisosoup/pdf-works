from pathlib import Path
import sys
from types import SimpleNamespace
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from vertical_numeral_evidence import partitions,vertical_evidence,upright_tile

def reading(text,score=.99):return SimpleNamespace(text=text,score=score)

def glyphs():
    img=np.full((120,50),255,np.uint8)
    cv2.line(img,(7,15),(42,15),0,3)
    cv2.line(img,(7,28),(42,28),0,3)
    cv2.line(img,(7,80),(42,80),0,3)
    cv2.line(img,(25,65),(25,95),0,3)
    return img

def test_vertical_grouping_preserves_all_ink_and_upright():
    img=glyphs()
    opts=partitions(img)
    assert any(len(p)==2 for p in opts)
    for p in opts:
        assert sum(np.count_nonzero(x<128) for x in p)==np.count_nonzero(img<128)
    assert upright_tile(opts[0][0]).shape==(56,56)

def test_blank_and_symbol_hold():
    assert vertical_evidence(np.full((40,40),255,np.uint8),lambda im:reading("十"))["text"] is None
    assert vertical_evidence(glyphs(),lambda im:reading("+"))["text"] is None

def test_exact_line_and_glyph_corroboration():
    def rec(im):
        if im.shape[1]>56:return reading("二十")
        n=cv2.connectedComponents((im<128).astype(np.uint8))[0]-1
        return reading("二" if n==2 else "十" if n==1 and np.count_nonzero(im<128)>170 else "一")
    assert vertical_evidence(glyphs(),rec)["text"]=="二十"
    assert vertical_evidence(glyphs(),rec,lambda im:"9")["text"] is None
    assert vertical_evidence(glyphs(),lambda im:reading("二十" if im.shape[1]>56 else "二"))["text"] is None
