"""Gradio page that shows two models' responses to one prompt side by side.

The models are served by one `vllm serve` process: the base model and the
LoRA adapters A, C and E (seed 42) from the Hugging Face Hub, selected by the
request's `model` field. Start the server first:

    uv run vllm serve Qwen/Qwen2.5-1.5B-Instruct --seed 42 --max-model-len 12288 \
        --enable-lora --max-loras 3 --max-lora-rank 16 \
        --lora-modules a=ignatlevagin/label-quality-dpo-qwen2.5-1.5b-a-seed42 \
            c=ignatlevagin/label-quality-dpo-qwen2.5-1.5b-c-seed42 \
            e=ignatlevagin/label-quality-dpo-qwen2.5-1.5b-e-seed42

Then the page (listens on 127.0.0.1:7860 only):

    uv run python demo/app.py

Without a GPU, --fake shows the page with placeholder responses and sends
no requests:

    uv run --with gradio python demo/app.py --fake
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from openai import OpenAI

BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
# Dropdown label -> model name served by vLLM: the base model under its own
# name, the adapters under the names given in --lora-modules.
MODELS: dict[str, str] = {
    "base": BASE_MODEL,
    "A: all pairs": "a",
    "C: 30% flipped": "c",
    "E: reward model vote": "e",
}
DEFAULT_LEFT = "base"
DEFAULT_RIGHT = "A: all pairs"
# Same as SAMPLING in eval/generate.py, except max_tokens: 8192 there, lower
# here so the page answers faster. tests/test_demo.py checks the other keys.
SAMPLING: dict[str, Any] = {
    "temperature": 0.7,
    "top_p": 0.8,
    "top_k": 20,
    "repetition_penalty": 1.1,
    "max_tokens": 2048,
    "seed": 42,
}
# Not part of the OpenAI API: vLLM reads them from the request body.
VLLM_ONLY = ("top_k", "repetition_penalty")
EXAMPLES_PATH = "eval/heldout_prompts.jsonl"
# Single-turn heldout prompts: an instruction to follow, code, advice.
EXAMPLE_IDS = ["heldout_096", "heldout_126", "heldout_154"]


def request_kwargs(model: str, prompt: str) -> dict[str, Any]:
    """Build the arguments of one chat completion request.

    Args:
        model: Model name served by vLLM (a value of MODELS).
        prompt: Text of the single user turn.

    Returns:
        Keyword arguments for client.chat.completions.create: model,
        messages, the OpenAI sampling parameters, and extra_body with the
        vLLM-only ones.

    Raises:
        Nothing.
    """
    sampling = {k: v for k, v in SAMPLING.items() if k not in VLLM_ONLY}
    return {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        **sampling,
        "extra_body": {k: SAMPLING[k] for k in VLLM_ONLY},
    }


def example_prompts(path: str, ids: list[str]) -> list[str]:
    """Read the example prompts from the prompts file.

    Args:
        path: Path to a jsonl file with one {id, domain, language, context}
            object per line, as eval/heldout_prompts.jsonl.
        ids: ids of single-turn prompts to return.

    Returns:
        The user turn of each prompt, in the order of ids.

    Raises:
        OSError: The file cannot be opened (e.g. FileNotFoundError).
        json.JSONDecodeError: A line is not valid JSON.
        KeyError: An id is not in the file.
        ValueError: A prompt has more than one turn.
    """
    with open(path) as f:
        by_id = {r["id"]: r for r in map(json.loads, f)}
    prompts = []
    for i in ids:
        context = by_id[i]["context"]
        if len(context) != 1:
            raise ValueError(f"{i}: {len(context)} turns, expected 1")
        prompts.append(context[0]["content"])
    return prompts


def answer(client: OpenAI | None, label: str, prompt: str) -> str:
    """Get one model's response to the prompt.

    Args:
        client: OpenAI client pointed at the vLLM server; None for the fake
            mode, which sends no request.
        label: Dropdown label of the model (a key of MODELS).
        prompt: Text of the single user turn.

    Returns:
        The response text; in the fake mode "<label> response to: <prompt>".

    Raises:
        KeyError: label is not in MODELS.
        openai.OpenAIError: The request failed (e.g. the server is not
            running).
    """
    model = MODELS[label]
    if client is None:
        return f"{label} response to: {prompt}"
    resp = client.chat.completions.create(**request_kwargs(model, prompt))
    return resp.choices[0].message.content or ""


def compare(
    client: OpenAI | None, prompt: str, left: str, right: str
) -> tuple[str, str]:
    """Get two models' responses to the prompt, with both requests in parallel.

    Args:
        client: As in answer.
        prompt: Text of the single user turn.
        left: Dropdown label of the left model.
        right: Dropdown label of the right model.

    Returns:
        The left and the right response.

    Raises:
        KeyError: A label is not in MODELS.
        openai.OpenAIError: A request failed.
    """
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(answer, client, label, prompt) for label in (left, right)
        ]
        return futures[0].result(), futures[1].result()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Arguments without the program name; None means sys.argv[1:].

    Returns:
        Namespace with base_url, port and fake.

    Raises:
        SystemExit: Arguments are invalid, or --help was given.
    """
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:8000/v1")
    p.add_argument("--port", type=int, default=7860)
    p.add_argument(
        "--fake", action="store_true", help="placeholder responses, no requests"
    )
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    # Imported here, not at the top: gradio is in the gpu extra, which CI does
    # not install, and tests import this module.
    import gradio as gr

    # vLLM accepts any key unless it was started with --api-key.
    client = None if args.fake else OpenAI(base_url=args.base_url, api_key="EMPTY")
    choices = list(MODELS)

    def on_click(prompt: str, left: str, right: str) -> tuple[str, str]:
        if not prompt.strip():
            raise gr.Error("Enter a prompt.")
        return compare(client, prompt, left, right)

    with gr.Blocks(title="label-quality-dpo") as page:
        gr.Markdown(
            "# label-quality-dpo\n"
            "Qwen2.5-1.5B-Instruct and its LoRA DPO adapters trained on HelpSteer3 "
            "samples A (all pairs), C (30% of labels flipped) and E (reward model "
            "vote), seed 42. One turn, the sampling of the evaluation."
        )
        prompt_box = gr.Textbox(label="Prompt", lines=4)
        gr.Examples(
            examples=[[p] for p in example_prompts(EXAMPLES_PATH, EXAMPLE_IDS)],
            inputs=[prompt_box],
        )
        button = gr.Button("Generate", variant="primary")
        with gr.Row():
            with gr.Column():
                left_model = gr.Dropdown(choices, value=DEFAULT_LEFT, label="Model")
                left_out = gr.Textbox(label="Response", lines=20)
            with gr.Column():
                right_model = gr.Dropdown(choices, value=DEFAULT_RIGHT, label="Model")
                right_out = gr.Textbox(label="Response", lines=20)
        button.click(
            on_click,
            inputs=[prompt_box, left_model, right_model],
            outputs=[left_out, right_out],
        )

    page.launch(server_name="127.0.0.1", server_port=args.port)
