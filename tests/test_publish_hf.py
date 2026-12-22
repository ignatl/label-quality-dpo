import pytest
from huggingface_hub import ModelCard

import config
from publish_hf import (
    ADAPTERS,
    HS3_REVISION,
    SAMPLES,
    adapter_key,
    dataset_card_text,
    model_card,
    model_repo_name,
    parse_args,
    select_adapters,
)


def test_revision_matches_config():
    assert HS3_REVISION == config.HS3_REVISION


def test_adapters_unique_and_cover_samples():
    keys = [adapter_key(a) for a in ADAPTERS]
    assert len(keys) == len(set(keys)) == 9
    assert {a.sample for a in ADAPTERS} == set(SAMPLES)
    assert len({a.artifact for a in ADAPTERS}) == 9


def test_model_repo_name():
    a = select_adapters(["e-seed43"])[0]
    assert model_repo_name(a) == "label-quality-dpo-qwen2.5-1.5b-e-seed43"


def test_select_adapters_all():
    assert select_adapters(None) == ADAPTERS


def test_select_adapters_keeps_order():
    out = select_adapters(["d-seed43", "a-seed42"])
    assert [adapter_key(a) for a in out] == ["a-seed42", "d-seed43"]


def test_select_adapters_unknown():
    with pytest.raises(ValueError, match="b-seed43"):
        select_adapters(["a-seed42", "b-seed43"])


def test_model_card_metadata():
    card = model_card(ADAPTERS[0], "user")
    meta = ModelCard(card).data.to_dict()
    assert meta["base_model"] == "Qwen/Qwen2.5-1.5B-Instruct"
    assert meta["library_name"] == "peft"
    assert meta["datasets"] == ["nvidia/HelpSteer3", "user/label-quality-dpo-samples"]


@pytest.mark.parametrize("adapter", ADAPTERS, ids=adapter_key)
def test_model_card_content(adapter):
    card = model_card(adapter, "user")
    assert f"user/{model_repo_name(adapter)}" in card
    assert adapter.haiku in card
    assert f"seed {adapter.seed}" in card
    assert f"`{adapter.artifact}:v0`" in card
    assert "Safety was not evaluated" in card
    assert ("not run for this seed" in card) == (
        adapter.gpt is None or adapter.ifeval is None
    )


def test_model_card_notes():
    c = model_card(select_adapters(["c-seed42"])[0], "user")
    d = model_card(select_adapters(["d-seed42"])[0], "user")
    a = model_card(select_adapters(["a-seed42"])[0], "user")
    assert "flipped on purpose" in c
    assert "may be too high" in d
    assert "flipped on purpose" not in a and "may be too high" not in a


def test_dataset_card_text():
    text = dataset_card_text("user")
    for s in SAMPLES:
        assert f"| {s.upper()} |" in text
    for a in ADAPTERS:
        assert f"user/{model_repo_name(a)}" in text
    assert HS3_REVISION in text
    assert "CC-BY-4.0" in text


def test_parse_args():
    args = parse_args(["models", "dataset", "--only", "a-seed42", "--public"])
    assert args.what == ["models", "dataset"]
    assert args.only == ["a-seed42"]
    assert args.public


def test_parse_args_defaults():
    args = parse_args(["dataset"])
    assert args.only is None
    assert not args.public


def test_parse_args_bad_target():
    with pytest.raises(SystemExit):
        parse_args(["checkpoints"])
