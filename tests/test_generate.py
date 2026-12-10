import pytest

from generate import build_row, parse_args, summarize, validate

IDS = ["heldout_000", "heldout_001"]


def rows(*specs):
    return [build_row(i, "m", text, reason, 1) for i, text, reason in specs]


def test_validate_ok():
    assert (
        validate(rows(("heldout_000", "a", "stop"), ("heldout_001", "b", "stop")), IDS)
        == []
    )


def test_validate_empty_response():
    assert validate(
        rows(("heldout_000", " \n", "stop"), ("heldout_001", "b", "stop")), IDS
    ) == ["heldout_000: empty response"]


def test_validate_truncated():
    assert validate(
        rows(("heldout_000", "a", "length"), ("heldout_001", "b", "stop")), IDS
    ) == ["heldout_000: finish_reason=length"]


def test_validate_missing_id():
    assert validate(rows(("heldout_000", "a", "stop")), IDS) == ["heldout_001: missing"]


def test_validate_extra_id():
    r = rows(
        ("heldout_000", "a", "stop"), ("heldout_001", "b", "stop"), ("x", "c", "stop")
    )
    assert validate(r, IDS) == ["x: not in prompts"]


def test_validate_repeated_id():
    r = rows(
        ("heldout_000", "a", "stop"),
        ("heldout_000", "a", "stop"),
        ("heldout_001", "b", "stop"),
    )
    assert validate(r, IDS) == ["heldout_000: repeated 2 times"]


def test_summarize():
    r = [
        build_row("a", "m", "x", "stop", 10),
        build_row("b", "m", "y", "stop", 20),
        build_row("c", "m", "z", "length", 30),
    ]
    assert summarize(r) == {
        "rows": 3,
        "n_tokens_mean": 20,
        "n_tokens_max": 30,
        "finish_reason": {"stop": 2, "length": 1},
    }


def test_parse_args_defaults():
    args = parse_args(["--model", "m", "--out", "o.jsonl"])
    assert args.model == "m"
    assert args.out == "o.jsonl"
    assert args.prompts == "eval/heldout_prompts.jsonl"
    assert args.lora is None


def test_parse_args_lora():
    args = parse_args(["--model", "m", "--out", "o.jsonl", "--lora", "ckpt/a"])
    assert args.lora == "ckpt/a"


@pytest.mark.parametrize("argv", [["--out", "o.jsonl"], ["--model", "m"]])
def test_parse_args_required(argv):
    with pytest.raises(SystemExit):
        parse_args(argv)
