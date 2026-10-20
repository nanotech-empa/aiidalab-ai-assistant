# AiiDAlab assistant

A shared conversation panel for Home and scientific apps. Version 0.3 replaces the
support-only prototype with application tools, persistent conversations, and
selectable providers, models, and thinking levels. Home and ORCA are the first
integrations; other apps use the same panel with their own form adapters.

## Implemented behavior

- Choose ChatGPT/Codex, OpenAI API, or Anthropic API, a model, and a thinking level.
  Choices follow the conversation between apps. New chats inherit the choices,
  and each answer records its model and requested effort.
- Each page load or reload starts an empty chat. Select a saved conversation and
  press **Continue** to reopen it. App handoff links preselect their conversation
  but also require Continue; opening a page does not restore its old chat or
  calculation selection automatically.
- **Delete this chat** removes the selected conversation; **Delete all chats**
  removes the history shared by Home and the scientific apps in this instance.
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

## Providers and thinking

ChatGPT/Codex uses the installed codex app-server and existing account login, with
device sign-in in Connection. Its model catalog supplies supported reasoning
levels. There is no silent model fallback. Application turns use the registered
app tools and no Codex execution environment.

An existing ChatGPT login is reused automatically. Connection shows "signed in"
and disables the sign-in button when connected; API URL/key fields are shown only
for API providers. During a turn, the question and completed tool evidence appear
immediately, even while the final answer is still being prepared.

OpenAI uses the Responses API. Its model catalog does not advertise per-model
effort support, so explicit effort choices are offered and unsupported choices
produce an error. Anthropic uses the Messages API, reads effort capabilities
from its catalog, and uses adaptive thinking with an explicit effort.
Provider default leaves reasoning parameters unset. Refresh models reloads the
catalog.

API keys stay in the current panel and are not written to the conversation
database. Switching to a different provider/endpoint conversation clears the key.
API users must enter a key again in a new kernel. Codex manages its own login.
ChatGPT login and API keys are separate connection options.

## Install and embed

Use the existing AiiDAlab Python environment after checking its requirements:

```bash
python -m pip install -e /path/to/aiidalab-ai-assistant
```

The standalone entry point is start.py. Apps can embed the panel:

```python
from aiidalab_ai_assistant import AssistantPanel

panel = AssistantPanel()  # Home tools
# Scientific apps supply an adapter:
panel = AssistantPanel(adapter=my_adapter)
```

SupportAssistantApp remains an alias. Home and ORCA import the package optionally,
so both can open without it installed. Restart their kernels after installation.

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
| AIIDALAB_ASSISTANT_MEMORY | Colon-separated Markdown directories | Support/development memory topics under ~/opt/aiida-aiidalab-dev, plus bundled guidance |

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
- Other apps need adapters to control their forms. No process-list development
  is included.

## Verification

Run `python -m pytest -q tests` here. Provider protocol tests use mocked HTTP.
ORCA adapter tests live with the ORCA integration and use disposable profiles.
See [the validation record](docs/integration-validation.md) for integration checks
and remaining live-provider validation.

On the development instance, the shared package is installed into the normal
Home and ORCA applications. Open `/apps/apps/home/start.ipynb` or
`/apps/apps/orca/orca.ipynb`; the separate preview entry points are retired.
Reopen old app tabs to use the updated code. Conversations now use the default
private state directory above, including the migrated preview history.
