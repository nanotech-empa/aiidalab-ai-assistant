# Working across Home and scientific apps

The current assistant supports live tools and editable forms. The early prototype's
read-only restriction, fixed diagnostic template, and whole-profile inventory are
historical. The host's current tool definitions describe actual capabilities.

In Home, search calculations on demand and use pagination. A label may match parent
workflows and child calculations; inspect process types and provenance to identify
the result the user requested. Use process status/report and node inspection for
evidence. A waiting process may be monitoring a scheduler job, waiting for a child,
or doing retrieval. A paused process is a different state. Report uncertainty when
the available reports do not establish the cause.

Use list_apps to inspect installed capabilities. Use open_app with a calculation
UUID to carry the conversation into its app. Return the exact navigation link.
The conversation remains available after restarting a notebook kernel.

# Configuring ORCA

Use orca_get_state before editing. If the user selected an existing calculation,
orca_open_calculation returns its final structure UUID. Load that UUID through
orca_load_structure to prepare a draft from the result. This preserves provenance.
Then use orca_update_draft with the latest revision. Scientific settings go in
settings; nprocs, memory_mb, wallclock_minutes, optimize and code_uuid are resource
or operation fields. Charge and multiplicity must match the user's requested state.
Electron parity is a validation constraint, not evidence of the ground-state spin.

Read back the form. Report changed values and any remaining choices. orca_review
uses the app's standard validation/preparation; it may store the reviewed structure
but does not submit a calculation. orca_submit uses the existing submission path.
A pending action has not executed. A form revision conflict means another edit has
occurred; do not overwrite that edit by blindly retrying. Undo is available for the
last assistant settings edit while the form has not changed again.

App capabilities and scientific results come from the installed app and AiiDA.
Historical memory does not prove a feature is installed or a calculation is complete.
