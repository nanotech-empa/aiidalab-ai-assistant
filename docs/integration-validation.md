# Integration validation — 2026-10-19

This is a chronological record. The final October 20 consolidation section
supersedes the initial preview deployment and AiiDAlab-version mismatch below.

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

## October 20: consolidation into normal Home and ORCA

Carlo explicitly authorized consolidation on this instance's available AiiDAlab
26.6.0. The earlier 26.9 requirement was a support-policy floor, not a demonstrated
API dependency. The ORCA assistant branch now declares 26.6 and documents this
scoped exception, with a CI matrix for 26.6 and 26.9. Only 26.6 was tested locally;
the broader platform support policy is unchanged.

- The shared assistant 0.3 is installed editable from
  `~/opt/aiidalab-ai-assistant`.
- Home is installed from `~/opt/aiidalab-home-assistant` at `61b757a`, based on
  current upstream `629322c`. `~/apps/home` points there. Setuptools' compatible
  editable mode makes this checkout take precedence over the image's original
  noneditable Home package, which is retained for rollback.
- The ORCA assistant commit was rebased onto the completed open-shell/XPS head
  `69cb0f1d447f06d76359227806cbb5738728165f`, producing `e480243`.
  Compatibility metadata and current XPS capabilities are committed as `fa12022`.
  Frontend and backend are installed editable from
  `~/opt/aiidalab-orca-assistant`; `~/apps/orca` points there.
  The backend diff against that scientific head is empty. The canonical
  scientific checkout and its notebook outputs were preserved.
- Installs used `--no-deps --no-build-isolation`. Python 3.12.11, AiiDA 2.9.2,
  AiiDAlab 26.6.0, ipywidgets 8.1.8 and scientific dependencies remain in place.
  `pip check` now passes without the former ORCA/AiiDAlab mismatch.
- Both preview conversations and all 19 events were copied with SQLite's backup
  API into `~/.local/share/aiidalab-assistant/conversations.sqlite` (0600).
  Conversation identifiers, selection, model and thinking settings were retained.
  The preview provider was closed before migration; no turn was interrupted.
- `~/opt/assistant-preview`, `~/opt/assistant-test` and the old standalone 0.2
  app were archived under
  `~/.local/share/aiidalab-consolidation/20261020T082052Z` (0700).
  The old preview session was retired. Normal Home and ORCA URLs now host the
  real integrations; no preview service substitutes their tools.
- Home launcher preferences and existing numbered notebook copies were preserved.
  Reserving those filenames prevents appmode from accidentally attaching a new
  page to an old kernel at the same numbered path after switching checkouts.
  Already open app tabs still need reopening to import the updated modules.

Validation:

- All 39 shared-assistant tests and 26 focused ORCA adapter/interface/cobalt
  protocol tests pass on 26.6. ORCA tests use independent temporary AiiDA profiles
  and assistant state, with the existing interpreter.
- Chromium verified the normal Home and ORCA pages, the same conversation,
  `gpt-6.1-sol` / `high` settings, and authenticated ChatGPT connection. Home
  has the common and six openBIS tools; ORCA additionally has its form adapter
  and reviewed submission tool.
- The completed CoPc geometry loads in ORCA. The XPS and Co 2p tabs render
  alongside the assistant. A read-only continuation check accepts valence
  workflow `13f2c6c4-ad1e-4a88-b32c-ed7921687942` and reference
  `fae9cce7-9f84-469a-8b74-d82ea03a38e5`. No calculation was submitted.
  Browser synchronization waits for the initial status refresh before selecting
  a lazy result tab; otherwise that refresh can replace the tab being clicked.
- openBIS authentication and installed GUI availability pass through the installed
  shared package. No token is included in this record or chat history.
- The live AiiDA configuration checksum, process count and process-state checksum
  are unchanged. One separate `orca-tools@tigu` code registration occurred
  concurrently; it was left in place.

No new provider request containing scientific data was sent during consolidation.
The earlier provider-validation limits still apply. Existing GUIs handle
openBIS writes and spectroscopy settings; this installation does not add missing
field adapters or turn the scientific draft protocols into validated methods.

## October 20: assistant review portal and hidden validation message

A user-triggered ORCA review failed with "event loop is running but no greenback
portal is available." The adapter returned only a generic instruction to inspect
the validation message; its state tool omitted that message. This caused the
assistant to ask the user to copy an error already displayed in its own app.

The notebook already calls `load_profile()` in a separate initialization cell.
The missing context was the assistant's cross-thread GUI dispatch: `call_soon`
ran the review outside an asyncio task, whereas the notebook's portal belongs
to its cell task. The shared panel now schedules an asyncio task on the widget
thread and invokes callbacks through plumpy's public `run_with_portal` bridge
when available. Older plumpy versions retain their existing bridge behavior.
This follows greenback's [task-scoped portal semantics](https://greenback.readthedocs.io/en/latest/reference.html).

The ORCA adapter now returns displayed messages and review readiness with the
current form state, and propagates the actual message when review/submission
fails. Display-only updates are excluded from the draft revision. The shared
instructions require checking available app errors before asking the user to
copy one.

Validation:

- The dispatch regression reproduced the exact portal exception before the fix.
  All 40 core tests now pass.
- All 21 ORCA adapter/interface tests pass, including a worker-initiated review
  that executes the real geometry-import provenance calcfunction in a disposable
  profile. It retains the original file and creates no CalcJob.
- A regression verifies the actual error text reaches both the tool failure and
  the state tool, with HTML removed and unchanged draft revision.
- Ruff and Git whitespace checks pass for the changed shared code.
- The user's idle ORCA panel was updated in its existing kernel. Its molecule,
  settings, draft revision, conversation, model/effort and unsent question were
  preserved. The state tool reads the reported error, and the corrected dispatch
  runs an asynchronous probe successfully in that kernel.
- No live review, simulation submission or model request was triggered by this
  repair. The user can retry the original review in the open tab. The live
  AiiDA configuration checksum is unchanged.

## October 20: new-molecule scope and shared CDXML importer

Carlo clarified that a brand-new molecule can start directly from supplied
SMILES/CDXML/geometry, with historical AiiDA/openBIS discovery skipped. The shared
instructions and `knowledge/application-tools.md` now preserve that source scope,
allow reasoned scientific proposals, and distinguish available local guidance
from a fresh literature search. The embedded chat still has no literature-search
or image-attachment tool, and its adapter does not yet populate SMILES/CDXML
importers directly.

The requested latest CDXML importer was already installed: the clean editable
`~/opt/aiidalab-widgets-empa-orca` checkout matches upstream main at
`bf6b3ee302dc7777e2f14697fa0c8451030f3d24`, verified against GitHub on October 20.
It contains merged CDXML improvements #9, #11 and #12 and the shared cube viewer
#14. No package reinstall or dependency changes were necessary.

Read-only inspection of the user's active ORCA kernel confirms its
`CdxmlUploadWidget` comes from that checkout and includes the steric-relief,
periodic-equivalence and bracket-shift controls. The new source-scope guidance
was loaded into the connected Home and ORCA kernels without modifying their
forms or conversations. Retrieval of the new Git knowledge section, Ruff and
Git whitespace checks pass; no molecule search or calculation was triggered.

## October 20: deploy the CDXML editor as well as the importer

The requested launcher card belongs to Surfaces, whose deployed checkout lacked
the editor. The current canonical editor is in
[Surfaces PR 327](https://github.com/nanotech-empa/aiidalab-empa-surfaces/pull/327),
head `8d9103cbf85bf088346a8f75e4952fc65da0df1a`, still open on October 20.
Its `cdxml_editor.ipynb` was installed byte-for-byte, with its icon and Structure
tools card added to the existing launcher. This is a local deployment of that
component, not a full Surfaces stack update or a new alpha assembly.

The existing Surfaces checkout remains on `release/v2.0.0a3-prep` at `170ae10`;
its local benchmark/search edits are preserved. No dependency metadata or
installed packages changed. The exact widgets-base commit required by the
editor (`f2773b8`) is already installed, and the installed EMPA widgets main
(`bf6b3ee`) contains the editor's pinned importer (`8a85258`). The existing
26.6 deployment exception remains local; upstream's 26.9 policy is unchanged.

A local `assistant.json` declares the editor entry point and capabilities.
The shared guide documents AiiDA-UUID and Extended XYZ handoffs to ORCA and
the absence of an embedded chat in the editor. App navigation now respects
that declaration instead of telling the user to continue a chat that is absent.

Validation on the existing interpreter:

- An isolated-profile test executes the actual notebook, imports benzene,
  cleans its drawing, moves one atom, exports Extended XYZ, and stores the
  reviewed structure with original/reviewed CDXML provenance. ORCA loads that
  UUID with identical coordinates and source-document references; reviewing
  the unchanged geometry reuses the source UUID. No CalcJob is created.
- Chromium finds the card in Home and uploads benzene through the editor's
  real file chooser. Create model renders C6H6 and enables storage. The live
  model is left unsaved; only the test-created browser sessions are closed.
- App discovery and navigation resolve the real editor notebook. The live
  AiiDA configuration checksum remains unchanged; app-root audits retain
  only the pre-existing metadata warnings.
- Both app-navigation regression cases pass: notebooks with an embedded chat
  retain the conversation handoff, while GUI-only notebooks get accurate
  instructions. Ruff and Git whitespace checks pass.

The launcher backup, pre-existing diff, deployment metadata, test script/logs
and browser screenshot are retained under
`~/.local/share/aiidalab-consolidation/cdxml-editor-20261020T131319Z`.
Surfaces deployment files remain local changes; no canonical PR or release
branch was pushed.

## October 20: fresh page chats and local history deletion

The panel previously reopened the shared `active` conversation automatically,
and Continue reopened whichever chat another page had most recently marked active.
Each panel now starts a fresh conversation. A URL or constructor session ID only
preselects a saved conversation; Continue explicitly opens the dropdown selection.
The previous calculation selection is likewise attached only after Continue.

The panel adds Delete this chat and Delete all chats with an inline confirmation.
Deletion removes conversation settings, messages and tool records from the local
SQLite store. Model/provider/effort/endpoint preferences are stored separately
and migrate from the previous active settings. Chat deletion preserves these
preferences and authentication. Empty new-page sessions are hidden from the saved
list except for the current chat.

Deletion is transactional and respects cross-kernel turn locks. Delete all also
checks the older per-conversation locks held by existing notebook kernels.
Deleted sessions reject late appends and pending-action execution; a stale panel
opens a fresh conversation while retaining its unsent question for another Send.
SQLite secure deletion is enabled for the active database. This does not manage
separate backups or provider-side records.

Validation:

- All 48 shared-assistant tests pass, including seven lifecycle/deletion cases.
  These cover explicit continuation, URL suggestions, preference migration,
  cancellation, selective/all deletion, busy-chat protection, stale pages and
  old pending actions. The deletion cases pass after the final lock-order change.
- All six ORCA adapter tests pass in disposable AiiDA/assistant state, including
  the actual provenance review callback. No live calculation is submitted.
- Chromium verifies a new Home page and a real browser reload both start blank.
  The same deployed panel is redirected to disposable history for actual clicks
  on Cancel, Delete this chat and Delete all chats. Model/effort retention and
  history removal pass. User history is not deleted by validation.
- The connected idle Home kernel received the updated storage guards without
  changing its displayed conversation or forms. Reloading loads the new controls.
  Ruff, Git whitespace checks and the app-discovery audit pass; the audit retains
  the previously observed app metadata warnings.

Validation scripts, logs and the UI screenshot are in
`/tmp/assistant-chat-history-validation`. No packages or scientific backends
changed. Image attachments and image-to-structure interpretation remain pending;
the CDXML editor deployment does not implement those chat features.

## October 20: image attachments and molecular-drawing drafts

This update implements the image work left pending above. Home and ORCA share
an anywidget composer supporting drop anywhere in the chat, clipboard image paste,
Browse images, previews and removal. Text paste retains its usual behavior.
Images can be sent alone or with a question. They use native image content in
the selected provider request, retaining the selected model and thinking level.

The composer validates actual PNG/JPEG/WebP bytes, rejects animations and corrupt
files, and limits inputs to four images, 8 MiB each, 16 MiB per message and
20 million pixels per image. Original bytes are stored transactionally in the
private conversation SQLite database, separately from event metadata. Reopening
or handing off a chat rehydrates its images. New chat clears pending attachments;
late uploads are scoped to their composer revision. Delete this/all chats also
removes image data. A database trigger covers deletion from older open kernels
that do not yet know about the image table.

The ORCA adapter adds `orca_import_smiles`. It uses the existing GUI's SMILES
canonicalization and conformer generator, populates the visible structure and
retains its existing SMILES import provenance. It rejects stale revisions and
submitted forms. Scientific generation algorithms and submission rules are
unchanged. The original drawing stays in chat storage; it is not automatically
archived into AiiDA with the interpreted SMILES.

Updated guidance distinguishes an interpreted graph, a generated starting
conformer and a quantum-optimized result. It asks about consequential drawing
ambiguities, explains charge/spin choices, and respects requests to skip
AiiDA/openBIS discovery for brand-new molecules. Home can recommend/open ORCA
with the saved conversation; the user presses Continue there before the adapter
can edit that app's live form. CDXML editing still uses its existing GUI, and no
web-search tool was added.

Validation on Python 3.12.11, AiiDA 2.9.2, AiiDAlab 26.6.0 and ipywidgets 8.1.8:

- All 60 shared-assistant tests pass, including native provider payloads, image
  validation, persistence, follow-up context, deletion and composer lifecycle.
  OpenAI API and Anthropic payload tests use mocked HTTP.
- All eight ORCA adapter tests pass with disposable AiiDA/assistant state.
  Benzene generated from SMILES has the expected formula and linked SMILES
  source after review/storage. Invalid input, stale revisions and submitted
  forms retain their existing structure. No CalcJob is created.
- A live request to the installed ChatGPT/Codex provider with `gpt-6.1-sol`,
  thinking `high`, correctly identifies a synthetic benzene drawing as benzene,
  C6H6 and `c1ccccc1`. Only that public synthetic drawing and its question were
  sent; the registry was empty and no live research/database context was used.
- Chromium verifies Browse, drop onto the question field, clipboard image paste,
  unchanged text paste, removal, New chat, image-only Send, Continue and deletion.
  Its chat test uses disposable history and a synthetic response provider.
  A fresh native ORCA page imports the interpreted benzene SMILES into the
  visible builder without submitting. Test-created sessions are closed.
- Browser testing caught and fixed detached-widget event binding and classic
  notebook CSS overriding the hidden file input. A separate pre-existing Home
  inline-script null `addEventListener` error remains outside this change; the
  image controls and both app checks pass.
- The assistant editable install was refreshed with `--no-deps
  --no-build-isolation`. Its new anywidget and Pillow declarations use already
  installed versions 0.9.13 and 12.1.1; no scientific dependencies were changed.
  The JavaScript resource is packaged, `pip check` passes, and app-root audits
  retain only the previous app metadata warnings. The user-approved local
  AiiDAlab 26.6 exception remains in force.

Protocol references checked against the installed app-server schema and official
documentation: [OpenAI image inputs](https://developers.openai.com/api/docs/guides/images-vision),
[app-server](https://learn.chatgpt.com/docs/app-server),
[Anthropic vision](https://platform.claude.com/docs/en/build-with-claude/vision),
and [anywidget](https://anywidget.dev/en/getting-started/).
Validation scripts, screenshots and logs are in
`/tmp/assistant-image-validation`. Reload Home/ORCA to create a panel with the
new controls.

## October 21: CSCS provider and shared Git context

The shared panel now offers CSCS Inference at
`https://api.inference.cscs.ch/v1`. Its dedicated adapter uses Bearer
authentication, the authenticated model catalog and native Chat Completions
requests. Text/image content, JSON tool definitions, tool results and reasoning
needed within a tool turn are handled without replacing the application service
or its validation/action-review registry. Images and user-selected models are
never silently replaced. Truncated responses do not execute their tool calls.

The provider receives the same live app context, selection and conversation
history as the existing providers. Default local retrieval now includes both
skills' `references` directories as well as `memory/topics` from the agent
repository (`~/opt/aiida-aiidalab-dev`, inspected at `835e824`). Common words are
excluded from retrieval scoring, headings/filenames are weighted, and a single
source can supply at most two of five bounded excerpts. Updated checkout files
are read on the next turn. Neither Git pulls nor skill scripts are executed.
Each answer records and displays the selected source filenames/content hashes.
The current source-scope, scientific-validation and action-review rules continue
to take precedence over historical guidance.

Capability hints are based on the CSCS documentation checked October 21, 2026.
Gemma 4 31B offers default/on/off thinking; explicit on/off uses vLLM's documented
`chat_template_kwargs.enable_thinking` field. Other models retain their server
default until their configurable controls are established. CSCS's Apertus
thinking variants receive context without tool definitions and are labelled
chat-only. Known text-only models reject image conversations before transmission.
The actual models available to a key always come from `/models`.

CSCS response usage is accumulated over tool steps, saved with the answer/error
and shown per answer and per conversation, in tokens and M tokens. Reasoning
subcounts are not added on top of output totals. Missing usage is not estimated,
partial reporting is labelled, and successful response usage is retained if a
later request fails. No credential is saved in conversation settings, history
or guidance. API keys must be entered again in new page kernels.

Validation in the existing Python 3.12.11/AiiDA 2.9.2/AiiDAlab 26.6.0 environment:

- All 76 assistant tests pass. New tests cover authentication/catalog access,
  native image payloads, default/on/off thinking, tool loops and argument-error
  recovery, preserved action review, model mismatch/truncation guards, chat-only
  models, cancellation, missing/partial usage and HTTP errors without key leaks.
- A service test reads a synthetic reference from the default agent-repository
  layout, verifies that the current form and reference reach the CSCS system
  message, modifies the reference, then verifies the next turn gets its updated
  text/hash. Usage and source records survive reopening the local history.
- All eight ORCA adapter tests pass with disposable AiiDA and assistant state.
  Existing scientific backends and dependency declarations are unchanged.
- Chromium opens the deployed Home and ORCA pages, redirects only test-created
  panels to disposable history, selects CSCS and uses the real HTTP adapter
  against a local Chat Completions simulator with a synthetic key. Catalog
  refresh, Gemma thinking selection, image upload, context transmission, tool
  calls and visible token totals pass. The actual ORCA builder creates C6H6 and
  the adapter enables optimization through the existing form. No live
  calculation is reviewed/stored or submitted. All test-created sessions close.
  The simulator's token counts are test fixtures, not measured model usage.
- Focused Ruff/Git whitespace checks and `pip check` pass. App-root audits retain
  the existing app metadata warnings. The editable install imports the new
  provider directly; no dependency installation or platform upgrade was needed.

The CSCS key has not yet been supplied. Authenticated CSCS inference, the
deployment's acceptance of the Gemma thinking switch, tool-parser behavior and
scientific answer quality remain unverified. Protocol compatibility and local
integration are implemented and tested; this is not a claim of live CSCS success.

Validation scripts, logs and screenshots are under
`/tmp/cscs-assistant-validation`. Reload Home/ORCA, select CSCS Inference, enter
the key in Connection and press Refresh models when it becomes available.
References: [CSCS API](https://docs.cscs.ch/services/inference/api/) and
[vLLM protocol](https://docs.vllm.ai/en/v0.23.0/api/vllm/entrypoints/openai/chat_completion/protocol/).

## October 21: live CSCS checks and malformed Gemma tool replies

The first user image request returned `list_apps{}<tool_call|>` as ordinary
assistant content, with no tool event. The prior adapter incorrectly displayed
this as a completed answer. The shared Git instructions now explicitly require
structured tool calls, followed by an ordinary-language explanation of evidence,
completed changes and remaining work. This contract is identical for all providers.

The CSCS adapter detects leaked Gemma wire markers and requests a corrected
structured response once per turn. It does not parse answer text into executable
calls. Model, thinking, images, guidance and available tools stay the same; native
calls still pass through schema validation and the action-review registry. A
second malformed reply produces an explicit error. Wrong-model and truncated
responses fail before recovery. Correction usage is included in the totals.

Validation in the existing environment:

- All 84 assistant tests pass. Added regression cases cover the exact observed
  reply, the full Gemma marker form, bounded recovery, unchanged thinking/model,
  usage, preserved action review, cancellation, and rejection of incomplete or
  wrong-model responses before retry. Focused Ruff and whitespace checks pass.
- Live CSCS Gemma text-tool probes accept default, on and off thinking; synthetic
  benzene image/tool probes accept default and on. These small probes return
  normal structured `list_apps` calls. No credential was printed or saved.
- Replaying the observed malformed answer followed by the correction instruction
  causes live Gemma to issue a valid call, consume the diagnostic registry's
  synthetic result, and answer normally: two requests, 2,435 reported tokens.
- Full-context Gemma checks remain unreliable. With the shared Git instructions,
  complete Home tool definitions and a synthetic benzene drawing, independent
  bounded probes produced malformed/irrelevant calls, repetitive or unrelated
  text, and output-limit failures. On/off thinking and deterministic sampling
  did not establish a reliable full workflow. No arbitrary text was executed.
- In the same read-only full-context image scenario, live Kimi K2.7-Code calls
  the real `list_apps` handler and recommends installed ORCA for benzene with
  SMILES `c1ccccc1`. It completes in two requests using 12,793 reported tokens.
  Only app discovery was allowed in this diagnostic registry; other handlers
  were blocked. No form changes or submissions ran. This is a narrow validation,
  not evidence of general scientific accuracy or successful geometry setup.
- The tested provider and shared prompt were loaded into the existing idle Home
  panel, preserving its key, selected Gemma model, thinking setting, draft and
  conversation. Fresh Home/ORCA pages import the same editable package. No
  Jupyter restart, package change, database search or calculation action occurred.

The live checks supersede the earlier statement that no CSCS key was available.
They establish the API connection and basic tool protocol, while exposing a
Gemma quality/reliability limitation that shared guidance alone cannot resolve.
Diagnostic scripts and non-secret summaries are in `/tmp/cscs-gemma-fix`.
The wire markers are documented in
[Google's Gemma function-calling guide](https://ai.google.dev/gemma/docs/capabilities/text/function-calling-gemma4).

## October 21: request visibility, shared connections and openBIS record links

The user's apparently idle Kimi request completed three requests: app discovery,
an ORCA handoff link, and a normal answer. It used 19,752 reported tokens. This
was not a running geometry optimization: Home routed the saved conversation to
ORCA. The screenshot captured the waiting period without a prominent activity
indicator. The old per-panel credential policy then required re-entering the API
key in the destination kernel.

API connections now persist separately from conversation history in
`connections/credentials.sqlite` within the assistant state directory. The file
is created with mode 0600 in a 0700 directory. This is a private local store, not
encryption at rest. Keys are scoped to the provider and exact API base address;
switching addresses clears unsaved input. Using a new key saves it and clears the
password widget. New pages and app handoffs reuse the stored connection without
echoing its key into widget state. Forget connection removes it for future
requests in every updated kernel. Existing requests may finish. Deleting chats
preserves connections; the existing prohibition on credential fields in
conversation settings remains in force.

Activity now appears above the composer, with a spinner, elapsed time and CSCS
request number. Following the latest messages scrolls new content into view;
reading older messages preserves the scroll position and reveals a Latest
messages button. Stop acknowledges the request while the current operation
returns. Timers and DOM observers are disposed with the widget.

openBIS tools already returned record URLs, but a model omitted them from its
prose. The panel now renders those returned HTTPS links beneath the answer (or
while awaiting it), labelled with the record name and permID. Shared guidance
also requires record links. This uses the existing URL builder, with no change to
openBIS query or write behavior; old conversations gain links when rerendered.

Validation:

- All 88 assistant tests pass. New coverage checks independent-process key
  retrieval, file permissions, exact provider/endpoint boundaries, cross-panel
  forgetting, absence of keys in conversation storage, and visible openBIS links
  when the model omits them. Focused Ruff and whitespace checks pass.
- Chromium opens real Home and ORCA app pages using disposable conversation and
  credential stores plus a local API simulator. It verifies saving/clearing the
  password input, cross-kernel Continue and a request in ORCA without re-entry,
  forgetting in ORCA invalidating Home, and no calculation submission.
- A delayed provider response verifies the visible spinner and elapsed counter,
  disabled Send, preserved reading position, Latest messages button, and scrolling
  to the completed reply. The idle indicator is intentionally hidden. The initial
  test locators were corrected for that behavior and the Refresh models icon.
- The existing idle user Home and ORCA panels were upgraded in place. Their
  current CSCS key was saved privately without being printed or sent in a new
  request. Both now report Connection · saved and show returned openBIS record
  links; their model, conversation, draft input and scientific forms were retained.
  No Jupyter restart or dependency changes were needed.

Browser scripts, synthetic test state and screenshots are under
`/tmp/cscs-request-stall`. These checks validate the UI and credential lifecycle;
they do not add a claim of live geometry optimization or simulation submission.

## October 21: openBIS links incorrectly reported missing records

The eight records in the user's screenshot all exist on the configured dev205
instance, verified individually by their permIDs through the guarded read-only
connector. Two are named Benzene; the other six are derivatives returned by a
substring name search. Names alone do not establish chemical identity.

The assistant's URL builder used form encoding: spaces in JSON became `+`.
The deployed ELN-LIMS `Util.queryString` preserves raw parameter values and
`MainController._changeViewNext` uses `JSON.parse(decodeURIComponent(arg))`.
That decoder leaves `+` untouched. Parsing failed and the sample route searched
for the entire encoded JSON string as an ID, triggering its missing-item alert.
The previous Python test used `parse_qs`, whose plus decoding concealed the bug.

New links use compact JSON and percent encoding. Displaying saved tool results
or Markdown replies repairs old links only when their known ELN-LIMS route has
JSON that fails percent decoding but succeeds with form decoding. This preserves
the original server, record, unrelated parameters and conversation evidence;
already valid links remain unchanged. Shared guidance now explicitly separates
exact name matches from derivatives returned by substring searches.

Validation:

- 41 focused openBIS, chat-history and assistant tests pass. Regression coverage
  follows the frontend decoder for object, dataset and collection links, checks
  special characters, and verifies repaired saved-chat rendering without changing
  stored events. Focused Ruff and whitespace checks pass.
- Chromium executes the actual query reader, argument decoder and sample-route
  branch downloaded from the deployed public JavaScript. The read facade is
  replaced with a capture function: all eight old URLs pass an incorrect ID,
  while all corrected/repaired URLs pass the exact API-verified permID. This
  checks navigation logic without performing an authenticated browser login.
- Both idle user Home and ORCA panels were refreshed in place and now display
  eight correctly encoded links each. Conversations, model settings and draft
  input were preserved. No provider requests, calculation actions, openBIS
  writes, dependency changes or server restarts were needed.

Sanitized record evidence and the browser-route reproduction are under
`/tmp/openbis-record-link-fix`.

## October 21: distinguish ideal concepts from physical materials

The user clarified that simulation input must resolve the ideal molecular or
crystal concept, while experimental questions may concern a physical substance
or crystal linked to that concept. The live schema confirms `MOLECULE` metadata
`type=material_concept`, `CRYSTAL_CONCEPT` metadata `type=slab_concept`, and the
separate `SUBSTANCE` and `CRYSTAL` types. The installed schema documentation
defines molecular parents for substances and a crystal-concept parent for a
physical crystal. Actual record links still need inspection.

The two Benzene entries from the earlier screenshot are `MOLECULE` records in
`/LAB205_MATERIALS/RAW_MATERIALS/CHEMICAL_COLLECTION`, with physical `SUBSTANCE`
children. Read-only lookup verified both directions:

- `SUBS3651` → `MOLE3385` (`20260806121537037-7546`).
- `SUBS3563` → `MOLE3297` (`20260806121537037-7458`).

Their returned properties contain no SMILES, and dataset queries returned zero
linked datasets. This does not establish the absence of all possible legacy
attachments. A name search for `*benzene*` in the app's precursor and product
concept collections returned no matches at inspection time; that limited query
is not evidence that no benzene representation exists elsewhere.

The shared prompt and packaged Git how-to now explain concept → physical material
and concept → atomistic model roles. Simulation queries should resolve the
concept and available representation before using a geometry; experimental
answers should include the relevant physical material and its actual concept
parent(s). Missing/ambiguous links and representations must be reported rather
than inferred from names or formulas. The instructions apply alongside explicit
user requests to skip database searches. Record links display the returned type.

The search tool now accepts full object identifiers as well as permIDs. This is
needed because pyBIS returns `parents`/`children` as full identifiers, while the
old tool always treated its `identifier` argument as a permID. No relationship
or scientific data is changed.

Validation: 37 focused openBIS, assistant and context tests pass, including
physical-to-concept lookup and typed link rendering; focused Ruff and whitespace
checks pass. The exact live parent lookups above succeed with the updated tool.
Both idle user panels received the shared instructions and refreshed openBIS
tool definitions while preserving conversation history, settings and drafts.
No model requests, scientific submissions, openBIS writes or restarts ran.

## October 21: memory correction permission check in notebook kernels

Preparing the user's correction failed before calling Kimi with a JSON parsing
error reported as a GitHub authentication failure. Authentication and repository
permissions were valid. The notebook kernels inherited `CLICOLOR_FORCE=1` and
`FORCE_COLOR=1`; `gh repo view --json` therefore included ANSI colour sequences
even though stdout was captured. The same command outside the kernels returned
plain JSON and succeeded. Removing ANSI sequences from the captured diagnostic
output confirmed the expected repository and permission, and a subprocess-local
no-colour environment made the original JSON query parse correctly.

The feedback subprocess runner now sets `NO_COLOR=1`, disables forced colour and
removes `GH_FORCE_TTY` only in its child environment. It leaves the notebook
environment and authentication intact. Permission responses are checked for the
expected repository and JSON shape, and malformed output has a specific message
instead of being mislabeled as failed authentication.

Correction and evidence inputs now use the panel width. Preparation progress
and failures appear in the correction form; retrying clears an obsolete preview
and disables publication until a new proposal succeeds. Input text is retained.

Validation:

- Ten focused feedback/context tests pass, including the observed forced-colour
  environment, permission boundaries, selected Kimi/default-thinking forwarding,
  preview-only preparation, failure messages and invalidation of an old draft.
  The provider in these tests is simulated; no live model response is claimed.
- The updated permission check succeeds in worker threads in both existing user
  notebook kernels with `ADMIN` access. Their environment remains unchanged.
- The open ORCA correction form was rebuilt with both entered texts preserved.
  Home and ORCA retain their model settings, conversation and draft input.
- Focused Ruff and whitespace checks pass. No GitHub writes, provider requests,
  calculation actions, credential changes or server restarts were performed.

The user will retry preparation from the GUI and review the generated proposal
before choosing whether to publish its draft PR.
