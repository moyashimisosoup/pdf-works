"""Always-on lightweight inference safeguards; no training dependencies."""
import numpy as np
from pdf_works.core.smart_align.sequence_runtime import ALPHABET,TOKENS,greedy,apply,merge_sequences

def test_ctc_preserves_symbols_and_repeats():
    ids=[TOKENS["二"],TOKENS["二"],0,TOKENS["二"],TOKENS["+"],0,TOKENS["十"]]
    p=np.eye(len(ALPHABET)+1)[ids]
    assert greedy(p)==("二二+十",1.)
    assert apply(("二二+十",1.,1.),["二十"],(4,.5,.5),{})["raw"] is None

def test_route_conflict():
    assert merge_sequences({"classwise":"十","raw":"十"},{"classwise":"10","raw":"10"})["sequence_mixed"] is None
    assert merge_sequences({"classwise":"十","raw":"十"},{"raw":"10"})["sequence_mixed_guarded"] is None
    assert merge_sequences({"classwise":"十","raw":"十"},{})["sequence_mixed"]=="十"

def test_local_sequence_review_reader_preserves_and_holds():
    from pdf_works.core.smart_align.sequence_runtime import propose_local_sequence
    im=np.full((40,40),255,np.uint8);im[10:13,5:35]=0;im[25:28,5:35]=0
    ref=np.full_like(im,255);before=im.copy()
    v=lambda x:{"classwise":"二","raw":"二"}
    h=lambda x:{}
    r=propose_local_sequence(im,ref,v,h)
    assert r.text=="二" and r.reason=="sequence_local_review_required"
    assert np.array_equal(im,before)
    assert propose_local_sequence(im,ref,v,lambda x:{"classwise":"2"}).text is None
    assert propose_local_sequence(im,ref,v,h,maximum=1).text is None
    assert propose_local_sequence(ref,ref,v,h).text is None

