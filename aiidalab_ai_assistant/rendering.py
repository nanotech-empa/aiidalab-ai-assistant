"""Small escaped Markdown subset for readable chat without executable HTML."""

import html
import json
import re
from urllib.parse import urlparse

from .openbis import repair_record_url

TOKENS = re.compile(
    r"`[^`\n]+`|\*\*[^*\n]+\*\*|(?<!\w)\*(?!\s)[^*\n]+?(?<!\s)\*(?!\w)|\[[^\]\n]+\]\([^\s)]+\)"
    r"|(?<![\w-])\d{17}-\d+(?![\w-])"
)
LIST_ITEM = re.compile(r"^\s*([-*+]|\d+\.)\s+(.+)$")
LINK = re.compile(r"\[([^\]]+)\]\(([^\s)]+)\)")


def action_title(tool, args, review):
    if tool == "control_process":
        verb = {"kill": "Stop", "pause": "Pause", "play": "Resume"}[args["action"]]
        return f"{verb} process {review.get('pk') or args['identifier']}"
    if tool == "submit_aiida_rerun":
        source = review.get("source", {}).get("pk", "")
        kind = (
            "NEB continuation" if review.get("operation") == "continue_neb" else "rerun"
        )
        return f"Submit {kind} from {source}".strip()
    if tool == "openbis_create_stm_result":
        return "Create STM comparison result"
    if tool == "openbis_create_publication_draft":
        return "Create publication draft"
    return str(args.get("action", tool)).replace("_", " ").capitalize()


def action_receipt(tool, args, result):
    if not isinstance(result, dict):
        result = {"result": result}
    if result.get("error") or result.get("returncode", 0) != 0:
        message = result.get("error") or result.get("output") or "The command failed."
        title = "Action failed · " + str(message).strip().splitlines()[-1]
    elif tool == "control_process":
        title = action_title(tool, args, result) + " · request processed"
        if args["action"] == "kill" and result.get("process_state") == "killed":
            title = f"Process {result['pk']} stopped"
    elif result.get("status") == "submitted" and result.get("process"):
        title = f"Submitted process {result['process']['pk']}"
    elif result.get("new_process_uuids"):
        title = "Submitted · " + ", ".join(result["new_process_uuids"])
    else:
        title = (
            action_title(tool, args, {})
            + " · "
            + str(result.get("status", "completed")).replace("_", " ")
        )
    record = result.get("record") or {}
    record_url = record.get("url", "")
    link = (
        f'<p><a href="{html.escape(repair_record_url(record_url), quote=True)}" '
        'target="_blank" rel="noopener noreferrer">Open in openBIS · '
        + html.escape(record.get("name") or record["permId"])
        + "</a></p>"
        if record_url and urlparse(record_url).scheme == "https"
        else ""
    )
    return (
        '<div class="assistant-action-result"><b>'
        + html.escape(title)
        + "</b>"
        + link
        + "<details><summary>Technical details</summary>"
        + '<pre style="white-space:pre-wrap">'
        + html.escape(json.dumps(result, indent=2, ensure_ascii=False))
        + "</pre></details></div>"
    )


def action_history(history):
    """Read receipts, including older process-control logs without a receipt ID."""
    evidence, completed, old_requests = {}, set(), {}
    revision_errors = {}
    for index, event in enumerate(history):
        if event["role"] == "user":
            old_requests.clear()
            revision_errors.clear()
        if event["role"] != "tool":
            continue
        try:
            value = json.loads(event["content"])
        except (TypeError, ValueError):
            continue
        if not isinstance(value, dict):
            continue
        meta = event["metadata"]
        args = meta.get("arguments", {})
        missing_revision = (
            value.get("error_type") == "ValidationError"
            and "'expected_revision' is a required property" in value.get("error", "")
        )
        if missing_revision or (revision_errors and "expected_revision" in args):
            edit = {k: v for k, v in args.items() if k != "expected_revision"}
            key = (meta.get("tool"), json.dumps(edit, sort_keys=True))
            if missing_revision:
                revision_errors.setdefault(key, []).append(index)
            elif "error" not in value:
                for previous in revision_errors.pop(key, []):
                    evidence[previous]["corrected_in_turn"] = True
        if meta.get("tool") == "control_process":
            key = (args.get("action"), args.get("identifier"))
            if value.get("status") == "awaiting_confirmation":
                old_requests[key] = value["action_id"]
            elif key in old_requests and "returncode" in value:
                value = {"confirmed_action_id": old_requests.pop(key), "result": value}
        evidence[index] = value
        if value.get("confirmed_action_id"):
            completed.add(value["confirmed_action_id"])
    return evidence, completed


def inline(text, record_urls=None):
    result, position = [], 0
    for match in TOKENS.finditer(text):
        result.append(html.escape(text[position : match.start()]))
        token = match.group()
        if token.startswith("`") or token[0].isdigit():
            literal = token.strip("`")
            label = html.escape(literal)
            if token.startswith("`"):
                label = "<code>" + label + "</code>"
            url = (record_urls or {}).get(literal)
            if url:
                label = (
                    f'<a href="{html.escape(url, quote=True)}" target="_blank" '
                    f'rel="noopener noreferrer">{label}</a>'
                )
            result.append(label)
        elif token.startswith("**"):
            result.append("<strong>" + inline(token[2:-2], record_urls) + "</strong>")
        elif token.startswith("*"):
            result.append("<em>" + inline(token[1:-1], record_urls) + "</em>")
        else:
            label, url = LINK.fullmatch(token).groups()
            label = inline(label)
            if urlparse(url).scheme.lower() not in {"", "http", "https"}:
                result.append(label)
            else:
                url = html.escape(repair_record_url(url), quote=True)
                result.append(
                    f'<a href="{url}" target="_blank" rel="noopener noreferrer">'
                    f"{label}</a>"
                )
        position = match.end()
    result.append(html.escape(text[position:]))
    return "".join(result)


def render_text(text, record_urls=None):
    lines = text.splitlines()
    result, index = [], 0
    while index < len(lines):
        line = lines[index]
        if line.strip().startswith("```"):
            code = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            result.append(
                '<pre style="white-space:pre-wrap"><code>'
                + html.escape("\n".join(code))
                + "</code></pre>"
            )
        elif (
            "|" in line
            and index + 1 < len(lines)
            and re.fullmatch(
                r"\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*", lines[index + 1]
            )
        ):

            def row(value, tag):
                cells = value.strip().strip("|").split("|")
                return (
                    "<tr>"
                    + "".join(
                        f'<{tag} style="text-align:left;padding:4px 8px;'
                        'overflow-wrap:normal">'
                        f"{inline(cell.strip(), record_urls)}</{tag}>"
                        for cell in cells
                    )
                    + "</tr>"
                )

            table = [row(line, "th")]
            index += 2
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                table.append(row(lines[index], "td"))
                index += 1
            index -= 1
            result.append(
                '<div class="assistant-table">'
                '<table style="border-collapse:collapse;max-width:100%;'
                'white-space:normal">' + "".join(table) + "</table></div>"
            )
        elif re.match(r"^#{1,6}\s", line):
            result.append(
                "<h4>" + inline(line.lstrip("#").lstrip(), record_urls) + "</h4>"
            )
        elif item := LIST_ITEM.match(line):
            ordered = item[1].endswith(".")
            tag = "ol" if ordered else "ul"
            start = f' start="{item[1][:-1]}"' if ordered and item[1] != "1." else ""
            items = []
            while item and item[1].endswith(".") == ordered:
                items.append("<li>" + inline(item[2], record_urls) + "</li>")
                index += 1
                item = LIST_ITEM.match(lines[index]) if index < len(lines) else None
            index -= 1
            result.append(f"<{tag}{start}>" + "".join(items) + f"</{tag}>")
        else:
            result.append(inline(line, record_urls))
        index += 1
    return "\n".join(result)
