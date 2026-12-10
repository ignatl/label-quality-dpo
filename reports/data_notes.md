# HelpSteer3 data notes

Source: `nvidia/HelpSteer3` (preference), pinned to revision
`f6d145777bcbde96137596340fab89793acd1031` (`HS3_REVISION` in `data/config.py`).
Numbers below are from `data/check_duplicates.py` and `data/make_heldout.py` run on that revision.
All checks are exact string matches: a prompt is `context` serialized with sorted keys;
a row key is prompt + `response1` + `response2`.

## Validation vs train
- validation: 2017 rows.
- 1253 rows have a prompt that also occurs in train.
- 1201 rows (prompt + both responses) occur verbatim in train; all 1201 have the same
  `overall_preference` as their train copies (0 differ).

## Duplicates inside train
- train: 38459 rows.
- 13585 repeats by row key; 13570 of them are exact copies across all fields.
- The remaining 15 are rows with the same prompt and responses but different other fields:
  14 row keys, 13 with 2 variants and 1 with 3 variants (15 variants beyond the first).
  - All 14 differ in `individual_preference` (annotator scores/reasoning/feedback).
  - 8 of 14 also differ in `overall_preference`: −2/−1, 2/1, 2/3, −3/−3/2, 1/2, −2/−1, 3/2, −1/−2.
    In one key ("please change the code below, from line chart to ohlc chart")
    the preferred response flips (−3 vs 2).
  - 6 of 14 differ only in `individual_preference`; `overall_preference` is the same.
  - Train indices per variant are printed by `data/check_duplicates.py`.

## Heldout selection (`eval/heldout_prompts.jsonl`)
Validation prompts, filtered in this order: `dup` (repeat within validation),
`train_overlap` (prompt occurs in train), `not_user` (last turn is not from the user),
`too_long` (> 3000 tokens with the Qwen/Qwen2.5-1.5B-Instruct chat template).
Then shuffled with seed 42 and the first 200 taken.

- dropped: train_overlap 1253, dup 22, too_long 17, not_user 0.
- pool: 725.
- domains in the 200-prompt sample: general 102, code 41, multilingual 29, stem 28.
- The file is reproducible: rebuilding with the pinned revision gives the same sha256
  (`ad214a21ae73babcf093cce12346c9fbc379cb5c80ec4c349795255ff92cec20`).

## Decision
Before building samples A–D and computing annotator agreement:
- remove exact duplicates (all fields equal);
- drop entirely every row whose prompt and responses match another row but other fields differ
  (all rows of the 14 row keys above).

## Annotator agreement
From `data/agreement.py`, on train after the cleaning above: 24860 rows.
Scores per row: 3 in 24072 rows, 2 in 472, 1 in 316. The 316 rows with one score
have no agreement to measure and are excluded below.

| domain | rows | spread 0 | spread 1 | spread 2 | opposite signs | kappa |
|---|---|---|---|---|---|---|
| all | 24544 | 43.6% | 39.4% | 17.1% | 5.7% | 0.916 |
| code | 5406 | 49.8% | 39.9% | 10.3% | 1.4% | 0.935 |
| general | 11302 | 44.7% | 41.5% | 13.8% | 1.9% | 0.931 |
| multilingual | 4857 | 33.7% | 32.9% | 33.5% | 21.9% | 0.829 |
| stem | 2979 | 44.0% | 41.1% | 14.9% | 1.9% | 0.930 |

- Spread: highest minus lowest score in a row.
- Opposite signs: annotators disagree on which response is better. There are 1406 such rows,
  and they are exactly the rows with `overall_preference` = 0. Once ties are removed,
  annotators of a row differ only in preference strength, never in direction.
- Kappa: quadratic-weighted, over all pairs of scores within a row, each pair in both orders.
- The [paper](https://arxiv.org/abs/2505.11475) (Table 2) reports lower kappa for all domains
  except multilingual: all 0.890, code 0.897, general 0.896, stem 0.894, multilingual 0.857.
  No annotator score is 0, so a kappa that uses category positions instead of score values
  treats −1 and 1 as neighbours. A one-off run with positions gave all 0.885, code 0.896,
  general 0.895, stem 0.894, multilingual 0.825. This probably explains the difference for
  code, general and stem; the multilingual difference is unexplained.

## Limitations
- The dataset contains only the three closest scores out of 3–5 collected, and rows where these
  three differ by more than 2 were removed by the authors. The agreement above is therefore
  higher than in the original annotation.
- Only exact matches were checked; paraphrased or near-duplicate prompts are not detected.
- The heldout set is not a random part of validation: it contains only prompts with no
  match in train. Absolute scores on it must not be reported as quality on HelpSteer3
  overall; use them only to compare models with each other.
