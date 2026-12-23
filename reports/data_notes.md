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

## Heldout selection (`eval/prompts/heldout_prompts.jsonl`)
Validation prompts, filtered in this order: `dup` (repeat within validation),
`train_overlap` (prompt occurs in train), `not_user` (last turn is not from the user),
`too_long` (> 3000 tokens with the Qwen/Qwen2.5-1.5B-Instruct chat template).
Then shuffled with seed 42 and the first 200 taken.

- dropped: train_overlap 1253, dup 22, too_long 17, not_user 0.
- pool: 725.
- domains in the 200-prompt sample: general 102, code 41, multilingual 29, stem 28.
- The file is reproducible: rebuilding with the pinned revision gives the same sha256
  (`ad214a21ae73babcf093cce12346c9fbc379cb5c80ec4c349795255ff92cec20`).

## Dev selection (`eval/prompts/dev_prompts.jsonl`)
Prompts 201–400 of the same shuffled pool, so the filters are the same and no prompt occurs in train
or in the heldout set. The file is used only to choose the learning rate; the models are compared on
the heldout prompts.

- domains: general 109, code 39, multilingual 30, stem 22.
- sha256 `741fc04ab2641f01b795251debf194914f706d6dd74fa23fb63d0680f4b4475b`, the same when rebuilt.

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

## Training samples
From `data/build_samples.py`. The pool is train after the cleaning above, minus rows that cannot
be used, shuffled with seed 42, one pair per prompt: 18631 pairs.

- dropped: more than 2048 tokens (prompt + response with the Qwen2.5-1.5B-Instruct chat template)
  3837, ties (`overall_preference` = 0) 1406, repeated prompt 645, one annotator score 316,
  empty response 24, identical responses 1.
- `max_length` in DPO must be at least 2048, so that no pair is cut or dropped.

Every sample has 8000 pairs with the domain shares of the pool: general 4022, code 1646,
multilingual 1261, stem 1071. Within a domain, the first suitable pairs in shuffled order are taken.

- A: any pairs.
- B: spread 0, i.e. all annotators gave the same score.
- C: the pairs of A; in 2400 random ones (30%) chosen and rejected are swapped.
- D: pairs where the LLM judge picked the same response as the annotators in both orders
  (see "Judge verdicts for D").
- E: pairs that at most one of three reward models votes against (see "Reward model votes for E").

| sample | strength 1 / 2 / 3 | spread 0 / 1 / 2 | chosen longer | also in A |
|---|---|---|---|---|
| A | 32.4% / 45.7% / 21.9% | 47.0% / 41.7% / 11.3% | 58.3% | 100% |
| B | 37.8% / 30.3% / 31.8% | 100% / 0 / 0 | 60.2% | 47.0% |
| C | 32.4% / 45.7% / 21.9% | 47.0% / 41.7% / 11.3% | 53.2% | 100% |
| D | 25.7% / 46.2% / 28.1% | 49.3% / 38.8% / 11.9% | 63.0% | 62.9% |
| E | 29.4% / 45.5% / 25.2% | 48.5% / 40.2% / 11.3% | 62.6% | 75.7% |

- Strength: absolute value of `overall_preference`. Chosen longer: share of pairs where the chosen
  response has more characters than the rejected one.
- The files are not in git (W&B artifact `dpo-samples`). Rebuilding gives the same sha256:
  - A `c647480e2965dd6a2b87095d657487e6089e1b0f7d98618bc821209b5503ced5`
  - B `39668048791f980e38c299d9e61b913f2abe27f8e3378b38a9b2c61dae07c03d`
  - C `16aaa49a169a70a9497519bdc49ba85eb6331ec1a1544794bac9f0a753d6aecc`
  - D `95f83a398590b48f4ae8c0d20f7500d583d8664f3f8e7a0730f9a9fd03a2a330` (from the saved verdicts;
    judging again can give other verdicts)
  - E `6b8fad55b09d5338f050359b460f8acbe5d36c0a9284df1d54b80529eea578e5` (from the saved scores; the
    same on the pod and on the laptop)

## Judge verdicts for D
From `data/judge_pairs.py`: `claude-haiku-5-5`, effort low, with the prompt of `eval/judge.py`.
All 18631 pairs of the pool were judged in both orders (W&B artifact `pair_verdicts`), for $6.72.
The trained models are compared by another judge, gpt-5.4-mini, so that D does not get an
advantage from learning the preferences of its own examiner. Since 2026-12-15 Haiku is also the main
judge of the models, see [eval_notes.md](eval_notes.md).

- The judge agrees with the annotators in both orders: 11642 pairs (62.5%). D is taken from these.
- It picks the other response in both orders: 2291 pairs (12.3%).
- No verdict in at least one order: 84 pairs (0.5%). Of 85 failed requests, 82 reached the
  token limit and 3 were refused.
- All other pairs have a tie or a different winner in the two orders.
- Position: the annotators' choice wins 79.4% when shown first and 72.6% when shown second
  (a tie counts as half a win).

| group | pairs | agrees in both orders |
|---|---|---|
| code | 3834 | 69.7% |
| general | 9366 | 56.6% |
| multilingual | 2936 | 74.1% |
| stem | 2495 | 59.6% |
| spread 0 | 8627 | 65.8% |
| spread 1 | 7749 | 58.7% |
| spread 2 | 2255 | 62.8% |
| strength 1 | 6081 | 49.9% |
| strength 2 | 8434 | 63.6% |
| strength 3 | 4116 | 78.8% |

A one-off check on C: the judge agrees in both orders with 11.3% of the swapped labels and with
62.7% of the others. The filter would remove most of the swapped labels, but also over a third
of the original ones.

## Reward model votes for E
From `data/reward_votes.py`, run on 2026-12-21. Three open reward models scored both responses of all
18631 pairs of the pool. A model votes against a pair if the response rejected by the annotators gets
the higher score. The choice of the models and the vote are fixed in [eval_notes.md](eval_notes.md),
"Sample E: rules set before the runs".

| | GRM | Tulu 3 | Skywork |
|---|---|---|---|
| model | `Ray2333/GRM-Llama3.2-3B-rewardmodel-ft` | `allenai/Llama-3.1-Tulu-3-8B-RM` | `Skywork/Skywork-Reward-Llama-3.1-8B-v0.2` |
| revision | `a41cd276` | `84e607ac` | `d4117fbf` |
| W&B run | `wjzp18fe` | `iejd2ygy` | `x1zfofcy` |
| votes against | 5106 (27.4%) | 4596 (24.7%) | 4574 (24.6%) |
| equal scores | 42 | 249 | 25 |
| agreement with the annotators | 0.725 (0.718–0.731) | 0.747 (0.740–0.753) | 0.754 (0.748–0.760) |
| chosen longer (11030) | 0.760 | 0.831 | 0.794 |
| chosen not longer (7601) | 0.674 | 0.625 | 0.696 |
| difference | 0.086 (0.073 to 0.099) | 0.206 (0.193 to 0.219) | 0.098 (0.085 to 0.111) |
| code | 0.751 | 0.799 | 0.786 |
| general | 0.702 | 0.720 | 0.731 |
| multilingual | 0.793 | 0.793 | 0.823 |
| stem | 0.689 | 0.710 | 0.707 |

- No pair is without a score.
- Votes against per pair: none 11264 (60.5%), one 2858 (15.3%), two 2109 (11.3%), three 2400 (12.9%).
  14122 pairs (75.8%) have at most one, and E is taken from these.
- The Haiku filter of D is stricter: it keeps 62.5% of the pool. The vote keeps 88.6% of the pairs that
  Haiku confirms and 54.5% of the others.
- 5875 pairs of E (73.4%) are also in D, 6057 (75.7%) in A.

Share of pairs that pass, per group:

| group | pairs | vote (E) | Haiku (D) |
|---|---|---|---|
| code | 3834 | 79.6% | 69.7% |
| general | 9366 | 73.3% | 56.6% |
| multilingual | 2936 | 82.5% | 74.1% |
| stem | 2495 | 71.5% | 59.6% |
| strength 1 | 6081 | 69.2% | 49.9% |
| strength 2 | 8434 | 76.3% | 63.6% |
| strength 3 | 4116 | 84.6% | 78.8% |
| chosen longer | 11030 | 80.7% | 66.2% |
| chosen not longer | 7601 | 68.6% | 57.0% |

Two one-off checks, not part of the rules:

- C: the vote passes 24.5% of the swapped labels (589 of 2400) and 75.7% of the others (4239 of 5600).
  For the Haiku filter these shares are 11.3% and 62.7%. The vote removes fewer of the swapped labels
  and also fewer of the original ones.
- Pairs of models vote the same way on 79.5% (GRM and Tulu 3), 82.3% (Tulu 3 and Skywork) and 84.9% (GRM
  and Skywork) of the pairs, Cohen's kappa 0.468, 0.524 and 0.607. GRM and Skywork, which share training
  data, agree the most.

## Limitations
- A and B may give similar models. Without ties, annotators of a pair never disagree on which
  response is better, only on how much, and 47% of the pairs in A also have spread 0.
- B also differs from A in preference strength: it has more pairs with strength 3 and with strength 1.
- D differs from A not only in label quality. It has more strong preferences, and chosen is longer
  more often (63.0% vs 58.3%): in A the judge confirms 66.8% of the pairs where chosen is longer and
  57.5% of the rest. If model D wins, check whether its responses are just longer.
- The D judge and the judge of the trained models are different models but use the same prompt,
  so some advantage for D is still possible.
- E also has more strong preferences than A, and chosen is longer more often (62.6% vs 58.3%). All three
  reward models agree with the annotators more often where chosen is longer, Tulu 3 the most.
- The three votes for E are not independent: GRM was finetuned on the training data of Skywork.
- The dataset contains only the three closest scores out of 3–5 collected, and rows where these
  three differ by more than 2 were removed by the authors. The agreement above is therefore
  higher than in the original annotation.
- Only exact matches were checked; paraphrased or near-duplicate prompts are not detected.
- The heldout set is not a random part of validation: it contains only prompts with no
  match in train. Absolute scores on it must not be reported as quality on HelpSteer3
  overall; use them only to compare models with each other.
