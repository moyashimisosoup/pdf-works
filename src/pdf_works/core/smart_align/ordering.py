"""Explicitly confirmed identifiers only; preserve every page/group."""
from dataclasses import dataclass


@dataclass(frozen=True)
class AnswerGroup:
    page_ids: tuple[str, ...]
    number: int | None
    confirmed: bool = False


def plan_order(groups, *, minimum=1, maximum=40):
    """Return (ordered page IDs or None, issue codes). Never fill missing IDs."""
    if minimum > maximum:
        raise ValueError("invalid number range")
    groups = tuple(groups)
    if not groups or any(not g.page_ids for g in groups):
        raise ValueError("empty group")
    ids = [p for g in groups for p in g.page_ids]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate page identity")
    seen, issues = set(), []
    for index,g in enumerate(groups):
        if not g.confirmed or type(g.number) is not int:
            issues.append((index,"unconfirmed"))
        elif not minimum <= g.number <= maximum:
            issues.append((index,"out_of_range"))
        elif g.number in seen:
            issues.append((index,"duplicate_number"))
        else:
            seen.add(g.number)
    if issues:
        return None, tuple(issues)
    return tuple(p for g in sorted(groups,key=lambda g:g.number) for p in g.page_ids), ()
