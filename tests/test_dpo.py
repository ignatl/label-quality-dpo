import pytest

from dpo import count_too_long, parse_args, run_tag, select_columns

ROW = {
    "id": "x",
    "prompt": [{"role": "user", "content": "q"}],
    "chosen": [{"role": "assistant", "content": "good"}],
    "rejected": [{"role": "assistant", "content": "bad"}],
    "domain": "general",
    "flipped": False,
}


def test_select_columns_keeps_dpo_fields():
    assert select_columns([ROW], None) == [
        {"prompt": ROW["prompt"], "chosen": ROW["chosen"], "rejected": ROW["rejected"]}
    ]


def test_select_columns_limit_takes_first_rows():
    rows = [{**ROW, "prompt": [{"role": "user", "content": str(i)}]} for i in range(5)]
    out = select_columns(rows, 2)
    assert [r["prompt"][0]["content"] for r in out] == ["0", "1"]


def test_select_columns_limit_above_size():
    assert len(select_columns([ROW, ROW], 10)) == 2


@pytest.mark.parametrize("limit", [0, -1])
def test_select_columns_bad_limit(limit):
    with pytest.raises(ValueError):
        select_columns([ROW], limit)


def test_select_columns_missing_field():
    with pytest.raises(KeyError):
        select_columns([{"prompt": [], "chosen": []}], None)


def test_count_too_long_uses_longer_response():
    rows = [
        {"prompt_ids": [0] * 5, "chosen_ids": [0] * 5, "rejected_ids": [0] * 1},
        {"prompt_ids": [0] * 5, "chosen_ids": [0] * 1, "rejected_ids": [0] * 6},
        {"prompt_ids": [0] * 2, "chosen_ids": [0] * 2, "rejected_ids": [0] * 2},
    ]
    assert count_too_long(rows, 10) == 1


@pytest.mark.parametrize(("limit", "tag"), [(None, "a"), (512, "a-smoke")])
def test_run_tag(limit, tag):
    assert run_tag("a", limit) == tag


def test_parse_args_defaults():
    args = parse_args(["--sample", "b"])
    assert (args.sample, args.data_dir, args.limit, args.seed) == (
        "b",
        "data/samples",
        None,
        42,
    )


def test_parse_args_rejects_unknown_sample():
    with pytest.raises(SystemExit):
        parse_args(["--sample", "e"])
