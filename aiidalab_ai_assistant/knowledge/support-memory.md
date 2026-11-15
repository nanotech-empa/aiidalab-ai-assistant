# Curated AiiDAlab support memory snapshot

Snapshot date: 2026-08-18. This is historical evidence, not live service status.

## Durable diagnostic pattern

Separate browser/app UI, container/storage, AiiDA engine, SSH/computer transport,
remote service/scheduler, app compatibility, and scientific-input causes. Similar
screenshots have had different causes. Start read-only and prefer free storage,
AiiDA/daemon status, process tree and report, SSH/computer checks, and live service
status. When several users fail together, investigate site incidents before changing
individual configuration.

## Processes and provenance

Finished [0] means successful process termination; other exit codes are specific to
the process class. Inspect the tree and report of the deepest failed child. A failed
viewer or retrieval does not prove data loss, and remote work may have completed while
retrieval remains stuck. Do not modify or delete existing AiiDA nodes. Prefer UUIDs.
Paused processes may sometimes be played, but only after the cause is understood and
the exact targets are approved. Playing cannot repair an invalid code/computer or a
terminated process. Killing a child can make a parent create a replacement.

## Storage and startup

Full or nearly full storage has correlated with spawn, database, timeout, and
submission problems, but measure rather than assume. Never delete .aiida, repository
data, notebooks, remote folders, or calculation data as generic cleanup. A historical
startup-cleanup regression was fixed upstream and is not a cleanup recipe.

## SSH and remote systems

Historical key, MFA, host, allocation, scratch-path, code-label, and uenv procedures
are superseded and must be verified against current authoritative guidance. Waiting
transport/upload can recover on a normal retry after credential renewal; do not kill
solely because a credential expired. Check whether an incident affects one user or the
site and check current remote service status.

## Apps and old results

Record versions before and after upgrades. App plugins may update independently.
"Incompatible" is evidence to investigate, not a diagnosis. A broken result panel can
leave provenance intact. Avoid arbitrary upgrades or downgrades; any temporary pin
needs an exact known-working version and retained error evidence.

## Workflow and parameter guidance

Ask for the scientific objective before choosing a workflow. Do not copy resources,
walltime, k-pools, or parameters from unrelated systems. Require expert confirmation
for spin, charge, periodicity, k-points, smearing, convergence, gas/substrate models,
energy comparisons, reuse of partial work, or expensive submissions. Explain options
and checks without inventing app inputs.

## Escalation bundle

Include timestamp and timezone, affected-user scope, versions, process UUID and class,
process tree and report tail, daemon/status output, free-space summary, remote computer
and scheduler ID, and exact earlier actions and outcomes. Remove identities and secrets.


## Current shared diagnostic tools (2026-11-15)

`inspect_process` reads fresh AiiDA state and bounded children/log tails. It exposes
pause state, actual computer, checkpoint availability, stored scheduler identity
and dated error families without changing jobs. Follow truncation and distinguish
historical errors from a current blockage. This workflow applies to every
configured computer, including synchronous and asynchronous SSH transports.
Resolve each affected child's computer UUID, hostname, transport and scheduler;
do not select recovery actions by computer name. Authentication rejection,
hostname resolution failure and SSH banner timeout are different observations.
Credential expiry is one possible cause, not an assumption for every SSH site.

Machine-specific knowledge supplies context, not separate recovery actions.
Consult the actual computer configuration, approved setup repository and current
official site documentation for access renewal, hostname, scheduler/allocation,
scratch policy and service status. Record the source and verification date for
such notes; historical procedures are not current evidence. For a verified
CSCS computer, the [CSCS SSH guide](https://docs.cscs.ch/access/ssh/) is an access
reference; do not apply its renewal procedure to unrelated computers. Renewal
must reach the environment used by AiiDA. Never collect secrets in chat.

`check_computer_connection` tries the existing configured transport once, with a
45-second timeout and no remote commands or writes. Use it for requested current
diagnosis or after credential renewal, not hypothetical cases or repeated known
expiry. It does not test the scheduler or transfer files. Resume only the original
paused process through the reviewed action and verify progress; preserve job and
input identities. Never turn a failed transport step into a new calculation.
