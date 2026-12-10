import pytest

from ifeval import (
    MAX_LORA_RANK,
    N_PROMPTS,
    build_model_args,
    build_row,
    extract_metrics,
    parse_args,
    validate,
)


def sample(key=1000):
    """One element of results["samples"]["ifeval"], as returned by lm-eval 0.4.13."""
    return {
        "doc_id": 0,
        "doc": {
            "key": key,
            "prompt": "Write two paragraphs without commas.",
            "instruction_id_list": ["punctuation:no_comma", "x:paragraphs"],
            "kwargs": [{}, {"num_paragraphs": 2}],
        },
        "resps": [["One, two."]],
        "filtered_resps": ["One, two."],
        "prompt_level_strict_acc": False,
        "inst_level_strict_acc": [False, True],
        "prompt_level_loose_acc": False,
        "inst_level_loose_acc": [False, True],
    }


def test_build_row():
    assert build_row(sample(), "m") == {
        "key": 1000,
        "model": "m",
        "prompt": "Write two paragraphs without commas.",
        "response": "One, two.",
        "instruction_id_list": ["punctuation:no_comma", "x:paragraphs"],
        "prompt_level_strict_acc": False,
        "inst_level_strict_acc": [False, True],
        "prompt_level_loose_acc": False,
        "inst_level_loose_acc": [False, True],
    }


def test_extract_metrics_skips_missing_stderr():
    scores = {
        "alias": "ifeval",
        "prompt_level_strict_acc,none": 0.4,
        "prompt_level_strict_acc_stderr,none": 0.02,
        "inst_level_strict_acc,none": 0.5,
        "inst_level_strict_acc_stderr,none": "N/A",
        "prompt_level_loose_acc,none": 0.45,
        "prompt_level_loose_acc_stderr,none": 0.021,
        "inst_level_loose_acc,none": 0.55,
        "inst_level_loose_acc_stderr,none": "N/A",
    }
    assert extract_metrics({"results": {"ifeval": scores}}) == {
        "prompt_level_strict_acc": 0.4,
        "prompt_level_strict_acc_stderr": 0.02,
        "inst_level_strict_acc": 0.5,
        "prompt_level_loose_acc": 0.45,
        "prompt_level_loose_acc_stderr": 0.021,
        "inst_level_loose_acc": 0.55,
    }


def test_extract_metrics_missing_metric():
    with pytest.raises(KeyError):
        extract_metrics({"results": {"ifeval": {}}})


def test_validate_ok():
    assert validate([build_row(sample(i), "m") for i in range(N_PROMPTS)]) == []


def test_validate_missing_row():
    rows = [build_row(sample(i), "m") for i in range(N_PROMPTS - 1)]
    assert validate(rows) == ["rows: 540, expected 541"]


def test_validate_repeated_key():
    rows = [build_row(sample(i), "m") for i in range(N_PROMPTS - 1)]
    assert validate([*rows, rows[0]]) == ["0: repeated 2 times"]


def test_build_model_args_base():
    assert build_model_args("m", None) == {
        "pretrained": "m",
        "max_model_len": 4096,
        "seed": 42,
    }


def test_build_model_args_lora():
    args = build_model_args("m", "ckpt/a")
    assert args["lora_local_path"] == "ckpt/a"
    assert args["max_lora_rank"] == MAX_LORA_RANK


def test_parse_args():
    args = parse_args(["--model", "m", "--out", "o.jsonl"])
    assert (args.model, args.out, args.lora) == ("m", "o.jsonl", None)
    args = parse_args(["--model", "m", "--out", "o.jsonl", "--lora", "ckpt/a"])
    assert args.lora == "ckpt/a"


@pytest.mark.parametrize("argv", [["--out", "o.jsonl"], ["--model", "m"]])
def test_parse_args_required(argv):
    with pytest.raises(SystemExit):
        parse_args(argv)
