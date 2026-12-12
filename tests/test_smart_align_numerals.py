import cv2
import numpy as np
import pytest
from pdf_works.core.smart_align import numerals
from pdf_works.core.smart_align.digits import DigitSuggestion
from pdf_works.core.smart_align.numerals import LineReading, _propose_once as propose_numeral


def roi():
    a=np.full((80,140),255,np.uint8)
    cv2.line(a,(25,20),(100,20),0,3)
    cv2.line(a,(60,10),(60,60),0,3)
    return a,np.full_like(a,255)


def test_kanji_mode_ignores_mnist(monkeypatch):
    a,b=roi()
    def forbidden(*args,**kwargs):
        raise AssertionError("MNIST must not run in kanji mode")
    monkeypatch.setattr(numerals,"propose_with_reference",forbidden)
    s=propose_numeral(a,b,lambda _:LineReading("二十三",.95),object(),mode="kanji")
    assert s.text=="二十三" and "review_required" in s.reason


@pytest.mark.parametrize("text",["2+3","二十3","A3","", "四一"])
def test_mixed_ambiguous_held(text):
    a,b=roi()
    assert propose_numeral(a,b,lambda _:LineReading(text,.99),maximum=40).text is None


def test_mixed_agreement_and_conflict(monkeypatch):
    a,b=roi()
    monkeypatch.setattr(numerals,"propose_with_reference",lambda *a,**k:DigitSuggestion("23",(.99,.99),"review"))
    assert propose_numeral(a,b,lambda _:LineReading("23",.99),object()).text=="23"
    assert propose_numeral(a,b,lambda _:LineReading("二十三",.99),object()).text=="二十三"
    assert propose_numeral(a,b,lambda _:LineReading("二十四",.99),object()).text is None
    assert propose_numeral(a,b,lambda _:LineReading("23",.99)).text is None


def test_blank_and_reference_disagreement():
    a,b=roi()
    assert propose_numeral(b,b,lambda _:LineReading("十",.99),mode="kanji").text is None
    cv2.line(b,(5,5),(120,5),0,2)
    a=np.minimum(a,b)
    readings=iter([LineReading("十",.99),LineReading("七",.99)])
    assert propose_numeral(a,b,lambda _:next(readings),mode="kanji").reason=="reference_disagreement"


def _strong_mnist(monkeypatch, text="23"):
    monkeypatch.setattr(numerals, "propose_with_reference",
                        lambda *a,**k: DigitSuggestion(text,tuple(.99 for _ in text),"manual_review_required"))


def test_mixed_mnist_weak_arabic_agreement(monkeypatch):
    a,b=roi()
    _strong_mnist(monkeypatch)
    s=propose_numeral(a,b,lambda _:LineReading("２３",.65),object(),maximum=40)
    assert s.text=="23" and s.reason=="mixed_mnist_line_supported_review_required"


@pytest.mark.parametrize("text",["24","二十三","二十3","2+3","A3","99","0","四一"])
def test_weak_line_cannot_erase_conflicts(monkeypatch,text):
    a,b=roi()
    _strong_mnist(monkeypatch)
    assert propose_numeral(a,b,lambda _:LineReading(text,.65),object(),maximum=40).text is None


@pytest.mark.parametrize("score",[float("nan"),-0.1,1.1])
def test_invalid_score_no_rescue(monkeypatch,score):
    a,b=roi()
    _strong_mnist(monkeypatch)
    assert propose_numeral(a,b,lambda _:LineReading("23",score),object(),maximum=40).text is None


def test_blank_line_needs_glyph_support(monkeypatch):
    a=np.full((80,140),255,np.uint8)
    cv2.rectangle(a,(15,15),(32,55),0,3)
    cv2.rectangle(a,(75,15),(92,55),0,3)
    b=np.full_like(a,255)
    _strong_mnist(monkeypatch)
    readings=iter([LineReading("",0),LineReading("2",.95),LineReading("3",.95)])
    s=propose_numeral(a,b,lambda _:next(readings),object(),maximum=40)
    assert s.text=="23" and s.reason=="mixed_mnist_glyph_supported_review_required"
    readings=iter([LineReading("",0),LineReading("二",.99)])
    assert propose_numeral(a,b,lambda _:next(readings),object(),maximum=40).text is None


def test_weak_raw_reference_disagreement_blocks_rescue(monkeypatch):
    a,b=roi()
    _strong_mnist(monkeypatch)
    cv2.line(b,(5,5),(120,5),0,2)
    a=np.minimum(a,b)
    readings=iter([LineReading("23",.65),LineReading("24",.65)])
    assert propose_numeral(a,b,lambda _:next(readings),object(),maximum=40).reason=="reference_disagreement"


def test_mnist_low_score_does_not_rescue(monkeypatch):
    a,b=roi()
    monkeypatch.setattr(numerals,"propose_with_reference",
                        lambda *a,**k:DigitSuggestion("23",(.99,.70),"review"))
    assert propose_numeral(a,b,lambda _:LineReading("23",.65),object(),maximum=40).text is None


def test_multiview_agreement_and_no_override(monkeypatch):
    a,b=roi()
    def run(values):
        readings=iter(values)
        monkeypatch.setattr(numerals,"_propose_once",lambda *a,**k:next(readings))
        return numerals.propose_numeral(a,b,object(),object(),maximum=40)
    hold=DigitSuggestion(None,(),"arabic_unconfirmed_by_digit_model")
    two=DigitSuggestion("23",(.96,),"mixed_line_provisional")
    three=DigitSuggestion("24",(.96,),"mixed_line_provisional")
    conflict=DigitSuggestion(None,(),"reference_disagreement")
    assert run([hold,two,two,hold]).text=="23"
    assert run([hold,two,three,hold]).text is None
    assert run([hold,two,conflict]).text is None
    assert run([conflict]).text is None
    assert run([hold,two,hold,hold]).text is None
    kanji=DigitSuggestion("二十三",(.95,),"mixed_page_manual_review_required")
    assert run([kanji,kanji,hold,hold]).text=="二十三"
    assert run([kanji,two,hold,hold]).text is None


def test_multiview_does_not_change_kanji_only(monkeypatch):
    a,b=roi()
    readings=iter([DigitSuggestion("十",(.95,),"kanji_manual_review_required")])
    monkeypatch.setattr(numerals,"_propose_once",lambda *a,**k:next(readings))
    assert numerals.propose_numeral(a,b,object(),mode="kanji").text=="十"
