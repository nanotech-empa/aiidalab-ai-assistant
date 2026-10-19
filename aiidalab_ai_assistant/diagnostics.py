"""Read-only process evidence collection."""

from __future__ import annotations

import re
import subprocess

IDENTIFIER = re.compile(r"(?:\d+|[0-9a-fA-F-]{32,36})\Z")
UUID_IN_TEXT = re.compile(
    r"(?<![0-9a-f])([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?![0-9a-f])",
    re.IGNORECASE,
)
NAMED_PK_IN_TEXT = re.compile(
    r"\b(?:process|calculation|workflow|workchain|node)\s+(?:pk\s*)?#?\s*(\d+)\b",
    re.IGNORECASE,
)


def validate_identifier(value: str) -> str:
    value = value.strip()
    if not IDENTIFIER.fullmatch(value):
        raise ValueError("Enter an AiiDA PK or UUID (UUID is preferred).")
    return value


def extract_process_identifier(text: str) -> str | None:
    """Extract UUIDs or explicitly labelled PKs, not ordinary numeric parameters."""
    if match := UUID_IN_TEXT.search(text):
        return match.group(1)
    if match := NAMED_PK_IN_TEXT.search(text):
        return match.group(1)
    return None


def _verdi(*args: str) -> str:
    completed = subprocess.run(
        ["verdi", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = (completed.stdout + "\n" + completed.stderr).strip()
    return output[-12000:] or f"Command exited with status {completed.returncode}."


def collect_process_evidence(identifier: str) -> str:
    """Collect status and report only; never mutate the process."""
    identifier = validate_identifier(identifier)
    status = _verdi("process", "status", identifier)
    report = _verdi("process", "report", identifier)
    return (
        f"Read-only AiiDA evidence for {identifier}\n\n"
        f"--- process status ---\n{status}\n\n"
        f"--- process report ---\n{report}"
    )
