import json

import check_duplicates
from check_duplicates import key

CTX = [{"role": "user", "content": "Привет"}]


def test_key_ignores_dict_key_order():
    a = [{"role": "user", "content": "hi"}]
    b = [{"content": "hi", "role": "user"}]
    assert key(a) == key(b)


def test_key_keeps_non_ascii():
    assert "Привет" in key(CTX)


def test_key_differs_for_different_contexts():
    assert key(CTX) != key([{"role": "user", "content": "other"}])


def test_row_key_depends_on_responses():
    r = {"context": CTX, "response1": "a", "response2": "b"}
    assert check_duplicates.row_key(r) != check_duplicates.row_key(
        {**r, "response2": "c"}
    )
    assert check_duplicates.row_key(r) != check_duplicates.row_key(
        {**r, "response1": "c"}
    )


def test_short_keeps_string_up_to_n():
    assert check_duplicates.short("x" * 5, n=5) == "xxxxx"


def test_short_truncates_above_n():
    assert check_duplicates.short("x" * 6, n=5) == "xxxxx..."


def test_short_json_encodes_non_strings():
    assert check_duplicates.short(CTX) == json.dumps(CTX, ensure_ascii=False)
