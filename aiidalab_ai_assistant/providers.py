"""Provider adapters share application tools and conversation format."""

import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

from .client import AIServiceError
from .images import provider_messages


def check_endpoint(url):
    parsed = urlparse(url)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Use a base API URL without credentials or query parameters")
    if parsed.scheme == "https" and parsed.hostname:
        return
    if parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
        return
    raise ValueError("Use HTTPS, or a local HTTP endpoint")


class APIProvider:
    def __init__(self, kind, key, endpoint):
        if kind not in {"openai", "anthropic"}:
            raise ValueError("Unknown API provider")
        check_endpoint(endpoint)
        if not key:
            raise ValueError("Enter an API key")
        self.kind, self.key, self.endpoint = kind, key, endpoint.rstrip("/")

    def request(self, path, payload=None):
        headers = {"Content-Type": "application/json"}
        if self.kind == "anthropic":
            headers.update({"x-api-key": self.key, "anthropic-version": "2023-06-01"})
        else:
            headers["Authorization"] = "Bearer " + self.key
        request = urllib.request.Request(
            self.endpoint + path,
            headers=headers,
            data=json.dumps(payload).encode() if payload is not None else None,
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise AIServiceError(
                f"{self.kind} returned HTTP {exc.code}. Check the model, "
                "thinking level, endpoint and account access."
            ) from exc
        except OSError as exc:
            raise AIServiceError(
                f"Could not reach {self.kind}: {type(exc).__name__}"
            ) from exc

    def models(self):
        items, cursor = [], None
        while True:
            page = self.request("/models" + ("?after_id=" + cursor if cursor else ""))
            for row in page.get("data", []):
                capabilities = row.get("capabilities", {})
                effort = capabilities.get("effort", {})
                levels = [
                    level
                    for level in ("low", "medium", "high", "xhigh", "max")
                    if effort.get(level, {}).get("supported", False)
                ]
                items.append(
                    {
                        "id": row["id"],
                        "label": row.get("display_name", row["id"]),
                        "efforts": levels,
                        "capabilities": capabilities,
                    }
                )
            if not page.get("has_more") or not page.get("last_id"):
                break
            cursor = page["last_id"]
        return items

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
        if not model:
            raise ValueError("Select a model")
        progress = progress or (lambda text: None)
        tools = registry.definitions()
        if self.kind == "openai":
            payload = {
                "model": model,
                "instructions": instructions,
                "input": provider_messages(messages, "openai"),
                "store": False,
                "tools": [{"type": "function", **t, "strict": False} for t in tools],
            }
            if effort != "default":
                payload["reasoning"] = {"effort": effort}
            for _ in range(24):
                if cancel and cancel.is_set():
                    raise AIServiceError("Stopped")
                response = self.request("/responses", payload)
                output = response.get("output", [])
                calls = [i for i in output if i.get("type") == "function_call"]
                payload["input"].extend(output)
                if not calls:
                    text = response.get("output_text") or "\n".join(
                        c["text"]
                        for item in output
                        for c in item.get("content", [])
                        if c.get("type") == "output_text"
                    )
                    if not text:
                        raise AIServiceError("Provider returned no answer")
                    return {
                        "text": text,
                        "model": response.get("model", model),
                        "effort": effort,
                    }
                for call in calls:
                    if cancel and cancel.is_set():
                        raise AIServiceError("Stopped")
                    progress(call["name"])
                    try:
                        args = json.loads(call["arguments"])
                    except (TypeError, ValueError):
                        result = {"error": "Tool arguments must be valid JSON"}
                    else:
                        result = registry.call(call["name"], args)
                    payload["input"].append(
                        {
                            "type": "function_call_output",
                            "call_id": call["call_id"],
                            "output": json.dumps(result),
                        }
                    )
        else:
            payload = {
                "model": model,
                "system": instructions,
                "messages": provider_messages(messages, "anthropic"),
                "max_tokens": 8192,
                "tools": [
                    {
                        "name": t["name"],
                        "description": t["description"],
                        "input_schema": t["parameters"],
                    }
                    for t in tools
                ],
            }
            if effort != "default":
                payload.update(
                    thinking={"type": "adaptive"}, output_config={"effort": effort}
                )
            for _ in range(24):
                if cancel and cancel.is_set():
                    raise AIServiceError("Stopped")
                response = self.request("/messages", payload)
                blocks = response.get("content", [])
                calls = [b for b in blocks if b.get("type") == "tool_use"]
                payload["messages"].append({"role": "assistant", "content": blocks})
                if not calls:
                    if response.get("stop_reason") == "max_tokens":
                        raise AIServiceError(
                            (
                                "The provider reached its output limit; no complete "
                                "answer was returned."
                            )
                        )
                    text = "\n".join(
                        b["text"] for b in blocks if b.get("type") == "text"
                    )
                    if not text:
                        raise AIServiceError("Provider returned no answer")
                    return {
                        "text": text,
                        "model": response.get("model", model),
                        "effort": effort,
                    }
                results = []
                for call in calls:
                    if cancel and cancel.is_set():
                        raise AIServiceError("Stopped")
                    progress(call["name"])
                    result = registry.call(call["name"], call["input"])
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": call["id"],
                            "content": json.dumps(result),
                            "is_error": "error" in result,
                        }
                    )
                payload["messages"].append({"role": "user", "content": results})
        raise AIServiceError(
            (
                "Tool-step limit reached. Completed actions are recorded"
                " in the conversation."
            )
        )
