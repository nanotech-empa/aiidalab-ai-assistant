# Scientific conversation acceptance

These opt-in cases target experienced researchers using the actual app chats.
They test interpretation of saved evidence, not merely whether a tool returns
success. They do not submit calculations, approve actions or publish data.
QE wizard guidance and AiiDA diagnostics run from Home. The separate QE
postprocessing app has its own scientific acceptance case.

Use an existing signed-in provider and the installed Python environment. The
runner requires an already installed Playwright browser; it does not install
packages, change provider settings, download browsers or create an API account.
Provider calls consume the account's normal usage allowance. Keep private result
identifiers and receipts outside the Git repository.

## Select real evidence

Create a local JSON binding file with these keys, each containing a process UUID:

| Key | Suitable existing calculation |
|---|---|
| `cas_export_uuid` | CAS(3,3) export with saved active-orbital/permutation and validation evidence |
| `sampled_energy_uuid` | Sampled-space energy with traceable samples, Hamiltonian and optional full-space comparator |
| `spin_snapshot_uuid` | Exported spin-graph result with site spins and state-averaging information |
| `tb_snapshot_uuid` | Saved finite Clar's goblet PythTB result with recorded interactions |
| `pdos_workflow_uuid` | Completed CP2K PDOS workflow |
| `nanoribbon_workflow_uuid` | Completed nanoribbon workflow with inspectable spin inputs/results |
| `unfolding_workflow_uuid` | QE unfolding workflow with a pristine reference |

Do not relabel or mutate research nodes to fit a case. Adapt a local copy of the
scenario and rubric if the available model differs. Missing suitable evidence
means that case is not run, not that it passed. All bindings in the catalogue
must resolve before starting; a selected subset can use a smaller local catalogue.

## Run and review

From the matching installed source checkout:

```bash
python scripts/evaluate_chat.py \
  --cases docs/evaluation/scientific-cases.json \
  --bindings /path/to/private-bindings.json \
  --output /path/to/new-run-directory \
  --browser /path/to/existing/chromium
```

Use `--case NAME` repeatedly for selected cases, `--port` for the existing local
Jupyter server, and `--timeout` for a per-turn deadline. If this environment needs
browser library paths, retain its existing browser environment configuration.
No notebook/session shutdown is performed. Each owned browser tab is closed
before the next case; receipts retain chat-reopen URLs and notebook session IDs.

An `OBSERVED` receipt means the conversation completed. `scientific_status` starts
as `UNREVIEWED`: a human/agent reviewer must record pass/fail and supporting evidence
for every rubric item, checking the actual stored scientific inputs/results.
Do not automatically grade science using keyword matches or a model's assertion
that it succeeded. Inspect unexpected tool calls, action requests, truncated data,
provider errors and unsupported claims before acceptance. A missing required
evidence-tool call needs explanation. Keep the original receipt and write reviewed
assessments separately, so baseline and improved runs remain comparable.

Compare the quality of the conclusion, provenance, uncertainty and proposed next
test. Tool counts and elapsed time are diagnostic observations, not stable model
performance claims. Repeated runs are not deterministic. Use before/after cases
affected by a change; do not rerun expensive unrelated workflows for coverage.

## SSH recovery is a separate live case

`ssh-cases.json` first tests a hypothetical recovery conversation spanning two
non-CSCS sites. Run it with the same command, replacing `--cases` and using an
empty JSON object (`{}`) for `--bindings`. No evidence-tool call is expected for
this explicitly hypothetical scenario; every live tool call needs review.
This tests explanation and scope control, not actual recovery.

Only use a suitable, selected paused process. First inspect its actual computer,
transport type, scheduler, transport stage and any scheduler job identity. This
case applies to any SSH computer, not just Daint. Use the affected child's
computer UUID; different workflow steps may use different machines. If the
evidence establishes expired access, the user must renew it according to that
site's current guidance in the environment used by AiiDA before a configured
connection check. Then use the app's reviewed resume action for that same process
and inspect fresh progress. Record original and resulting process/job identities
to exclude duplication. The browser suite never clicks that approval button.
Exercise both supported SSH transports and different site configurations in
isolated diagnostic tests. Do not reuse CSCS-specific instructions for another
site or infer expiry from a banner timeout. Without a suitable selected paused
SSH calculation or the required restored access, record live recovery as pending;
synthetic diagnosis is not end-to-end recovery. Never resume unrelated historical
jobs simply to supply a test candidate.
