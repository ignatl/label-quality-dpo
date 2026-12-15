# Evaluation notes: DPO models A–D

## Rules set before the evaluation
Written on 2026-12-15, before any judge or IFEval run on models A–D.

- Main metric: win rate against the base model from `eval/judge.py` on the 200 heldout prompts.
  The models with the highest and the lowest win rate are trained again with a second seed.
- Secondary metric: IFEval `prompt_level_strict_acc`, as the difference from the base model
  (`eval/ifeval_base.jsonl`, 0.407). It does not change which models get the second seed.
  If it contradicts the judge, this is reported here.
- A difference counts as real only if its 95% interval excludes 0.5 for the win rate, or 0 for the
  IFEval difference. In the two earlier judge runs the interval was about ±5 points, so smaller
  differences in win rate cannot be detected with 200 prompts.

## Judge: A–D against the base model
From `eval/judge.py`, run on 2026-12-15 with gpt-5.4-mini-2026-03-17. Every pair is judged in both
orders. The verdicts are in `eval/judge_<x>_vs_base.jsonl`.

| model | W&B run | win rate | 95% interval | wins / ties / losses | identical | position gap | order agreement |
|---|---|---|---|---|---|---|---|
| A | `xzoocgvk` | 0.506 | 0.449–0.564 | 72 / 59 / 69 | 6 | 0.018 | 0.722 |
| B | `poywfguh` | 0.515 | 0.459–0.573 | 71 / 64 / 65 | 5 | 0.000 | 0.708 |
| C | `ltoxqvg7` | 0.468 | 0.412–0.521 | 57 / 70 / 73 | 19 | 0.015 | 0.696 |
| D | `5l9231oy` | 0.443 | 0.385–0.502 | 65 / 47 / 88 | 4 | 0.035 | 0.770 |

- No request failed in any run.
- All four intervals include 0.5, so no model is shown to be better or worse than the base model.
  D is the closest to a real difference, and it is below the base model.
- By the rule above, B (highest) and D (lowest) are trained again with a second seed.
- The order of the models does not follow the training metrics: D had the highest
  `rewards/margins` (0.704) and has the lowest win rate. Those metrics were measured on pairs from each
  model's own sample.

## Checks made after seeing the results
One-off calculations from the saved verdicts. They were not planned in advance, so they give
hypotheses to test and do not change the conclusions above.

Differences in win rate against base between two models, paired by prompt:

| pair | difference | 95% interval |
|---|---|---|
| B − A | 0.009 | −0.054 to 0.073 |
| C − A | −0.039 | −0.101 to 0.023 |
| D − A | −0.064 | −0.129 to 0.003 |
| C − B | −0.048 | −0.113 to 0.018 |
| D − B | −0.073 | −0.138 to −0.011 |
| D − C | −0.025 | −0.095 to 0.044 |

Only D − B excludes 0. The intervals are not corrected for six comparisons, and B and D are the
highest and the lowest of the four, so this needs the second seed.

Win rate by response length in tokens, without identical responses:

| model | longer than base | pairs | not longer | pairs |
|---|---|---|---|---|
| A | 0.488 | 124 | 0.539 | 70 |
| B | 0.504 | 130 | 0.538 | 65 |
| C | 0.437 | 91 | 0.492 | 90 |
| D | 0.419 (0.347–0.490) | 149 | 0.511 (0.394–0.628) | 47 |

- The judge does not reward longer responses here: every model has a lower win rate where its response
  is longer than the base model's. For D the two intervals overlap, and its win rate does not fall
  steadily as the responses get longer.
- Truncated responses do not explain the result of D: without the 3 of them its win rate is 0.444.
- In 22 pairs that D lost in both orders, the judge often names invented details or drifting away
  from the request. Pairs that D won were not read, so this may not be specific to D.

## Learning rate control: rules set before the runs
**Replaced on 2026-12-15 by a shorter control with another judge, see "Short learning rate control" below.**

Written on 2026-12-15, after the judge results of A–D above and before any run with another learning
rate. The control was not part of the original plan. It was added because no model, including A, is
shown to differ from the base model, so 5e-6 may be too low.
[Clean First, Align Later](https://arxiv.org/html/2509.23564v2) used 5e-5 with LoRA r 16 and beta 0.1.

- Candidates: sample A, seed 42, learning rates 5e-6 (the existing adapter `adapter-a:v0`), 2e-5 and
  5e-5. Everything else is unchanged.
- Metric: win rate against the base model from `eval/judge.py` on the 200 prompts of
  `eval/dev_prompts.jsonl`. The heldout prompts, IFEval and the training metrics are not used for
  the choice.
- A learning rate qualifies if its 95% interval is entirely above 0.5. A model whose responses fail
  the checks of `eval/generate.py` (e.g. more than 2% truncated) does not qualify.
- If at least one qualifies, the one with the highest win rate is taken; if equal, the lower one.
  - If it is 2e-5 or 5e-5, B, C and D are trained with it, and all four models are evaluated on the
    heldout prompts and IFEval. The second seed then goes to the best and the worst of these new
    models instead of the 5e-6 B and D.
  - If it is 5e-6, nothing is retrained, and B and D get the second seed as planned above.
- If none qualifies, 5e-6 is kept and B and D get the second seed. The conclusion is then that no
  effect was found for this model and this amount of data.
- The results of A–D with 5e-6 stay in this report in every case.
- With three candidates, the chance that at least one interval is above 0.5 by luck is higher than
  for one. The dev win rate of the chosen model is also biased upwards, so it is not reported as the
  result; the heldout win rate is.

## Judge check against human labels: rules set before the run
Written on 2026-12-15, after the judge results of A–D and before judging any human-labeled pair. The
check was not part of the original plan. The judge was only tested on 1.5B against 0.5B, which is a
large quality gap, so it is unknown how well it agrees with the HelpSteer3 annotators.

- Data: HelpSteer3 validation pairs whose prompt does not occur in train, without ties and repeated
  prompts. `eval/judge_human_check.py` builds them.
- `eval/judge.py` is run unchanged: the candidate is the response chosen by the annotators, the
  baseline is the rejected one. The win rate is the agreement with the annotators.
- The judge passes if both hold:
  - the agreement is at least 0.70. The threshold is a judgment call, somewhat below the 0.760 of
    `claude-haiku-5-5` with the same prompt on the training pool (`data_notes.md`);
  - the agreement on pairs where the chosen response is longer is not significantly lower than on the
    other pairs, i.e. the 95% interval of the difference is not entirely below 0.
- If it passes, the learning rate control goes ahead as planned. If it fails, the control does not
  start until another judge is chosen, and A–D and 1.5B against 0.5B are judged again with it.

### Result: the judge fails
W&B run `48zolo94`, 712 pairs, 1 failed (token limit). Verdicts in `eval/judge_human.jsonl`.
Agreement is the mean score of the annotators' choice; a tie counts as 0.5.

| pairs | agreement | 95% interval | count |
|---|---|---|---|
| all | 0.773 | 0.745–0.800 | 711 |
| chosen longer | 0.745 | 0.706–0.782 | 410 |
| chosen not longer | 0.812 | 0.772–0.850 | 301 |
| code | 0.798 | 0.736–0.856 | 146 |
| general | 0.740 | 0.699–0.780 | 355 |
| multilingual | 0.871 | 0.815–0.922 | 116 |
| stem | 0.739 | 0.660–0.819 | 94 |
| strength 1 | 0.678 | 0.623–0.731 | 223 |
| strength 2 | 0.786 | 0.746–0.825 | 346 |
| strength 3 | 0.891 | 0.842–0.933 | 142 |

- First condition met: 0.773 is above 0.70. Position gap −0.016, order agreement 0.868.
- Second condition not met: chosen longer minus not longer is −0.068 (−0.123 to −0.013).

Checks made after seeing this result:

- The annotators prefer the longer response in 57.7% of the pairs, the judge in 51.0%.
- The difference stays about the same within groups of equal strength (weighted −0.063) and within
  domains (weighted −0.072). It is largest in general: −0.132 (−0.210 to −0.053).
- `claude-haiku-5-5` with the same prompt does not have this bias on the training pool: 0.790 where
  chosen is longer, 0.717 otherwise. It prefers the longer response in 58.3% of the pairs, the
  annotators in 59.3%. These are other pairs than the 712 above.
- A, B and D write longer responses than the base model, D the most, so their win rates above may be
  too low. How much is unknown: the bias was measured on HelpSteer3 responses, not on theirs.

## Replacement judge: rules set before the run
Written on 2026-12-15, after the result above and before Haiku judged any of the 712 pairs or any
response of A–D.

- Candidate: `claude-haiku-5-5`, effort low, with the same prompt, as in `data/judge_pairs.py`.
- It is checked on the same 712 pairs with the same two conditions.
- If it passes, it judges 1.5B against 0.5B and A–D against the base model. The check on 1.5B against
  0.5B is passed if the 95% interval is entirely above 0.5.
- If both checks are passed, Haiku is the main judge. Its win rates decide which models get the
  second seed, and it is used for the learning rate control. The gpt-5.4-mini results stay in this report.
- Haiku selected the pairs of sample D, so it may favor model D. For D both judges are reported. The
  learning rate control uses only sample A and is not affected.

### Result: Haiku passes both checks
Human-labeled pairs: W&B run `pk47s9lw`, 712 pairs, 1 failed (refusal). Verdicts in
`eval/judge_haiku_human.jsonl`.

| | gpt-5.4-mini | Haiku |
|---|---|---|
| agreement, all pairs | 0.773 (0.745–0.800) | 0.768 (0.741–0.795) |
| chosen longer | 0.745 | 0.794 |
| chosen not longer | 0.812 | 0.733 |
| difference | −0.068 (−0.123 to −0.013) | 0.061 (0.006 to 0.116) |
| prefers the longer response (annotators: 57.7%) | 51.0% | 57.1% |
| position gap | −0.016 | 0.056 |

- Haiku is not more accurate than gpt-5.4-mini. It differs in how often it prefers the longer response,
  which is close to the annotators.
- The difference by length is now significant in the other direction. The rule set before the run did
  not cover this case.
- 1.5B against 0.5B: 0.787 (0.739–0.834), run `w03m764u`, position gap 0.100.

### A–D against the base model, judged by Haiku
Verdicts in `eval/judge_haiku_<x>_vs_base.jsonl`. No request failed.

| model | W&B run | win rate | 95% interval | wins / ties / losses | position gap | order agreement | gpt-5.4-mini win rate |
|---|---|---|---|---|---|---|---|
| A | `gflk374e` | 0.594 | 0.539–0.647 | 95 / 46 / 59 | 0.092 | 0.686 | 0.506 |
| B | `0wn5nnhp` | 0.537 | 0.482–0.593 | 85 / 45 / 70 | 0.105 | 0.687 | 0.515 |
| C | `10ewosm0` | 0.525 | 0.471–0.579 | 73 / 61 / 66 | 0.045 | 0.669 | 0.468 |
| D | `8rf77j2c` | 0.569 | 0.515–0.623 | 84 / 57 / 59 | 0.188 | 0.638 | 0.443 |

- A and D are better than the base model by the rule of this report. B and C are not shown to differ.
- D was trained on pairs selected by Haiku, so its result may be too high. gpt-5.4-mini gives 0.443.
- The result depends on the judge: with gpt-5.4-mini no model differs from the base model.
- A has the highest win rate and C the lowest, so by the rule above these two get the second seed,
  instead of B and D.
- The learning rate control was added because A did not differ from the base model. With Haiku it does.

Differences between two models, paired by prompt, not corrected for six comparisons:

| pair | difference | 95% interval |
|---|---|---|
| B − A | −0.056 | −0.115 to 0.000 |
| C − A | −0.069 | −0.128 to −0.011 |
| D − A | −0.025 | −0.083 to 0.031 |
| C − B | −0.013 | −0.076 to 0.052 |
| D − B | 0.031 | −0.030 to 0.091 |
| D − C | 0.044 | −0.016 to 0.102 |

Check made after seeing the results, win rate by response length in tokens without identical responses:
A 0.625 where its response is longer than base and 0.546 otherwise, B 0.550 and 0.515, C 0.541 and
0.514, D 0.559 and 0.606.

## Changes after the new judge
Written on 2026-12-15, after the Haiku results of A–D and before any run with a second seed.

- The learning rate control is cancelled. Its reason was that A did not differ from the base model;
  judged by Haiku, A is better. The learning rate stays 5e-6.
- When the control was cancelled, the run of A with 2e-5 had already finished (`gn1xjxvb`, adapter
  `adapter-a-lr2e-05-seed42:v0`). The run with 5e-5 (`ojtagyo9`) was stopped before its first step.
  No responses were generated with the 2e-5 adapter, so there is no judge result for it.
- Training metrics of the two runs of A, mean over the last 50 steps. The pairs and the seed are the
  same, so the numbers can be compared. They do not show whether the responses are better.

  | learning rate | loss | rewards/accuracies | rewards/margins |
  |---|---|---|---|
  | 5e-6 | 0.648 | 0.623 | 0.189 |
  | 2e-5 | 0.606 | 0.662 | 0.453 |

- The second seed goes to A (highest win rate) and C (lowest) instead of B and D. The seed is 43,
  everything else is unchanged.
- The new models are judged by Haiku against the base model on the same 200 heldout prompts. Both
  seeds are reported.
- IFEval for A–D stays the secondary metric, as planned.

## Short learning rate control: rules set before the runs
Written on 2026-12-15, after the section above and before any response was generated with the 2e-5
adapter. It replaces the cancellation above. The 2e-5 adapter already exists, so the check needs no
training, and it has to come before the second seed: if 2e-5 is better, the second seed with 5e-6 is
not needed.

Already known when this was written: the training metrics of both runs of A, and the Haiku win rate of
A with 5e-6 on the heldout prompts (0.594).

- Candidates: sample A, seed 42, learning rates 5e-6 (`adapter-a:v0`) and 2e-5
  (`adapter-a-lr2e-05-seed42:v0`). 5e-5 is not trained.
- Metric: win rate against the base model on the 200 prompts of `eval/dev_prompts.jsonl`, judged by
  Haiku. The heldout prompts, IFEval and the training metrics are not used for the choice.
- A learning rate qualifies if its 95% interval is entirely above 0.5 and its responses pass the checks
  of `eval/generate.py`.
- If at least one qualifies, the one with the highest win rate is taken; if equal, 5e-6.
  - If it is 2e-5, B, C and D are trained with it, and all four models are evaluated on the heldout
    prompts and IFEval. The second seed (43) goes to the best and the worst of these models.
  - If it is 5e-6, nothing is retrained, and A and C get the second seed (43).
- If none qualifies, 5e-6 is kept, and A and C get the second seed (43).
- The choice does not require a significant difference between the two learning rates. The difference,
  paired by prompt, is reported with its 95% interval.
- The results of A–D with 5e-6 stay in this report in every case. The dev win rate of the chosen
  learning rate is biased upwards, so it is not reported as the result; the heldout win rate is.

## Limitations
- One seed per model and one generated response per prompt. The two judges disagree on A and D.
- 200 prompts: the intervals are about ±6 points wide, so smaller effects are not visible.
