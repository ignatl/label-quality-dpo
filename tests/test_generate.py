import multiprocessing
import time

import pytest

import generate
from generate import (
    build_row,
    load_prompts,
    parse_args,
    summarize,
    truncated_ids,
    validate,
    write_jsonl,
)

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


@pytest.mark.parametrize(
    ("n_truncated", "expected"),
    [(4, []), (5, ["truncated: 5 of 200, max 2%"])],
)
def test_validate_truncated_share(n_truncated, expected):
    ids = [f"heldout_{i:03d}" for i in range(200)]
    r = rows(
        *((x, "a", "length" if i < n_truncated else "stop") for i, x in enumerate(ids))
    )
    assert validate(r, ids) == expected


@pytest.mark.parametrize("reason", ["abort", None])
def test_validate_unexpected_finish_reason(reason):
    assert validate(
        rows(("heldout_000", "a", reason), ("heldout_001", "b", "stop")), IDS
    ) == [f"heldout_000: finish_reason={reason}"]


def test_truncated_ids():
    r = rows(("a", "x", "stop"), ("b", "y", "length"), ("c", "z", "abort"))
    assert truncated_ids(r) == ["b"]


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
    assert args.prompts == "eval/prompts/heldout_prompts.jsonl"
    assert args.lora is None


def test_parse_args_lora():
    args = parse_args(["--model", "m", "--out", "o.jsonl", "--lora", "ckpt/a"])
    assert args.lora == "ckpt/a"


@pytest.mark.parametrize("argv", [["--out", "o.jsonl"], ["--model", "m"]])
def test_parse_args_required(argv):
    with pytest.raises(SystemExit):
        parse_args(argv)


@pytest.mark.parametrize("code", [0, 1])
def test_hard_exit_flushes_then_exits(monkeypatch, capsys, code):
    calls: list[int] = []
    monkeypatch.setattr(generate.os, "_exit", calls.append)
    print("last line", end="")
    generate.hard_exit(code)
    assert calls == [code]
    assert capsys.readouterr().out == "last line"


def test_hard_exit_kills_child_processes(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(generate.os, "_exit", calls.append)
    child = multiprocessing.get_context("spawn").Process(target=time.sleep, args=(60,))
    child.start()
    try:
        generate.hard_exit(0)
        assert not child.is_alive()
        assert calls == [0]
    finally:
        child.kill()


def test_write_jsonl_round_trip(tmp_path):
    path = str(tmp_path / "rows.jsonl")
    data = [{"id": "a", "text": "Привет\nмир"}, {"id": "b", "text": ""}]
    write_jsonl(path, data)
    assert load_prompts(path) == data
    assert "Привет" in (tmp_path / "rows.jsonl").read_text()
