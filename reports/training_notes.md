# DPO training notes: samples A–D

Four LoRA adapters for `Qwen/Qwen2.5-1.5B-Instruct`, one per sample (see
[data_notes.md](data_notes.md)), trained with `train/dpo.py --sample <x>` on 2026-12-14.
Only the sample differs between the runs. Numbers are from the W&B runs and from
`eval/generations/<x>_generations.jsonl`.

## Setup
- DPO: beta 0.1, learning rate 5e-6 (cosine, 10% warmup), 1 epoch, 16 pairs per optimizer step,
  max_length 2048, bf16. The reference model is the base model with the adapter disabled.
- LoRA: r 16, alpha 32, dropout 0, all linear layers.
- Seed 42, one run per sample.
- Checked in W&B for all four runs: commit `2602011`, the same DPO and LoRA config, 8000 pairs,
  0 pairs over max_length, 500 steps, `data_sha256` equal to the hash in `data_notes.md`.

## Runs

| sample | W&B run | generations run | sec/step | peak GPU memory, GB |
|---|---|---|---|---|
| A | `6xiw4wsc` | `ozh5r79l` | 27.4 | 8.9 |
| B | `sviftddc` | `enorhksc` | 6.8 | 8.9 |
| C | `p12m4ibm` | `3yevcw8k` | 6.9 | 8.9 |
| D | `498vgng6` | `lkj6qcml` | 7.0 | 8.9 |

All runs used an RTX 4090. A ran on a different pod and was four times slower; the reason is unknown.
The adapters are the W&B artifacts `adapter-a` … `adapter-d`, version `v0`.

## Training metrics
Mean over the last 50 steps (800 pairs). Each pair is scored before the model is updated on it,
and with one epoch it has not been seen before.

| sample | loss | rewards/accuracies | rewards/margins | rewards/chosen | rewards/rejected |
|---|---|---|---|---|---|
| A | 0.648 | 0.623 | 0.189 | −0.378 | −0.567 |
| B | 0.607 | 0.683 | 0.287 | −0.344 | −0.631 |
| C | 0.693 | 0.539 | 0.012 | −0.159 | −0.171 |
| D | 0.509 | 0.758 | 0.704 | −0.633 | −1.336 |

- These numbers do not rank the models: each run is scored on pairs from its own sample.
  D contains only pairs where the LLM judge agrees with the annotators, so its pairs may simply
  be easier to tell apart.
- C is lower than A, as expected. If a model agreed with the original labels as often as A does
  (0.623), swapping 30% of them would give 0.7 × 0.623 + 0.3 × 0.377 = 0.549. C has 0.539.
- `rewards/chosen` is negative in all runs: the adapters lower the probability of the chosen
  responses too, but less than that of the rejected ones.

## Responses on the heldout prompts
200 prompts, the same sampling parameters for every model. No response is empty.

| model | identical to base | truncated at 8192 tokens | median tokens | mean tokens, without truncated |
|---|---|---|---|---|
| base | | 0 | 321 | 426 |
| A | 6 | 1 | 366 | 432 |
| B | 5 | 1 | 390 | 464 |
| C | 19 | 0 | 324 | 405 |
| D | 4 | 3 | 440 | 497 |

- D writes longer responses than the base model on 146 of the 197 prompts where neither response
  is truncated. The judge may prefer longer responses, so its win rates should be read
  together with response length.
- C is the closest to the base model, which matches its near-zero margin.

## Learning rate check
In the smoke run (512 pairs, 32 steps) 38 of 200 responses were identical to the base model, so it
was not clear that 5e-6 is enough. Run A was therefore done first, with conditions set in advance:
accuracies of at least 0.6 over the last 50 steps, a positive margin, and at most about 5% of the
responses identical to the base model. A passed (0.623, 0.189, 3%), and B–D used the same learning rate.
The judge was not used for this choice.

## Failed attempts
The first C and D runs on 2026-12-14 were lost. D stopped with CUDA out of memory while loading the
model: another process held 22.2 of 23.5 GiB. C most likely failed the same way; its log was not checked.
The likely cause is the vLLM engine process left by `eval/generate.py`, which ended with
`os._exit` without stopping its child processes. `hard_exit` now kills them first. This is covered by
a unit test but has not been checked on a GPU yet. The runs in the tables are complete reruns.

## Limitations
- One seed per sample, so small differences between the models may be noise.
- The training metrics come from training pairs; there was no separate evaluation set during training.
