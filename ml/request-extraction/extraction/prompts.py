"""The two prompts the experiment compares.

production_prompt() is the prompt the agents service sends to Gemini today, built from the same
extract.md file and filled in the same way as build_extract_prompt() in
src/agents-service/atlas_agents/request_understanding/agent.py. short_messages() is the
instruction the fine-tuned model learns from: no rules or examples, the training data teaches them.
"""

import json
import os
import re
from pathlib import Path
from typing import Any

_RELATIVE_PROMPT = Path("src/agents-service/atlas_agents/request_understanding/prompts/extract.md")
# The training image has no repository checkout, so the build copies extract.md next to this file.
_BUNDLED_PROMPT = Path(__file__).parent / "extract.md"
_USER_MESSAGE_TAG = re.compile(r"</?\s*user_message\s*>", re.IGNORECASE)

SHORT_INSTRUCTION = ("Extract the user's load-testing request as one JSON object with target, specs and "
                     "total_budget_usd. Start from the draft, include only values the user stated.")


# The order the dataset writes spec keys in, and so the only order of draft the model has read.
_KEY_ORDER = ("target", "specs", "total_budget_usd",
              "type", "url", "image", "port", "health_path",
              "objective", "slo", "workload", "constraints",
              "p99_latency_ms", "p95_latency_ms", "max_error_rate",
              "method", "path", "target_rps",
              "budget", "execution")
_KEY_RANK = {key: rank for rank, key in enumerate(_KEY_ORDER)}


def in_training_order(value: Any) -> Any:
    """The same JSON value with object keys in the order the training data uses.

    A draft that arrives as a parsed object may have lost that order: Vertex AI's predict API carries
    instances as protobuf Structs and delivers them with keys sorted alphabetically. Given
    {"specs": ..., "target": ...} the fine-tuned model drops the target. Unknown keys keep their order
    after the known ones.
    """
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: _KEY_RANK.get(key, len(_KEY_RANK)))
        return {key: in_training_order(value[key]) for key in keys}
    if isinstance(value, list):
        return [in_training_order(item) for item in value]
    return value


def _template() -> str:
    path = Path(os.environ.get("ATLAS_EXTRACT_PROMPT", ""))
    # In a checkout, the repository root is an ancestor of this file; the image is too shallow for that.
    repo_copies = [parent / _RELATIVE_PROMPT for parent in Path(__file__).resolve().parents]
    for candidate in (path, _BUNDLED_PROMPT, *repo_copies):
        if candidate.is_file():
            return candidate.read_text()
    raise FileNotFoundError("extract.md not found; set ATLAS_EXTRACT_PROMPT")


def _strip_user_message_tags(message: str) -> str:
    while True:
        cleaned = _USER_MESSAGE_TAG.sub("", message)
        if cleaned == message:
            return cleaned
        message = cleaned


def _values(example: dict[str, Any]) -> dict[str, str]:
    return {
        "draft": json.dumps(example["draft"]),
        "questions": json.dumps(example["questions"]),
        "message": _strip_user_message_tags(example["message"]),
    }


def production_prompt(example: dict[str, Any]) -> str:
    values = _values(example)
    return re.sub(r"\{\{(draft|questions|message)\}\}", lambda m: values[m.group(1)], _template())


def short_messages(example: dict[str, Any]) -> list[dict[str, str]]:
    values = _values(example)
    user = (f"Draft: {values['draft']}\nPrevious questions: {values['questions']}\n"
            f"<user_message>{values['message']}</user_message>")
    return [{"role": "system", "content": SHORT_INSTRUCTION}, {"role": "user", "content": user}]


def target_text(example: dict[str, Any]) -> str:
    """The answer the model is trained to produce: compact JSON, keys in a fixed order."""
    return json.dumps(example["output"], ensure_ascii=False)
