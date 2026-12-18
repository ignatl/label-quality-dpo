import random
import re

import pytest

import blind_check
from blind_check import (
    AGREED,
    ONE_TIE,
    OPPOSED,
    agreement,
    fenced,
    find_pool,
    judge_group,
    parse_sheet,
    render_sheet,
    sample_key,
    weighted_ci,
    weighted_mean,
)


def prompt(i, domain="general", language="english"):
    context = [{"role": "user", "content": f"question {i}"}]
    return {"id": i, "domain": domain, "language": language, "context": context}


@pytest.mark.parametrize(
    ("first", "second", "group"),
    [
        (1, 0.25, OPPOSED),
        (0.5, 0, ONE_TIE),
        (0.75, 0.5, ONE_TIE),
        (1, 0.75, AGREED),
        (0, 0.25, AGREED),
        (0.5, 0.5, None),
    ],
)
def test_judge_group(first, second, group):
    assert judge_group(first, second) == group


def test_find_pool_leaves_out_unusable_pairs():
    prompts = [
        prompt("kept"),
        prompt("russian", "multilingual", "russian"),
        prompt("code", "code", "python"),
        prompt("chinese", "multilingual", "chinese"),
        prompt("example"),
        prompt("same"),
        prompt("failed"),
        prompt("long"),
        prompt("no preference"),
    ]
    ids = [p["id"] for p in prompts]
    candidate = {i: "one" for i in ids} | {"long": "x" * blind_check.MAX_CHARS}
    baseline = {i: "two" for i in ids} | {"same": "one\n"}
    first = {i: 1.0 for i in ids if i != "failed"} | {"no preference": 0.5}
    second = {i: 0.0 for i in ids} | {"no preference": 0.5}
    pool = find_pool(prompts, candidate, baseline, [first, second], {"example"})
    assert pool == {OPPOSED: ["kept", "russian", "code"]}


def test_sample_key_takes_groups_and_balances_order():
    pool = {OPPOSED: ["a", "b"], AGREED: [f"c{n}" for n in range(40)]}
    rows = sample_key(pool, random.Random(1))
    assert [r["number"] for r in rows] == list(range(1, 13))
    assert len({r["id"] for r in rows}) == 12
    assert {r["group"]: r["pool"] for r in rows} == {OPPOSED: 2, AGREED: 40}
    assert sum(r["order"] == "candidate_first" for r in rows) == 6


def test_fenced_is_longer_than_the_backticks_inside():
    assert fenced("a ````` b").startswith("``````text\n")
    assert fenced("plain").startswith("````text\n")


def sheet(order):
    rows = [{"number": 1, "id": "secret_id", "group": OPPOSED, "order": order}]
    contexts = {"secret_id": prompt("x")["context"]}
    return render_sheet(rows, contexts, {"secret_id": "ours"}, {"secret_id": "theirs"})


def test_render_sheet_follows_the_order_and_hides_the_key():
    first, second = sheet("candidate_first"), sheet("baseline_first")
    assert first.index("ours") < first.index("theirs")
    assert second.index("theirs") < second.index("ours")
    for text in (first, second):
        assert not re.search("secret_id|candidate|baseline|judges prefer", text)


def block(n, ticked, blank="\n"):
    boxes = "\n".join(f"- [{ticked.get(o, ' ')}] {o}" for o in ("1", "2", "tie"))
    return f"Verdict {n}:\n{blank}{boxes}\n"


def test_render_sheet_adds_empty_boxes():
    assert block(1, {}) in sheet("candidate_first")


def test_parse_sheet_reads_ticked_boxes():
    text = block(1, {"2": "x"}) + "\n" + block(2, {"tie": "X"}, blank="") + block(3, {})
    assert parse_sheet(text, [1, 2, 3]) == {1: "2", 2: "tie"}


@pytest.mark.parametrize(
    "text",
    [
        block(1, {"1": "x", "2": "x"}),
        block(1, {"1": "x"}) + block(1, {"2": "x"}),
        "Verdict 1:\n- [x] 1\n- [ ] tie\n",
        "",
    ],
)
def test_parse_sheet_rejects_missing_or_unclear_blocks(text):
    with pytest.raises(ValueError, match=r"\[1\]"):
        parse_sheet(text + "\nnext", [1])


def test_agreement():
    assert agreement(0.75, "candidate") == 0.75
    assert agreement(0.75, "baseline") == 0.25


def test_weighted_mean_and_interval():
    groups = {OPPOSED: [1.0, 1.0], AGREED: [0.0]}
    pool = {OPPOSED: 1, AGREED: 3, ONE_TIE: 9}
    assert weighted_mean(groups, pool) == 0.25
    assert weighted_ci(groups, pool) == (0.25, 0.25)
