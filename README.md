# AiiDAlab assistant

AI Assistant opens from the standard AiiDAlab Home and shares its conversation panel with scientific apps. Version 0.3 replaces the
support-only prototype with application tools, persistent conversations, and
selectable providers, models, and thinking levels. AI Assistant, Surfaces, Nanoribbons, ORCA, PythTB, Model Hamiltonians, QE postprocessing
(BandUPpy) and the laboratory openBIS app share the panel. Each scientific page
registers its own controls.

## Implemented behavior

- Choose ChatGPT/Codex, OpenAI API, Anthropic API, or CSCS Inference, a model,
  and an available thinking setting.
  Choices follow the conversation between apps. New chats inherit the choices,
  and each answer records its model and requested effort.
- Each page load or reload starts an empty chat. Select a saved conversation and
  press **Continue** to reopen it. App handoff links preselect their conversation
  but also require Continue; opening a page does not restore its old chat or
  calculation selection automatically.
- **Verbose** is off on each page load. Enable it to show tool traces, Git guidance
  sources, and per-answer model/thinking/token details. The toggle also applies to
  saved conversations; it changes only the display, without deleting evidence or
  making another model request. Replies, errors, result links and action controls
  remain visible in the compact view.
- **Delete this chat** removes the selected conversation; **Delete all chats**
  removes the history shared by AI Assistant and the scientific apps in this instance.
  Each button asks for confirmation. Provider/model/thinking preferences and
  sign-in are retained. Empty page-load chats do not clutter the saved list.
- Drop or paste images anywhere inside the chat, or use **Browse images**.
  Preview/remove attachments before Send. PNG, JPEG and WebP still images are
  supported: up to four per message, 8 MiB each, 16 MiB combined and 20 million
  pixels per image. Images are sent to the selected provider/model with the
  question; a model with image support is required. No silent fallback is used.
- Find calculations by label, description or state; inspect reports and status
  with verdi; discover installed apps from their declared capabilities.
- Inspect the configured openBIS schema, records and recent recorded activity.
  Returned record URLs are shown as **Open in openBIS** links even if the model
  omits links from its answer.
  Read the [workflow how-to](aiidalab_ai_assistant/knowledge/openbis-workflows.md)
  and open the existing sample, experiment and simulation GUIs for changes.
  These routes do not yet prefill fields or execute imports/uploads.
- Follow an app link and press Continue to attach its conversation and calculation.
  Conversations survive kernel restarts; one turn runs per conversation at a time.
- In ORCA, load a stored geometry or generate a starting conformer from SMILES
  using the existing GUI builder, populate scientific and resource fields,
  validate through the existing app, undo an edit, and prepare a review.
  Revision checks protect newer manual edits. Submitted inputs require Edit a copy.
- Submission and process play/pause/kill display an action button with the proposed
  arguments. Only that button can execute the proposal, once.
- Retrieve matching local Git memory and operating guidance. The memory correction
  form uses the selected model/effort, previews a diff, and opens a draft PR only
  when clicked.

## User feedback

Choose **Give app feedback** in the standalone assistant or in an embedded panel.
Select the affected app. Under **Issue type**, choose **Bug report**, **Feature request**
or **Suggestion**, then enter a title and description. If an app crashes before
its panel opens, use AI Assistant from Home, where **Give app feedback** opens
the form directly. You can also ask the chat, for
example, “Suggest CSV export for the spectrum viewer in Surfaces.” The
assistant opens the same form with a draft that you can edit.

Review the destination and wording. **Review and submit on GitHub** opens the
issue in your browser. To publish from the panel, choose **Use notebook GitHub
login**, then **Publish as** the displayed account. The submitted content
consists of the reviewed title (with the feedback type) and description.
The manual form also works without signing in to an AI provider.

## Shared assistant behavior

All providers receive the same versioned [interaction instructions](aiidalab_ai_assistant/prompts.py),
app state, tool schemas and relevant Git guidance. Tools are invoked through the
provider's structured API. The final answer explains what was found or changed,
gives evidence or an app link, and distinguishes completed work, drafts and
actions awaiting review. Printing a function name is not an executed operation.
Provider adapters handle the wire protocol; domain guides do not need a different
command language for each model. A common contract cannot guarantee equal model
quality, so live tool results and app validation remain authoritative.

## CSCS Inference

Select **CSCS Inference**, expand **Connection**, enter the key in the password
field and press **Refresh models**. The default API URL is
`https://api.inference.cscs.ch/v1`. The model list comes from the authenticated
`/models` endpoint; documented model names are never presented as proof of account
access. Gemma 4 31B is preselected if listed, then Kimi K2.7-Code, otherwise the
first returned model. You can select another model or enter its exact ID.

CSCS uses its native `/chat/completions` interface, including image content,
function calls and tool results. It receives the same current form state,
conversation selection, history, application tools and relevant Git guidance as
the other providers. The existing tool registry still validates arguments and
requires review for submission/process controls. The adapter never switches to
another model/provider or silently removes an image.

Capabilities are documented hints checked on October 21, 2026. Gemma exposes
**Provider default**, **Thinking on** and **Thinking off**, using vLLM's
`chat_template_kwargs.enable_thinking`; all three were accepted in authenticated
CSCS probes on that date. Simple image/tool calls work, but full-context molecular
requests also produced malformed calls, unrelated content and truncated output.
This is not a guarantee of scientific or agent reliability. Other models use
their server default until a supported control is established. Apertus thinking
variants are marked **Chat only** and receive context but no tools, following
CSCS's documented restriction. Known text-only models reject image conversations
locally; choose an image-capable model to continue them. Unknown models can be
tried explicitly and server errors are shown without automatic fallback.

In a live read-only comparison, Kimi K2.7-Code used the same full guidance and
tool catalog, identified the synthetic benzene drawing correctly, called
`list_apps`, and recommended the installed ORCA app. This validates that narrow
inspection/recommendation workflow, not calculation setup or broader accuracy.

If a reply leaks Gemma tool-call markers into plain text, the adapter requests a
corrected structured response once per turn, with the same model, thinking setting,
images, context and tools. Text is never interpreted as executable code. The
corrected call goes through normal schema validation and action review. A second
malformed reply produces an explicit error, retaining known token usage. Truncated
and wrong-model responses fail before repair or execution. Correction requests
are included in the usage totals.

With **Verbose** enabled, each answer displays the provider-reported input, output
and total token usage,
summed across its tool requests, plus recorded conversation usage in tokens and
M tokens. Missing counters are not replaced with estimates; partial reporting
is labelled. Known usage before a later transport error is retained. Reasoning
tokens already included in output totals are not added again. These are usage
counts, not price estimates; CSCS currently does not distinguish cached and
uncached input pricing. Older conversations/providers without saved counters
are excluded from recorded totals.

Using a key saves the connection privately for this AiiDAlab instance. AI Assistant and
ORCA reuse it automatically, including after reload. Keys are scoped to the exact
provider and API base address, stored outside chat history in a separate local
credential database (file mode 0600, directory 0700). The password input is cleared
after saving; **Connection · saved** indicates availability, not a new server
authentication check. **Forget connection** removes that saved key for future
requests in all apps; an already-running request may finish. Deleting chats does
not delete connections.
The assistant discovers installed app guides and reads relevant site guidance on each turn. Enable **Verbose**, then expand
**Git guidance used** below an answer to see its source filenames and content hashes.

References: [CSCS API and capabilities](https://docs.cscs.ch/services/inference/api/),
[vLLM request protocol](https://docs.vllm.ai/en/v0.23.0/api/vllm/entrypoints/openai/chat_completion/protocol/).
Local protocol/browser tests and the limits of authenticated CSCS checks are
recorded in [integration validation](docs/integration-validation.md).

## User skills

Open **Settings → Skills** in AI Assistant, or **Skills** in an embedded chat. On first use the panel proposes
packages for the apps, profile and workflow guides the installation provides.
**Check skills update** rescans the apps and checks source revisions. Select
entries under **To install** or **To update**, review the listed dependencies and
choose **Apply selected skills**. The installed list shows the source repository,
commit, directory and Git tree for every package. A failed check displays an
error and the previous installation remains usable.

For one question, **For this turn** accepts multiple skills. The assistant can
also discover and read relevant skills and their references during the turn.
Missing Qiskit guidance can be offered individually. Scripts shipped in a
package are retained as source files. The assistant's executable actions still
come from the active app and its tools. Continuing the same conversation in
another app retains the result UUID, ELN instance, selected experiment permID and
reviewed form revision. The native review can open before an experiment is
selected. Its type-specific links follow the scientific result and stored provenance.

The starter catalog is pinned to EMPA main at
`5d2579f3a3eef0ab6a64940b8c27bbde3655034c`. An update check reads main. Qiskit packages resolve to the specific
upstream commit selected by that catalog. For a site-managed installation,
set `AIIDALAB_ASSISTANT_EMPA_SKILLS_REPO` and
`AIIDALAB_ASSISTANT_QISKIT_SKILLS_REPO` to trusted local Git mirrors that
contain those commits. Optionally set `AIIDALAB_ASSISTANT_SKILLS_REF` to the
approved catalog ref. Otherwise Git uses the user's normal repository access.
For restricted catalog sources, configure a site mirror or Git read access. The assistant never requests repository
credentials in chat. Per-user installations are stored under the conversation
store's `user-skills/` directory, shared across that user's panels.

## Providers and thinking

ChatGPT/Codex uses the installed codex app-server and existing account login, with
device sign-in in Connection. Its model catalog supplies supported reasoning
levels. There is no silent model fallback. Application turns use the registered
app tools and no Codex execution environment.

An existing ChatGPT login is reused automatically. Connection shows "signed in"
and disables the sign-in button when connected; API URL/key fields are shown only
for API providers. During a turn, the question and completed tool evidence appear
immediately, even while the final answer is still being prepared.
If the selected ChatGPT model is at capacity, the chat shows the retry delay
when the provider supplies one, even with **Verbose** off. You can wait for
the automatic retry or press **Stop**, choose another model, and resend.

OpenAI uses the Responses API. Its model catalog does not advertise per-model
effort support, so explicit effort choices are offered and unsupported choices
produce an error. Anthropic uses the Messages API, reads effort capabilities
from its catalog, and uses adaptive thinking with an explicit effort.
Provider default leaves reasoning parameters unset. Refresh models reloads the
catalog.

API keys are saved in `connections/credentials.sqlite` under the assistant state
directory, separate from the conversation database. File permissions protect the
store; it is not encrypted at rest. Switching providers or API addresses clears
unsaved input and only reuses a saved key matching that exact connection. Other
kernels read the store again for each request, so forgetting a connection applies
across pages. Codex manages its own login.
ChatGPT login and API keys are separate connection options.

Request activity appears immediately below the conversation, above the composer,
with a spinner and elapsed time. CSCS also shows the current request number.
Replies follow into view while reading the latest messages. If you scroll back,
the chat preserves that position and offers **Latest messages** instead.

## Install and embed

In the terminal of a standard AiiDAlab instance, install the app with the notebook’s existing Python (Python 3.12+, AiiDA 2.9.4+). Install the public release candidate with:

```bash
aiidalab install 'aiidalab-ai-assistant@git+https://github.com/nanotech-empa/aiidalab-ai-assistant.git@v0.4.0'
```

Refresh the standard Home and choose **AI Assistant → Open AI Assistant**. **Chat** opens first. Use **Settings** for sign-in, provider, model, thinking level and skill installation or updates. Select installed skills for a message under **Chat → Skills for this turn**.

### Provider setup on a fresh instance

- **ChatGPT / Codex** requires the official Codex CLI in the AiiDAlab
  container and the receiving user's own ChatGPT login. Install the CLI for the
  container platform. The EMPA bootstrap offers `--with-codex` to install it
  in `~/.local/bin`. `find_codex()` searches the kernel's `PATH`, that per-user
  directory and the CLI bundled with the OpenAI VS Code extension.
  In the assistant, select **ChatGPT / Codex**, expand **Connection**, and click
  **Sign in with ChatGPT** to complete the device sign-in on that instance.
- **OpenAI API**, **Anthropic API**, and **CSCS Inference** connect directly to
  their respective APIs. Select the provider and enter its own **API key** in
  **Connection**, then click **Refresh models**.

A fresh chat opens **Connection** on an API provider when the CLI is absent.
Saved provider choices are preserved. A saved ChatGPT / Codex connection with
a missing CLI shows the installation and API-provider options.

After installing the Python package, run this check from the AiiDAlab environment
that runs the notebook when using ChatGPT / Codex. It checks the actual resolver
and the transport used by the assistant.

```python
import subprocess

from aiidalab_ai_assistant.codex_client import find_codex

cli = find_codex()
print(cli)
subprocess.run([cli, "--version"], check=True, timeout=10)
subprocess.run(
    [cli, "app-server", "--stdio", "--help"],
    check=True,
    stdout=subprocess.DEVNULL,
    timeout=10,
)
```

For Linux ARM64, the verified release is
[`0.171.0-alpha.13`](https://github.com/openai/codex/releases/tag/rust-v0.171.0-alpha.13).
The official asset is `codex-aarch64-unknown-linux-musl.tar.gz`, with archive
SHA-256 `6a1c5450cda493f3d316e7ffa6de98d24e9f03992efa6fd8884c057c0b13a4f0`.

### Embedding

Home loads the lightweight card in `start.py`; `start.ipynb` runs the standalone panel in its own kernel. Apps can embed the panel:

```python
from aiidalab_ai_assistant import AssistantPanel

panel = AssistantPanel(standalone=True)  # Chat and Settings
# Scientific apps supply an adapter:
panel = AssistantPanel(adapter=my_adapter)
```

SupportAssistantApp remains an alias. Scientific apps can import the panel optionally. Reopen their notebooks after installation.

An adapter provides app_id, context() and register(registry). The panel assigns
its dispatch function so provider worker threads can read/change widgets on the
notebook event loop. JSON Schema describes tool arguments. Return plain data and
pass UUIDs between operations; do not retain ORM objects. Adapters should reuse
existing validators and submission services and reject stale form revisions.

Each app can declare assistant.json:

```json
{
  "schema_version": 1,
  "title": "My scientific app",
  "notebook": "start.ipynb",
  "capabilities": ["Capabilities actually implemented by this version"]
}
```

The manifest describes the app; it does not import or execute adapter code.
Unintegrated apps can be discovered from setup.cfg but need a declared notebook
for conversation links and an adapter to populate their forms.

The optional openBIS tools use pyBIS from the existing openBIS installation and
the default connection in `~/.aiidalab/aiidalab-eln-config.json`. Keep that file
private (0600). Tokens are not tool arguments, model context or conversation
metadata. The inspection transport verifies TLS, bounds request duration and
suppresses authenticated server errors. The app is expected at
`~/apps/aiidalab-openbis`; navigation uses the existing AiiDAlab notebook routes.
Its full installer includes older dependency pins and a standalone chatbot:
inspect the environment before installing, rather than replacing working
scientific libraries to obtain the shared assistant.

## State and Git knowledge

| Setting | Purpose | Default |
| --- | --- | --- |
| AIIDALAB_ASSISTANT_STATE | Private SQLite history and turn locks | ~/.local/share/aiidalab-assistant |
| AIIDALAB_ASSISTANT_APPS | App discovery root | AiiDAlab's configured apps directory |
| AIIDALAB_ASSISTANT_MEMORY | Colon-separated Markdown directories | Explicitly configured site guidance plus bundled guidance |

Chat messages, original image attachments, tool records and conversation settings are stored in
`conversations.sqlite` under the state directory. Deletion removes those records
from the local store; it does not delete AiiDA calculations or openBIS records.
Images remain available when continuing the chat in another app. The last 50
events, including their attachments, supply model context; image data in that
context is limited to 32 MiB per request. Start a new chat if that limit is reached.
An answering chat cannot be deleted until its current operation finishes. A stale
page cannot execute pending actions or append responses to a deleted conversation.

Matching knowledge sections are read on each turn with a content hash identifying
their source. Configure directories from a Git checkout, including skill
directories when appropriate. This retrieves text; it does not execute arbitrary
skill scripts. The installed app tools determine what the assistant can do.
Memory repositories are not automatically pulled or committed.

Default retrieval uses `memory/topics` and `references` from both
`aiida-aiidalab-dev` and `aiidalab-user-support` in that checkout, plus the shared
assistant's bundled guidance. It ignores common conversational words, weights
headings/filenames, and selects at most two sections per source so a long memory
file cannot fill the entire context. Up to five excerpts (4,000 characters each,
18,000 overall) are supplied. Retrieved historical facts still require live
verification; they do not override the user's scope or the assistant's tools.

Each kernel owns its provider connection and live widgets. SQLite shares history,
selections and preferences; filesystem locks serialize turns. This first version
is not a background assistant server. Events are retained locally; the last 50
events are supplied as conversation context, without automatic summarization.

## Scope and superseded prototype assumptions

Fixed-model, ephemeral-chat, two-command and support-only assumptions no longer
apply. Current tool coverage is explicit:

- A molecular drawing can be interpreted by the selected vision model, then
  passed to `orca_import_smiles` in ORCA. Uncertain bonds, labels, charges or
  stereochemistry require clarification before building. The resulting
  conformer is a draft for inspection, not a quantum-optimized geometry.
  The existing ORCA import workflow records the interpreted SMILES as its source
  when storing the reviewed structure; the original drawing remains in chat
  storage and is not automatically archived with the AiiDA structure.
- Saying a molecule is brand new or asking to skip AiiDA/openBIS searches limits
  historical discovery accordingly. The assistant can still inspect the form,
  available apps and execution codes. Method/spin suggestions should explain
  their scientific basis; the embedded assistant has no web-search tool yet.
- run_verdi supports the inspection commands in READ_COMMANDS, with bounded
  output and timeouts. Process controls use a separate reviewed tool. Arbitrary
  Python/shell execution and arbitrary verdi mutations are not exposed.
- Reports/status are collected on demand. There is no background monitoring,
  scheduler connection or automatic recovery. A pause's cause can only be
  explained when the available evidence establishes it.
- ORCA supports scalar science settings and resource fields. Advanced constraints,
  storage policies and analysis editors still need dedicated tools. The deployed
  integration includes the current open-shell/XPS scientific backend; spectroscopy
  settings remain available through its existing GUI.
- Surfaces and Nanoribbons expose declared scientific/resource/editor sections,
  standard/CDXML/AiiDA geometry import and reviewed submission buttons. Model
  Hamiltonians additionally exposes graph text application, chain/graph transfer,
  DMRG controls and reviewed local solving. Current field labels/options and the
  app-owned guides drive form filling; adapters do not evaluate arbitrary Python
  or expose notebook globals. New or unsupported controls still need a host binding.

## Verification

Run `python -m pytest -q tests` here. Provider protocol tests use mocked HTTP.
ORCA adapter tests live with the ORCA integration and use disposable profiles.
See [the validation record](docs/integration-validation.md) for integration checks
and remaining live-provider validation.

For an installation check, reload the standard Home and open **AI Assistant**.
Start a new conversation, then follow an ORCA link and press **Continue** in
its embedded chat. Both notebooks should show the same conversation.

### Application-owned workflow guides

An app can register an `aiidalab_assistant.workflow_guides` Python entry point
named with its app ID. Its zero-argument callable returns a list of plain objects
with `id`, `title`, `source`, `text` and a list of keyword `topics`. Keep the
Markdown resource in the app package, include it in the wheel, and read it afresh
in that callable. No ORM nodes or long-lived application state may be returned.

The shared service supplies the full guide to every provider when the app is
active/selected or a topic matches, and always supplies the available catalog.
Its instructions require consultation before specialized workflow advice.
`read_workflow_guide(guide_id)` reopens the current content without an action.
Assistant events record the consulted guide ID and SHA-256 in `knowledge_sources`;
tool consultations retain the content and hash in the existing tool audit.
A relevant registered guide that fails to load stops the answer with an error.
Guides do not grant permissions or bypass existing app/action/revision checks.
After installing new entry-point metadata, reopen existing notebook chats.

## Licence and software credit

This project is authored by **Carlo Antonio Pignedoli** and **Fabio Lopes**.
It is distributed under the [MIT licence](LICENSE), with copyright
**2026 nanotech-empa**. Retain the applicable copyright and permission notices
when copying or distributing copies or substantial portions of this software.
Dependencies and separately licensed components retain their own licences,
credits and notices.

Please credit [AiiDAlab AI Assistant](https://github.com/nanotech-empa/aiidalab-ai-assistant),
its authors and its [contributors](https://github.com/nanotech-empa/aiidalab-ai-assistant/graphs/contributors),
and identify the release or immutable commit used. [CITATION.cff](CITATION.cff)
records the software authorship. No archival DOI or released-version citation
is assigned by this development revision.

When AiiDA workflows or provenance contribute to research, acknowledge the
[AiiDA team and its three papers](https://github.com/nanotech-empa/.github/blob/main/CITATION_GUIDANCE.md#aiida).
When AiiDAlab is used, also acknowledge the
[AiiDAlab team and its two platform papers](https://github.com/nanotech-empa/.github/blob/main/CITATION_GUIDANCE.md#aiidalab).
Credit the scientific apps, simulation codes, numerical methods and original
implementations actually used. The
[AiiDAlab Quantum ESPRESSO app citation](https://github.com/nanotech-empa/.github/blob/main/CITATION_GUIDANCE.md#aiidalab-quantum-espresso-app)
applies when that app or relevant work derived from it was used.

The [shared credit guide](https://github.com/nanotech-empa/.github/blob/main/CITATION_GUIDANCE.md)
keeps licence compliance, software attribution and scientific acknowledgements
separate. Scientific citation requests are not additional MIT licence conditions.


## Scientific-app expansion and openBIS pilot

[The cross-app agent guide](docs/agents/README.md) maps submission, result review,
openBIS and quantum-assisted workflows to the maintained app-owned guides.
PythTB, Model Hamiltonians, Surfaces and Nanoribbons provide optional shared
panels and explicit form bindings. ORCA's geometry adapter is restored on its
current app line. For Quantum ESPRESSO, AI Assistant guides users through
the external wizard and its installed plugins. It follows AiiDA process reports
and child workflows to diagnose a pause or failure and links to the calculation
in QE. See the [QE guide](aiidalab_ai_assistant/knowledge/quantum-espresso.md).

Notebook apps can declare `workflow_guides` in assistant.json, each with `id`,
`title`, `path` and keyword `topics`. Paths must resolve to Markdown inside the
app checkout. Resources are reread and hashed each turn without importing host
code. Existing packaged entry-point guides continue to work. A broken relevant
guide prevents unsupported specialized advice instead of silently disappearing.

The optional modern openBIS app registers its typed material and relationship
read services with every panel. It uses the same bounded, credential-redacted
read-only connection as common openBIS inspection. Its shared-chat notebook keeps
Fabio's original chatbot accessible for capabilities not yet migrated. No
LangChain/provider dependency changes are required by this bridge.
