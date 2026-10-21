"""CSCS Inference: native Chat Completions, sharing the application's tools.

Capability hints follow https://docs.cscs.ch/services/inference/api/ (2026-10-21).
Availability always comes from the authenticated catalog, not these hints.
Gemma's thinking switch uses vLLM's documented chat_template_kwargs, verified
against the CSCS deployment on 2026-10-21.
"""

import json

from .client import AIServiceError
from .providers import APIProvider

ENDPOINT = "https://api.inference.cscs.ch/v1"
GEMMA = "google/gemma-4-31B-it"
KIMI = "moonshotai/Kimi-K2.7-Code"
TOOL_PROTOCOL_REPAIR = (
    "Application protocol error: your previous reply printed a tool call as "
    "answer text. No tool from that reply was executed. Use the supplied "
    "structured function-calling interface for the intended call, then continue "
    "from its result. Do not print function calls or protocol markers in your "
    "answer. If no tool is needed, answer the user's question in ordinary language."
)


def unparsed_tool_call(text):
    """Recognize leaked wire markers, without interpreting text as executable code.

    CSCS/Gemma has returned ``list_apps{}<tool_call|>`` with no tool_calls.
    Request a properly structured response instead of implementing a second
    tool language or executing a guessed/partially parsed call.
    """
    return isinstance(text, str) and any(
        marker in text for marker in ("<|tool_call>", "<tool_call|>")
    )


VISION = {
    GEMMA: True,
    KIMI: True,
    "nvidia/NVIDIA-Nemotron-3-Super-120B-A12B-BF16": False,
    "zai-org/GLM-5.2": False,
    "swiss-ai/Apertus-70B-Instruct-2509": False,
    "swiss-ai/Apertus-8B-Instruct-2509": False,
    **{
        f"swiss-ai/Apertus-v1.5-{size}{suffix}": True
        for size in ("8B", "70B")
        for suffix in ("", "-thinking")
    },
}


def capabilities(model):
    chat_only = model.startswith("swiss-ai/Apertus-") and model.endswith("-thinking")
    return {
        "vision": VISION.get(model),
        "tools": not chat_only,
        "efforts": ["enabled", "disabled"] if model == GEMMA else [],
    }


def model_note(model):
    caps = capabilities(model)
    notes = []
    if caps["vision"] is not None:
        notes.append("Image input supported." if caps["vision"] else "Text input only.")
    if not caps["tools"]:
        notes.append("Chat only: CSCS disables tools for this thinking variant.")
    if caps["efforts"]:
        notes.append("Thinking on/off supported; tool-call reliability can vary.")
    else:
        notes.append("Thinking uses this model's server default.")
    return " ".join(notes)


def chat_messages(messages):
    result = []
    for message in messages:
        content = message["content"]
        images = message.get("images", [])
        if images:
            if message["role"] != "user":
                raise ValueError("Images must belong to a user message.")
            # Images first also follows Gemma's multimodal recommendation.
            content = [
                {"type": "image_url", "image_url": {"url": image["data_url"]}}
                for image in images
            ] + [{"type": "text", "text": content}]
        result.append({"role": message["role"], "content": content})
    return result


class Usage:
    """Sum request totals, never count reasoning/cache subsets a second time."""

    def __init__(self):
        self.requests = 0
        self.reported = 0
        self.input = self.output = self.total = 0

    def add(self, value):
        if not isinstance(value, dict):
            return
        counts = [
            value.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        ]
        if not all(type(n) is int and n >= 0 for n in counts):
            return
        self.reported += 1
        self.input += counts[0]
        self.output += counts[1]
        self.total += counts[2]

    def summary(self):
        if not self.reported:
            return None
        return {
            "input_tokens": self.input,
            "output_tokens": self.output,
            "total_tokens": self.total,
            "requests": self.requests,
            "reported_requests": self.reported,
            "complete": self.requests == self.reported,
        }


class CSCSProvider(APIProvider):
    def __init__(self, key, endpoint=ENDPOINT):
        super().__init__("openai", key, endpoint)
        self.kind = "cscs"  # The inherited HTTPS transport uses Bearer auth.

    def models(self):
        rows = super().models()
        preferred = next(
            (name for name in (GEMMA, KIMI) if any(r["id"] == name for r in rows)), None
        )
        for row in rows:
            caps = capabilities(row["id"])
            row.update(
                capabilities=caps,
                efforts=caps["efforts"],
                default=row["id"] == preferred,
            )
        return rows

    def validate(self, model, effort, has_images=False):
        if not model:
            raise ValueError("Select a model first")
        caps = capabilities(model)
        if has_images and caps["vision"] is False:
            raise ValueError(
                "This CSCS model accepts text only. Choose an image-capable model "
                "to continue this image conversation."
            )
        if effort != "default" and effort not in caps["efforts"]:
            raise ValueError(
                "This thinking setting is not supported by the CSCS adapter "
                "for this model. Choose Provider default."
            )

    def answer(
        self,
        instructions,
        messages,
        registry,
        model,
        effort="default",
        progress=None,
        cancel=None,
    ):
        self.validate(model, effort, any(m.get("images") for m in messages))
        progress = progress or (lambda _: None)
        tools = registry.definitions() if capabilities(model)["tools"] else []
        if not tools:
            instructions += (
                "\nNo application tools are available in this request. Answer using "
                "the supplied context; explain that you cannot inspect fresh data or "
                "change app fields. Never claim to have executed an action."
            )
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": instructions}]
            + chat_messages(messages),
            "max_tokens": 8192,
            "stream": False,
        }
        if tools:
            payload.update(
                tools=[{"type": "function", "function": t} for t in tools],
                tool_choice="auto",
            )
        if effort != "default":
            payload["chat_template_kwargs"] = {"enable_thinking": effort == "enabled"}
        usage = Usage()
        repaired = False
        try:
            for _ in range(24):
                if cancel and cancel.is_set():
                    raise AIServiceError("Stopped")
                usage.requests += 1
                progress(f"Waiting for CSCS (request {usage.requests})")
                response = self.request("/chat/completions", payload)
                usage.add(response.get("usage"))
                actual_model = response.get("model") or model
                if actual_model != model:
                    raise AIServiceError(
                        "CSCS returned a different model from the one selected. "
                        "No tools were executed from that response."
                    )
                choices = response.get("choices", [])
                if not choices:
                    raise AIServiceError("CSCS returned no completion choices.")
                choice = choices[0]
                if choice.get("finish_reason") not in {"stop", "tool_calls"}:
                    raise AIServiceError(
                        "CSCS did not complete the response (output limit or "
                        "filtering). No tools from that response were executed."
                    )
                message = choice.get("message") or {}
                calls = message.get("tool_calls") or []
                if not calls and unparsed_tool_call(message.get("content")):
                    if not tools or repaired:
                        raise AIServiceError(
                            "CSCS returned a tool call as text instead of an "
                            "executable request. No tool from that reply ran. "
                            "Try a new message or choose another model."
                        )
                    repaired = True
                    progress("Requesting a corrected tool call")
                    payload["messages"].extend(
                        [
                            {"role": "assistant", "content": message["content"]},
                            {"role": "user", "content": TOOL_PROTOCOL_REPAIR},
                        ]
                    )
                    continue
                if not calls:
                    text = message.get("content")
                    if not isinstance(text, str) or not text.strip():
                        raise AIServiceError("CSCS returned no answer text.")
                    return {
                        "text": text,
                        "model": actual_model,
                        "effort": effort,
                        "usage": usage.summary(),
                    }
                if not tools:
                    raise AIServiceError(
                        "This CSCS model has no enabled application tools."
                    )
                # Preserve provider reasoning only within this tool turn. Do not
                # display or persist raw reasoning in the conversation history.
                assistant = {
                    "role": "assistant",
                    "content": message.get("content"),
                    "tool_calls": calls,
                }
                for key in ("reasoning", "reasoning_content"):
                    if message.get(key) is not None:
                        assistant[key] = message[key]
                for call in calls:
                    if (
                        not isinstance(call, dict)
                        or not call.get("id")
                        or call.get("type") != "function"
                        or not isinstance(call.get("function"), dict)
                    ):
                        raise AIServiceError("CSCS returned a malformed tool call.")
                payload["messages"].append(assistant)
                for call in calls:
                    if cancel and cancel.is_set():
                        raise AIServiceError("Stopped")
                    function = call["function"]
                    name = function.get("name", "")
                    progress(name)
                    try:
                        args = json.loads(function.get("arguments", ""))
                        if not isinstance(args, dict):
                            raise ValueError
                    except (TypeError, ValueError):
                        result = {"error": "Tool arguments must be a JSON object"}
                    else:
                        result = registry.call(name, args)
                    payload["messages"].append(
                        {
                            "role": "tool",
                            "tool_call_id": call["id"],
                            "content": json.dumps(result),
                        }
                    )
            raise AIServiceError(
                "Tool-step limit reached. Completed actions are recorded "
                "in the conversation."
            )
        except AIServiceError as exc:
            exc.usage = usage.summary()
            raise
