import pytest
from pdf_works.core.smart_align.number_text import parse_answer_number
from pdf_works.core.smart_align.ordering import AnswerGroup, plan_order


@pytest.mark.parametrize("text, expected", [
    ("3",3),("３",3),("三",3),("十二",12),("一二",12),
    ("二十3",23),("2十三",23),("二〇",20),("一百二十三",123),
    ("千二百三十四",1234),(" ０３ ",3)
])
def test_parse(text, expected):
    assert parse_answer_number(text) == expected


@pytest.mark.parametrize("text", ["", "0", "零", "一二十", "十十", "零十",
    "十零", "第3番", "1 2", "-3", "①", "万", "12345", "三百二千"])
def test_reject(text):
    with pytest.raises(ValueError):
        parse_answer_number(text)


def test_mixed_sort_and_duplicate():
    groups = tuple(AnswerGroup((str(i),),parse_answer_number(v,maximum=40),True)
                   for i,v in enumerate(("十二","3","二十","４")))
    assert plan_order(groups) == (("1","3","0","2"),())
    same = groups + (AnswerGroup(("duplicate",),parse_answer_number("三"),True),)
    assert plan_order(same)[0] is None
    with pytest.raises(ValueError):
        parse_answer_number("四十一",maximum=40)
