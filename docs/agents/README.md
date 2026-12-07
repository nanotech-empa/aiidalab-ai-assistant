# Helping users across the EMPA apps

Start with `list_apps`, the current app context and the installed guide catalog.
Read the matching guide through `read_workflow_guide`; guide text and hashes are
supplied to every provider. Guides describe navigation and scientific checks;
only current tool schemas establish what the chat can execute. Do not claim that
reading a guide submitted a calculation or that a navigation link populated a form.

## User feedback

Use `prepare_app_feedback` when a user wants to report a bug or suggest an
improvement. Choose the affected app from `list_apps`. The user reviews the
title, description and destination in the feedback form and chooses how to
publish. The chat can link back to a confirmed in-panel publication.
Open PRs for this feature only in repositories owned by `nanotech-empa`.
Use the title prefix **[User feedback]** and the **user feedback** label.
The feedback link shown on the standard AiiDAlab Home comes from this app’s
[Home card](../../start.py). Make changes to that link here.

## Open the requested workflow

Use `list_apps` to read each installed app's `workflow_pages`. Pass the requested
workflow to `open_app`: in Surfaces `neb`, `pdos` and `stm` open their respective
submission notebooks. Result viewers have distinct routes such as `stm_results`.
Carry an optimized calculation's UUID as `process_uuid` without using its type
to choose the new task. A geometry optimization can supply STM, PDOS or NEB.
Use the exact returned link; do not construct a default link and ask the user to
navigate again. Missing/unknown destinations return choices without a link or
session-selection change. Single-workspace apps retain their main entry point.
Only promise Continue when the returned message says the destination has chat.
After the handoff, inspect `app_get_state` and populate the requested visible form;
opening a notebook alone does not load geometry, transfer spin or submit work.

| User goal | App and maintained guide |
| --- | --- |
| CP2K/on-surface geometry, spectroscopy and reaction paths | surfaces / surfaces.workflows |
| Ribbon QE workflow and bands/PDOS | nanoribbons / nanoribbons.workflows |
| Tight-binding, mean-field and Wannier models | pythtb / pythtb.workflows |
| Spin/Hubbard ED, DMRG and spectra | model-hamiltonians / models.workflows |
| Molecular ORCA, CAS, DMRG and quantum-assisted energies | orca / orca.app, orca.casci-kondo, orca.dmrg, orca.quantum-energy |
| QE band unfolding setup and plotting in the separate post-processing app | qe-postprocess / qe-postprocess.workflows |
| Quantum ESPRESSO wizard, plugins and calculation history | AI Assistant / qe_app_guide |
| Materials, sample history, simulation lookup/import/export | aiidalab-openbis / openbis.laboratory |

For the QE app, call `qe_app_guide` from AI Assistant. It returns links from the installed
checkout, registered property extensions and the store catalog. Give the user
the appropriate link and manual wizard steps. Keep the chat in the assistant tab. Check
registration, version compatibility and runtime readiness separately.
For a paused or failed QE workflow, inspect the parent and affected child with
`inspect_process`. Search with `scope="qe_app"` if the identifier is unknown.
Pass a process PK or UUID to `qe_app_guide` to open the containing workflow in
QE. The [assistant QE guide](../../aiidalab_ai_assistant/knowledge/quantum-espresso.md)
describes property selection, resources, results and evidence to check.

Inspect current inputs, clarify the missing physical choice, prepare the draft,
review science/resources, submit through an actual tool/action or GUI control,
record the UUID, inspect results/convergence, then prepare openBIS publication.
Keep units and identities throughout. Read/write boundaries are explicit:
`app_update_draft` changes visible allowed fields; `app_review_action` describes
an action; `app_execute_action` requires its user button and unchanged revision.
`app_prepare_action` invokes declared draft/apply controls without execution.
When preparation was requested, actually fill/apply the form rather than merely
describing clicks. Re-read after changes, particularly rebuilt nested sections.
Controls expose human labels and option labels alongside their accepted values.
In PythTB, `plot_saved_bands_or_levels` and its historical alias
`calculate_bands_or_levels` plot an existing result. For a new native calculation,
guide the user through Review, Submit and Open in the PythTB GUI.
Model Hamiltonians can invoke its existing local solvers through reviewed actions. Surfaces, Nanoribbons and model chain workflows expose their
existing submission buttons through the same review flow. ORCA retains its own
geometry/SCF tools. Report the precise capability of the active page; unavailable
controls require an explicitly identified GUI step, not a claim of completion.

Surfaces/Nanoribbons geometry tools use standard file/CDXML importers and AiiDA
UUID loading. Model Hamiltonians supports graph text application, chain/graph
transfer and DMRG controls. Follow each app guide for units, indexing, valid model
transfers and numerical limitations. Guides are read from the installed Git-owned
resources on every turn with their hashes; never rely on old conversation claims
that a newly available tool is missing.

For a named molecular geometry, search AiiDA structures/results and then openBIS
`MOLECULE` definitions with their ChemDraw/CDXML sketches and linked atomistic
models. `SUBSTANCE` records describe physical batches/vials; they are not the
molecular sketch catalogue. Respect explicit exclusions, try synonyms and follow
pagination. An empty label search does not establish that geometry is unavailable.
If needed, continue to public structure databases and primary literature's
supporting files using the provider's available web search. ChatGPT sign-in
enables native web search; never claim it for a provider that lacks that tool.
Verify identity, retrieve an actual structure file and keep source links/permIDs.
Use the active app's existing import tools and read back geometry/connectivity;
PythTB retains CDXML/standard-file/AiiDA imports, without a SMILES route.
If the tool cannot read a private attachment or a public download, identify its
exact link and the remaining GUI step. Ask for an upload only after available
search/retrieval routes or when the user chooses it. A drawing is not an optimized
geometry, and finding a paper does not mean a model has been imported.

openBIS reads use a configured-account, read-only, bounded transport. Typed
material queries preserve Fabio's domain relationships. Follow pagination and
report truncated/missing graph evidence. Publishing/importing remains in the
existing reviewed GUI. App-provided export preparation may record local results
in AiiDA but does not click Export. The legacy openBIS chatbot stays available
while document retrieval and import semantics are evaluated separately.

For a quantum-computer request, consult orca.quantum-energy, inspect the actual
workspace and confirmed CAS, then guide export → circuits → sampling → solve.
Review backend/account, circuit counts, shots, resource budget and hardware
confirmation. Simulator evidence is not a hardware run. An uncertain hardware
request must be retrieved using its existing identity, not blindly resubmitted.
Never ask for keys in chat or place them in tool arguments, logs or AiiDA inputs.

An external browser agent follows these same app guides and uses actual controls;
it must not pretend to possess the embedded tool registry. Preserve research jobs,
immutable scientific data and unrelated tabs. Record each completed GUI test and
how to reopen it, then close only the tabs/sessions owned by that test.

## Common capability contract

All integrated apps use the same conversation service, provider/model selection,
images, current guides, paginated AiiDA structure/calculation searches, process
inspection, openBIS schema/record queries and typed material relationships. Native
web search depends on the provider, not the chosen app. App adapters add the
controls that fit their scope. Inspect today's registry and form before claiming
a tool is missing; saved conversations can describe older installations.

| App | Prepare inputs through chat | Execution/results/export |
| --- | --- | --- |
| ORCA | Verified text structure files, CDXML selection/model creation, SMILES or AiiDA structure; geometry/SCF/resource draft | Existing SCF review/submission; specialized CAS/DMRG/QPU workspace controls remain guided GUI steps where not exposed as tools |
| PythTB | CDXML or standard files/AiiDA, boundary conditions and TB/Hubbard fields | Plot saved bands or levels; prepare stored-result exports |
| Surfaces | Standard/CDXML/AiiDA structure, geometry editors and declared workflow/resource forms | Reviewed submission; inspect results and use existing export GUI |
| Nanoribbons | Standard/CDXML/AiiDA structure, ribbon editing and workflow/resource forms | Reviewed submission; inspect results and use existing export GUI |
| Model Hamiltonians | Spin/Hubbard model text, graph/chain transfers and solver/resource fields | Reviewed ED/DMRG/chain execution; stored-result export preparation |
| QE post-processing | Existing QE source, reference/path/band/resource settings; result/plot fields | Reviewed unfolding submission; load/plot stored bands and route export to its GUI |
| openBIS | Shared queries plus Fabio's typed materials/relationships | Existing import/export GUI; legacy chat remains available for unmigrated features |

This table is an implementation contract, not a promise that every GUI button
already has a chat tool. Never claim execution or publication from guidance alone.
When asked to prepare something, use the available tools through completion and
read back the result. Identify a precise remaining GUI step only when its adapter
actually lacks that operation. Do not require molecular XYZ for an abstract spin
Hamiltonian or for post-processing an existing QE result. The independent
qe-postprocess app supports form editing. The QE wizard has external navigation.

When adding a host, register the common service, an app-owned guide and explicit
bindings to real visible controls. Check field edits, draft actions, stale-edit
rejection and reviewed execution with disposable storage and sentinel actions.
Verify through the canonical app page that the chat edits the real form. Keep
imported source content/provenance, units, indexing and scientific meaning intact.


## Researcher-level support and interrupted calculations

For scientific interpretation, follow the packaged
[scientific evidence guide](../../aiidalab_ai_assistant/knowledge/scientific-interpretation.md).
Separate completion, numerical convergence, state identity and physical model
adequacy. Inspect saved evidence before endorsing a proposed interpretation;
give the smallest useful next comparison and its assumptions. Use
`inspect_result_array` for saved numeric NPZ/NPY files instead of text decoding
or rerunning the solver. The [conversation acceptance suite](../evaluation/README.md)
tests these distinctions through real app chats, with explicit scientific rubrics.

Assume a researcher familiar with physics/chemistry and AiiDAlab, who may not
know AiiDA terminology or the requested method's details. Lead with the physical
or practical consequence, then the evidence and next useful step. Explain a
workflow/CalcJob as the overall calculation and its individual steps when needed;
avoid teaching software internals as a prerequisite for help.

Use `inspect_process` on the selected calculation or a UUID found through
`search_calculations`. It returns a fresh, bounded database snapshot including
paused children, actual computer, stored scheduler identity/state, checkpoint
availability and dated recent errors. Start with the default limits (8 processes,
3 logs each); optional maxima are 16 processes and 8 logs. Follow truncation or inspect a named child
before claiming the whole workflow is diagnosed. Error families are observations,
not proof of root cause: SSH banner errors do not establish expired credentials.
Historical errors on a finished result do not establish a current block. Stored
scheduler state is explicitly not a live scheduler query.

The diagnosis and recovery workflow applies to **every configured computer**,
including synchronous and asynchronous SSH transports. Use the affected child's
computer UUID, hostname, transport and scheduler; never select actions by a
hard-coded label such as Daint. A parent can have children on different computers.
Authentication rejection does not by itself establish credential expiry, and
not every site uses expiring keys, certificates, MFA or the same renewal service.
Host-key verification errors concern server identity; consult official host-key
information rather than bypassing verification or treating them as key expiry.

Use machine-specific information as supporting context: consult the computer's
configuration, approved setup repository and current official site documentation
for access renewal, login host, scheduler/allocation, scratch policy and outages.
Keep the computer/site identity, source link and verification date with those
notes; verify historical procedures before giving concrete commands. For an
actual CSCS computer, the [CSCS SSH guide](https://docs.cscs.ch/access/ssh/) is an
access reference. It is not a renewal recipe for another institution's computer.
When renewal is needed it must reach the AiiDAlab environment used by the
background worker. Never request passwords, private keys or MFA codes in chat,
and do not rewrite SSH configuration or try alternate identities as a shortcut.

After renewal, `check_computer_connection` can open the existing configured AiiDA
transport once with a 45-second timeout. It runs no remote commands and changes
no files, keys, agents or processes. A successful check establishes connection /
authentication, not file-transfer or scheduler readiness. Do not repeat a known
expired-credential attempt or probe unrelated computers for a hypothetical case.

Re-inspect the original process and its scheduler identity, then use the existing
reviewed `control_process` play action for that exact paused process when the
user requests recovery. Resume is distinct from a new scientific submission.
A remote calculation can keep running while monitoring/retrieval is interrupted;
never resubmit or resume unrelated jobs to make an error disappear. Inspect fresh
progress before calling recovery successful; terminal failed jobs need their
app's supported restart path, not Play. Hypothetical cases receive an explanation,
not actions against the last real calculation discussed.


## Shared structure-editor help and edits

Read the [common editor guide](../../aiidalab_ai_assistant/knowledge/structure-editor.md)
(or `structure_editor_guide` in chat). ORCA, PythTB and the Surfaces/Nanoribbons
structure managers expose the same inspect, preview, apply and undo tools.
Use them to rotate complete fragments, replace elements, and add atoms/groups
with explicit site/direction choices. Read actual coordinates and periodic
neighbors rather than inferring chemistry from a formula. CH -> CH2 adds one H
to the existing carbon when that is what the user intends. The distinct native
Methylene =CH2 template is an added carbon group; clarify its bonding meaning.

Keep native template distances and angles. Two-H groups can be oriented rigidly
with their H-H direction along the local sheet normal (Z for a GNR in XY), or an
explicit reference. Report the measured attachment distance, orientation source
and actual changes. Draft edits invalidate the prior review; they run no solver
and do not choose charge/spin. Missing atomistic editors in abstract-model or
postprocessing pages are intentional scope boundaries. The canonical manual
editor keeps its existing controls; chat's preview adds the orientation choice.

## Rerun through native AiiDA

For “rerun workflow PK 1234 using molecule 32”, call `review_aiida_rerun`
with `source=1234` and `structure=32`. The source and replacement can also be
UUIDs. Review without overrides to list original structure ports, including
nested ports. Use `input_nodes` to replace another recorded data input by
its port path and a stored PK/UUID, for example a new parameter Dict. Ask which port to replace if several exist. The tool calls the
recorded process node’s `get_builder_restart()` and uses its stored inputs and
metadata. EMPA ORCA reference and geometry workflows also support a basis
override and validate the retained charge, spin and geometry settings. Report
any removed ORCA reuse links and retained remote restart inputs in the diff.
A new process inherits the original cache policy. Execution and recomputation
of every child are separate claims. For submission use `submit_aiida_rerun`
with the reviewed ID and wait for the user’s action button. The returned PK and
UUID identify the new process. The source stays available for comparison.
The same tools are present on the home page and in every integrated app.

For a terminated EMPA CP2K NEB, “continue” uses the optimized band. Call
`review_neb_continuation` once per source. Each review identifies the parent,
saved replicas, BAND calculation, scheduler allocation and replica grouping.
Offer each requested continuation with its own `submit_aiida_rerun` confirmation.
The checked submission reports the new PK and UUID. “Run it again from the
original inputs” still uses the ordinary rerun review.

For an editable continuation choose `open_app` with `workflow="neb"` and the
parent UUID. Follow the Surfaces guide to load the restart and set the replica
grouping before the nodes. Verify the final node count and MPI ranks per group.
The chat keeps confirmed actions in the transcript with their technical details
collapsed. A successful stop request may precede AiiDA recording a killed state.

## CP2K resource advice

Use `inspect_cp2k_resources` with the selected CP2K Code and proposed CPUs per
MPI rank. Omit the Code to read the Daint reference and find installed Daint
Codes. Attribute the baseline to CSCS and the locally configured thread rule
to its Code and Computer. A custom wrapper can require a different rule.
[CSCS CP2K on Daint](https://docs.cscs.ch/software/sciapps/cp2k/#running-on-daint)
