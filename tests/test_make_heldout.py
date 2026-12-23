import pytest

from check_duplicates import key
from generate import load_prompts
from make_heldout import N, split_pool


def make_pool(size):
    return [
        {
            "domain": "general",
            "language": "english",
            "context": [{"role": "user", "content": str(i)}],
        }
        for i in range(size)
    ]


def keys(rows):
    return {key(r["context"]) for r in rows}


def test_split_pool_sizes_and_ids():
    heldout, dev = split_pool(make_pool(2 * N + 5))
    assert [r["id"] for r in heldout] == [f"heldout_{i:03d}" for i in range(N)]
    assert [r["id"] for r in dev] == [f"dev_{i:03d}" for i in range(N)]


def test_split_pool_parts_do_not_overlap():
    heldout, dev = split_pool(make_pool(2 * N))
    assert len(keys(heldout) | keys(dev)) == 2 * N


def test_split_pool_is_reproducible_and_keeps_input():
    pool = make_pool(2 * N)
    assert split_pool(pool) == split_pool(pool)
    assert pool == make_pool(2 * N)


def test_split_pool_too_small():
    with pytest.raises(ValueError, match="need 400"):
        split_pool(make_pool(2 * N - 1))


def test_committed_dev_prompts_do_not_overlap_heldout():
    dev = load_prompts("eval/prompts/dev_prompts.jsonl")
    heldout = load_prompts("eval/prompts/heldout_prompts.jsonl")
    assert len({r["id"] for r in dev}) == len(keys(dev)) == len(dev) == N
    assert not keys(dev) & keys(heldout)
