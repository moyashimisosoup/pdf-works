import cv2
import numpy as np
import pytest
from pdf_works.core.smart_align import numerals
from pdf_works.core.smart_align.digits import DigitSuggestion
from pdf_works.core.smart_align.numerals import LineReading, propose_numeral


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
