"""Small Responses API client with no credential persistence."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass


class AIServiceError(RuntimeError):
    """A user-displayable provider error."""


@dataclass(frozen=True)
class ServiceConfig:
    api_key: str
    model: str
    base_url: str = "https://api.openai.com/v1"

    def __post_init__(self):
        if not self.api_key.strip():
            raise ValueError("An API key is required.")
        if not self.model.strip():
            raise ValueError("A model name is required.")
        if not self.base_url.startswith(("https://", "http://localhost")):
            raise ValueError("Use HTTPS, or localhost for development.")


class ResponsesClient:
    """Call an OpenAI-compatible ``POST /responses`` endpoint."""

    def __init__(self, config: ServiceConfig, timeout: int = 90):
        self.config = config
        self.timeout = timeout

    def ask(self, instructions: str, prompt: str) -> str:
        payload = json.dumps(
            {
                "model": self.config.model,
                "instructions": instructions,
                "input": prompt,
            }
        ).encode()
        request = urllib.request.Request(
            f"{self.config.base_url.rstrip('/')}/responses",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:1000]
            raise AIServiceError(f"AI service returned HTTP {exc.code}: {detail}") from exc
        except (OSError, urllib.error.URLError) as exc:
            raise AIServiceError(f"Could not reach the AI service: {exc}") from exc

        text = result.get("output_text")
        if text:
            return text
        parts = []
        for item in result.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text" and content.get("text"):
                    parts.append(content["text"])
        if not parts:
            raise AIServiceError("The AI service returned no text response.")
        return "\n".join(parts)
