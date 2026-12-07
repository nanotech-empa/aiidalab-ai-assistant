"""Route reviewed app feedback to the installed application's GitHub tracker."""

import json
import re
import subprocess
import tomllib
from urllib.parse import urlencode

from .tools import object_schema

ASSISTANT_ID = "aiidalab-ai-assistant"
ASSISTANT_REPO = "nanotech-empa/aiidalab-ai-assistant"
# These distributions currently omit a tracker from their package metadata.
FALLBACK_REPOS = {
    "aiidalab-openbis": "nanotech-empa/aiidalab-openbis",
    "aiidalab-itensor-spectra": "nanotech-empa/aiidalab-itensor-spectra",
    "aiidalab-nanotech-coffee": "nanotech-empa/aiidalab-nanotech-coffee",
}
TRACKER = re.compile(
    r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][\w.-]*)"
    r"(?:/issues(?:/new)?)?/?\Z",
    re.ASCII,
)
KINDS = {"bug": "Bug report", "feature": "Feature request", "suggestion": "Suggestion"}


def feedback_repository(directory, cfg):
    urls = {}
    name = cfg.get("metadata", "name", fallback="")
    for line in cfg.get("metadata", "project_urls", fallback="").splitlines():
        key, sep, value = line.partition("=")
        if sep and value.strip():
            urls[key.strip().lower()] = value.strip()
    project_file = directory / "pyproject.toml"
    if project_file.is_file():
        try:
            with project_file.open("rb") as stream:
                project = tomllib.load(stream).get("project", {})
            name = project.get("name") or name
            urls.update({k.lower(): v for k, v in project.get("urls", {}).items()})
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    tracker = next(
        (
            urls[k]
            for k in ("bug tracker", "issues", "issue tracker", "bugs")
            if urls.get(k)
        ),
        None,
    )
    candidates = (
        [tracker]
        if tracker
        else [
            urls.get("repository"),
            urls.get("source"),
            urls.get("homepage"),
            urls.get("home"),
            cfg.get("metadata", "url", fallback=""),
        ]
    )
    for url in candidates:
        match = TRACKER.fullmatch(url.strip()) if isinstance(url, str) else None
        if match:
            return match[1].removesuffix(".git")
    if tracker:
        return None
    package = str(name).lower().replace("_", "-")
    return FALLBACK_REPOS.get(package) or FALLBACK_REPOS.get(directory.name)


def feedback_targets(apps_root=None):
    from .operations import discover_apps

    try:
        apps = discover_apps(apps_root)
    except FileNotFoundError:
        apps = []
    targets = {
        app["id"]: (app["title"], app["feedback_repository"])
        for app in apps
        if app.get("feedback_repository")
    }
    targets.setdefault(ASSISTANT_ID, ("AI Assistant", ASSISTANT_REPO))
    return targets


def register_feedback(registry, apps_root=None, review=None):
    def prepare(app_id, kind, title, body):
        targets = feedback_targets(apps_root)
        if app_id not in targets:
            return {"error": "Choose an app with a GitHub tracker.", "apps": targets}
        if not title.strip() or not body.strip():
            raise ValueError("Provide a title and description.")
        draft = dict(app_id=app_id, kind=kind, title=title.strip(), body=body.strip())
        if review:
            review(draft)
        return {"status": "draft", "repository": targets[app_id][1], **draft}

    registry.add(
        "prepare_app_feedback",
        "Draft a GitHub bug report, feature request or suggestion for an app. "
        "Use the app ID from list_apps. The user reviews and submits the draft.",
        object_schema(
            {
                "app_id": {"type": "string"},
                "kind": {"type": "string", "enum": list(KINDS)},
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "body": {"type": "string", "minLength": 1, "maxLength": 60000},
            },
            ["app_id", "kind", "title", "body"],
        ),
        prepare,
    )


def browser_link(repo, title, body):
    base = f"https://github.com/{repo}/issues/new"
    link = base + "?" + urlencode({"title": title, "body": body})
    if len(link) > 8000:
        return base + "?" + urlencode(
            {"title": title}
        ), "Open GitHub and copy the description"
    return link, "Review and submit on GitHub"


def github_login():
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "user", "--jq", ".login"],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    login = result.stdout.strip()
    if not login:
        raise ValueError("Missing GitHub login.")
    return login


def publish_issue(repo, title, body, author):
    """Called only by the review widget's explicit publish button."""
    if github_login() != author:
        raise ValueError("The active GitHub account changed. Review the account again.")
    result = subprocess.run(
        [
            "gh",
            "api",
            "--hostname",
            "github.com",
            "--method",
            "POST",
            f"repos/{repo}/issues",
            "--input",
            "-",
        ],
        input=json.dumps({"title": title, "body": body}),
        text=True,
        capture_output=True,
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "GitHub did not confirm creation.")
    number = json.loads(result.stdout)["number"]
    if type(number) is not int or number < 1:
        raise ValueError("GitHub returned an invalid issue number.")
    return f"https://github.com/{repo}/issues/{number}"
