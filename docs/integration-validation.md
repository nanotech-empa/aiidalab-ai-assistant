# Integration validation — 2026-10-19

Work is isolated from installed apps and the concurrent ORCA open-shell/XPS branch.

| Component | Checkout | Branch/base |
| --- | --- | --- |
| Shared package | ~/opt/aiidalab-ai-assistant | feature/shared-app-assistant; prototype preserved as 77e5973 |
| Home | ~/opt/aiidalab-home-assistant | feature/assistant-panel; upstream 629322c |
| ORCA | ~/opt/aiidalab-orca-assistant | feature/assistant-panel; upstream afab9f9 |

The shared package has a local Git repository and no remote yet. No package was
installed and active Home/ORCA checkouts were not replaced. No calculation was
submitted, paused, played or killed during validation.

## Checks

- Core: 27 passing tests for session persistence, turn locks, model/effort choices,
  credential/provider and profile boundaries, reviewed tools, app links, inspection
  commands, HTML rendering and mocked OpenAI/Anthropic tool loops.
- ORCA: four passing tests using real widgets and disposable profiles: scientific
  validation, visible wizard transitions, stale edits, undo, submitted-input
  protection, bounded values and preservation of source geometry UUIDs.
- ORCA's 15 existing interface tests also pass with the assistant package on the
  import path, covering wizard transitions, submission retries and provenance.
- Ruff on changed shared-package modules/tests; Git whitespace checks.
- Real ChatGPT/Codex: gpt-6.1-sol, low effort, synthetic dynamic-tool probe
  completed successfully. No calculation data was included.
- Chromium: Home search/report/link tools; same conversation and model/effort in
  ORCA; populated PBE/def2-TZVP, neutral doublet NO, single point, eight processes.
  The scientific fields became visible. Review and submission did not run.
  This uses a deterministic local provider and a separate SQLite AiiDA profile
  containing a synthetic NO workflow. It verifies GUI/tool behavior, not reasoning.

Browser fixtures and screenshots are under ~/opt/assistant-preview/validation.
Those notebooks explicitly substitute a local test provider and are not a live
model demonstration.

## Remaining validation

A live CoPc browser test through the authenticated ChatGPT/Codex provider has not
run. Automatic approval review rejected sending that scientific context without
specific authorization. OpenAI API and Anthropic have mocked protocol coverage
only; no API keys were available for live tests.

Environment: Python 3.12.11, AiiDA 2.9.2, AiiDAlab 26.6.0, ipywidgets 8.1.8.
The installed ORCA distribution declares AiiDAlab >=26.9.0, so pip check reports
that pre-existing mismatch. The adapter imports and tests successfully here;
no platform dependencies or version floors were changed to suppress the mismatch.
