"""Small escaped Markdown subset for readable chat without executable HTML."""

import html
import re
from urllib.parse import urlparse

from .openbis import repair_record_url

TOKENS = re.compile(r"`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^\s)]+\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^\s)]+)\)")


def inline(text):
    result, position = [], 0
    for match in TOKENS.finditer(text):
        result.append(html.escape(text[position : match.start()]))
        token = match.group()
        if token.startswith("`"):
            result.append("<code>" + html.escape(token[1:-1]) + "</code>")
        elif token.startswith("**"):
            result.append("<strong>" + html.escape(token[2:-2]) + "</strong>")
        else:
            label, url = LINK.fullmatch(token).groups()
            label = html.escape(label)
            if urlparse(url).scheme.lower() not in {"", "http", "https"}:
                result.append(label)
            else:
                url = html.escape(repair_record_url(url), quote=True)
                result.append(
                    f'<a href="{url}" target="_blank" rel="noopener noreferrer">'
                    f'{label}</a>'
                )
        position = match.end()
    result.append(html.escape(text[position:]))
    return "".join(result)


def render_text(text):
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
                        f'overflow-wrap:anywhere">{inline(cell.strip())}</{tag}>'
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
                '<table style="border-collapse:collapse;max-width:100%;'
                'white-space:normal">'
                + "".join(table)
                + "</table>"
            )
        elif re.match(r"^#{1,6}\s", line):
            result.append(
                "<strong>" + inline(re.sub(r"^#{1,6}\s+", "", line)) + "</strong>"
            )
        else:
            result.append(inline(line))
        index += 1
    return "\n".join(result)
