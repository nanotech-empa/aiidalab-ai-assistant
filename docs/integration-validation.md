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

## October 20: stalled reply after device sign-in

The user's first live status question completed two searches and a verdi status
call but never displayed a final answer. Inspection of the preview kernel showed
both the login watcher and the answer worker waiting on the same notification
queue. The login watcher discarded unrelated tool/reply notifications. The
earlier synthetic probe and GUI-only checks had not covered overlapping login.

Authentication completion now has its own event queue. Writes to the app-server
pipe are serialized, login timeout uses an absolute deadline, and service closure
wakes waiters. Existing authentication is reused; the panel prevents another
sign-in when connected and blocks Send during an actual login. User questions
and completed tool evidence are rendered before the final answer.

All 32 core tests pass, including the interleaved authentication/tool/final-answer
regression and connection-state/progress checks. The user's existing preview
widget was replaced in its own kernel with its conversation and model preferences
preserved. It reports signed in and Send enabled; mutation tools remain disabled.
The original question is populated but was not resent: automatic approval review
rejected the live retry's external transfer of AiiDA status context. The user can
retry with Send; a live post-fix answer is not yet verified.

## October 20: openBIS inspection and existing GUI navigation

The user clarified the intended architecture: a Git how-to teaches the assistant
the workflows, live tools inspect the connected openBIS, and creation/export/
upload/import are performed in the existing GUIs. This implementation adds six
read/navigation tools and `knowledge/openbis-workflows.md`. It does not add
assistant write endpoints or claim to prefill those GUIs.

Installed notebook sources:

- openBIS #133: `209a81615f002f72238bd7d2a5c8f7bc44fb5065`,
  `~/apps/aiidalab-openbis` → `~/opt/aiidalab-openbis-assistant`.
- ELN #93: `01e977a67035dd39741b73e3458a919ddfe884fd`,
  `~/apps/aiidalab-eln` → `~/opt/aiidalab-eln-assistant`.
  The connector was installed editable with no dependency replacement.
- Added missing GUI dependencies: cheminfopy 0.9.0, pytojcamp 0.1.0,
  SPIEPy 0.2.1, ipyfilechooser 0.6.0, loguru 0.7.3 and natsort 8.4.0.
  All previously installed distributions were constrained to their existing
  versions during resolution/install.

The openBIS checkout was registered as a notebook application, without invoking
its full pip installer. Its older ASE/scikit-learn/RDKit pins and separate
LangChain chatbot stack were not applied to the shared scientific environment.
Installed EMPA widgets already contain the exact widget ancestor required by
#133. No requirement declarations or support floors were changed. The existing
AiiDAlab 26.6.0 versus ORCA >=26.9.0 mismatch remains; these runtime checks do not
establish full compatibility with the older pins or production readiness.

The configured default is the user-authorized dev205 instance. The credential is
stored only in the standard ELN configuration with mode 0600, not in this
repository or the conversation database. Direct inspection verifies TLS and
uses bounded requests with no authenticated payload/error printing. The
transport rejects writes and destinations outside the configured origin.

Validation:

- 39 core tests pass, including credential/error redaction, request deadlines,
  server-side filters, pagination, complete-inventory ranking, guide pagination
  and navigation without writes.
- Live read-only checks confirmed authentication, object/collection/dataset
  schema retrieval, molecular property queries and recent experiment activity.
  Two Benzene records were returned with formula C6H6 and CAS 71-43-2; neither
  had directly attached datasets. This does not establish available optimized
  geometry or readiness for a Dyson calculation.
- Chromium opened the existing simulation import/export and sample preparation
  notebooks and switched their tabs without errors. No Save, import, export,
  upload or calculation action was clicked. App discovery passes afterward.
- The idle Home assistant preview was updated in its existing kernel, retaining
  its conversation, settings and draft question. Its six openBIS tools are
  available; process controls/submission remain disabled.
- No model prompt containing openBIS records was sent during these checks.
  Actual model selection of these tools remains a manual chat test.

The current implementation returns links to the existing GUI and the tab to
select. Automatic field prefilling, embedded assistant panels in the openBIS
notebooks, and automated molecule-to-ORCA geometry handoff remain future adapters.
The concurrent ORCA development checkout was not edited.
