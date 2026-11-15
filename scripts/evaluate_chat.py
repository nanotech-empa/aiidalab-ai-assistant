"""Opt-in browser evaluation using existing app sign-in; never approves actions."""

import argparse
import json
import time
from pathlib import Path
from urllib.parse import urlparse

from aiidalab_ai_assistant.evaluation import (
    assess_trace,
    latest_event_id,
    load_cases,
    turn_evidence,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--port", type=int, default=8888)
    parser.add_argument("--browser", help="Existing Chromium executable; no download")
    parser.add_argument("--timeout", type=int, default=420)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path.home() / ".local/share/aiidalab-assistant/conversations.sqlite",
    )
    args = parser.parse_args()
    cases = load_cases(args.cases, json.loads(args.bindings.read_text()))
    if args.case:
        cases = [case for case in cases if case["id"] in args.case]
        if len(cases) != len(set(args.case)):
            parser.error("Unknown or duplicate case selection")
    if args.output.exists():
        parser.error(
            "Use a new output directory; previous evidence is never overwritten"
        )
    args.output.mkdir(parents=True)
    servers = [
        json.loads(path.read_text())
        for path in (Path.home() / ".local/share/jupyter/runtime").glob(
            "jpserver-*.json"
        )
    ]
    server = next(item for item in servers if item.get("port") == args.port)
    token = server.get("token", "")
    base = f"http://127.0.0.1:{args.port}"

    # Authentication stays in this browser context. Never include it in receipts.
    def safe(value):
        return str(value).replace(token, "[REDACTED]") if token else str(value)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        launch = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        if args.browser:
            launch["executable_path"] = args.browser
        browser = playwright.chromium.launch(**launch)
        context = browser.new_context(viewport={"width": 1500, "height": 1100})
        response = context.request.get(
            base, headers={"Authorization": "token " + token}
        )
        if response.status != 200:
            raise RuntimeError("Cannot open the existing Jupyter server")
        try:
            for case in cases:
                page = context.new_page()
                receipt = {
                    "case": case,
                    "status": "ERROR",
                    "turns": [],
                    "browser_errors": [],
                    "notebook_sessions_retained": [],
                }
                start = time.monotonic()
                page.on(
                    "pageerror",
                    lambda error, record=receipt: record["browser_errors"].append(
                        safe(error)
                    ),
                )

                def own_session(response, record=receipt):
                    if (
                        urlparse(response.url).path.endswith("/api/sessions")
                        and response.request.method == "POST"
                        and response.status == 201
                    ):
                        record["notebook_sessions_retained"].append(
                            response.json()["id"]
                        )

                page.on("response", own_session)
                try:
                    page.goto(
                        base + case["route"],
                        wait_until="domcontentloaded",
                        timeout=30000,
                    )
                    chat = page.locator(".aiidalab-assistant")
                    chat.wait_for(state="attached", timeout=90000)
                    if not chat.is_visible():
                        page.get_by_text("AI assistant", exact=True).click()
                    chat.wait_for(state="visible", timeout=15000)
                    session = None
                    for question in case["questions"]:
                        boundary = latest_event_id(args.database)
                        chat.locator("textarea").first.fill(question)
                        chat.get_by_role("button", name="Send", exact=True).click()
                        print(
                            json.dumps({"case": case["id"], "stage": "working"}),
                            flush=True,
                        )
                        deadline = time.monotonic() + args.timeout
                        progress = time.monotonic() + 30
                        while time.monotonic() < deadline:
                            page.wait_for_timeout(1000)
                            found, events = turn_evidence(
                                args.database, question, boundary, session
                            )
                            if found:
                                session = found
                            if (
                                events
                                and events[-1]["role"] in {"assistant", "error"}
                                and chat.get_by_role(
                                    "button", name="Send", exact=True
                                ).is_enabled()
                            ):
                                break
                            if time.monotonic() > progress:
                                print(
                                    json.dumps(
                                        {
                                            "case": case["id"],
                                            "seconds": round(time.monotonic() - start),
                                        }
                                    ),
                                    flush=True,
                                )
                                progress = time.monotonic() + 30
                        else:
                            if chat.get_by_role(
                                "button", name="Stop", exact=True
                            ).is_enabled():
                                chat.get_by_role(
                                    "button", name="Stop", exact=True
                                ).click()
                            raise TimeoutError(
                                "Chat exceeded the configured time limit"
                            )
                        receipt["session"] = session
                        receipt["turns"].append(
                            {
                                "question": question,
                                "events": events,
                                "transcript": safe(
                                    chat.locator(".assistant-transcript").inner_text()
                                ),
                                "assessment": assess_trace(events, case),
                            }
                        )
                    receipt["status"] = "OBSERVED"
                    receipt["formatting"] = {
                        tag: chat.locator(".assistant-transcript " + tag).count()
                        for tag in ["strong", "code", "table"]
                    }
                except Exception as exc:
                    receipt["error"] = safe(exc)
                finally:
                    receipt["seconds"] = round(time.monotonic() - start)
                    receipt["reopen"] = case["route"] + (
                        "?assistant_session=" + receipt["session"]
                        if receipt.get("session")
                        else ""
                    )
                    page.close()
                    receipt["tab_closed"] = True
                    receipt["remaining_test_tabs"] = len(context.pages)
                    (args.output / (case["id"] + ".json")).write_text(
                        safe(json.dumps(receipt, indent=2)) + "\n"
                    )
                    print(
                        json.dumps({"case": case["id"], "status": receipt["status"]}),
                        flush=True,
                    )
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
