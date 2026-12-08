import pytest
from pdf_works.core.smart_align.ordering import AnswerGroup, plan_order


def test_confirmed_groups_keep_internal_order():
    groups = [AnswerGroup(("a","b"),12,True), AnswerGroup(("c","d"),2,True)]
    assert plan_order(groups) == (("c","d","a","b"),())


@pytest.mark.parametrize("groups", [
    [AnswerGroup(("a",),2,False)],
    [AnswerGroup(("a",),41,True)],
    [AnswerGroup(("a",),2,True),AnswerGroup(("b",),2,True)],
])
def test_refuses_unresolved(groups):
    order, issues = plan_order(groups)
    assert order is None and issues


def test_refuses_page_loss_or_duplication():
    with pytest.raises(ValueError):
        plan_order([AnswerGroup(("a","a"),2,True)])
