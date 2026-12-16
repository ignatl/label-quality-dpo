"""Haiku judge: requests through the Message Batches API and their results.

The prompt is the one of judge_common.py and one more sentence: the answer is plain
text and its last line is the verdict. With JSON output some explanations broke off
where a quotation mark should follow.

Used by judge.py, to compare models, and by data/judge_pairs.py, to judge the pool.
"""

import re
import time
from typing import Any, Literal

from anthropic import Anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages import MessageBatchIndividualResponse
from anthropic.types.messages.batch_create_params import Request

from judge_common import ORDERS, SYSTEM_PROMPT, build_messages, to_winner

MODEL = "claude-haiku-5-5"
EFFORT: Literal["low"] = "low"
MAX_TOKENS = 4096  # includes thinking tokens
# SYSTEM_PROMPT itself stays as it is: the gpt judge uses it with a JSON schema.
HAIKU_SYSTEM_PROMPT = (
    SYSTEM_PROMPT
    + "\n\nWrite plain text and make the last line exactly Verdict: 1, Verdict: 2 or "
    "Verdict: tie, with nothing else on that line."
)
VERDICT_LINE = re.compile(r"(?:\*\*)?Verdict: (1|2|tie)(?:\*\*)?")
# A batch is limited to 256 MB. A pair has at most about 4000 tokens, so this is far below.
BATCH_SIZE = 8000
POLL_SECONDS = 60


def build_request(pair: dict[str, Any], order: str) -> Request:
    """Build the judge request for one pair in one order.

    Args:
        pair: Pair as built by build_samples.to_pair.
        order: "candidate_first" (chosen is shown first) or "baseline_first".

    Returns:
        Batch request with custom_id "<pair id>-<order>".

    Raises:
        ValueError: order has another value.
    """
    if order not in ORDERS:
        raise ValueError(f"order={order!r}")
    responses = [pair["chosen"][0]["content"], pair["rejected"][0]["content"]]
    if order != ORDERS[0]:
        responses.reverse()
    _, user = build_messages(pair["prompt"], *responses)
    return Request(
        custom_id=f"{pair['id']}-{order}",
        params=MessageCreateParamsNonStreaming(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=HAIKU_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": str(user["content"])}],
            output_config={"effort": EFFORT},
        ),
    )


def parse_result(response: MessageBatchIndividualResponse) -> dict[str, Any]:
    """Convert one batch result to an output row.

    The verdict is read from the last non-empty line, the explanation is everything
    before it. A response without one of them does not raise: the row gets an error.

    Args:
        response: Result of a request built by build_request.

    Returns:
        Row with the fields that judge_common.summarize needs. winner is "candidate" if
        the judge picked the response chosen by the annotators. winner, verdict and
        explanation are None if there is no verdict, and error is None if there is.

    Raises:
        ValueError: custom_id does not have the format of build_request.
    """
    pair_id, order = response.custom_id.rsplit("-", 1)
    row: dict[str, Any] = {
        "id": pair_id,
        "order": order,
        "winner": None,
        "verdict": None,
        "explanation": None,
        "error": None,
        "identical": False,  # such pairs are not in the pool
        "prompt_tokens": 0,
        "completion_tokens": 0,
    }
    result = response.result
    if result.type == "errored":
        error = result.error.error
        return {**row, "error": f"{error.type}: {error.message}"}
    if result.type != "succeeded":
        return {**row, "error": result.type}

    message = result.message
    row["prompt_tokens"] = message.usage.input_tokens
    row["completion_tokens"] = message.usage.output_tokens
    # A refusal or a cut-off response has no verdict to rely on.
    if message.stop_reason != "end_turn":
        return {**row, "error": f"stop_reason: {message.stop_reason}"}
    # Thinking blocks can come before the text.
    text = "".join(b.text for b in message.content if b.type == "text")
    explanation, _, last_line = text.strip().rpartition("\n")
    match = VERDICT_LINE.fullmatch(last_line.strip())
    if match is None:
        return {**row, "error": f"no verdict, last line: {last_line!r}"}
    explanation = explanation.strip()
    if not explanation:
        return {**row, "error": "no explanation"}
    return {
        **row,
        "winner": to_winner(match[1], order),
        "verdict": match[1],
        "explanation": explanation,
    }


def submit(client: Anthropic, pool: list[dict[str, Any]]) -> list[str]:
    """Send the pairs to the Message Batches API.

    Args:
        client: Anthropic client.
        pool: Pairs to judge.

    Returns:
        ids of the created batches. Each is also printed as soon as it exists, so
        it is not lost if a later batch fails.

    Raises:
        anthropic.APIError: A batch cannot be created.
    """
    requests = [build_request(p, order) for p in pool for order in ORDERS]
    batch_ids = []
    for i in range(0, len(requests), BATCH_SIZE):
        chunk = requests[i : i + BATCH_SIZE]
        batch = client.messages.batches.create(requests=chunk)
        print(f"{batch.id}: {len(chunk)} requests", flush=True)
        batch_ids.append(batch.id)
    return batch_ids


def collect(client: Anthropic, batch_ids: list[str]) -> list[dict[str, Any]]:
    """Wait for the batches and read their results.

    Args:
        client: Anthropic client.
        batch_ids: ids printed by submit.

    Returns:
        Output rows sorted by pair id and order: the API returns results in any order.

    Raises:
        anthropic.APIError: A batch cannot be read.
    """
    rows = []
    for batch_id in batch_ids:
        while True:
            batch = client.messages.batches.retrieve(batch_id)
            if batch.processing_status == "ended":
                break
            print(f"{batch_id}: {batch.request_counts.processing} left", flush=True)
            time.sleep(POLL_SECONDS)
        rows += [parse_result(r) for r in client.messages.batches.results(batch_id)]
    return sorted(rows, key=lambda r: (r["id"], r["order"]))
