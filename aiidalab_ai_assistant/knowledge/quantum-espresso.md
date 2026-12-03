# Quantum ESPRESSO from AI Assistant

Call qe_app_guide for the pages actually installed on this instance. Give the
returned link and the next clicks in the user's language, retaining the labels
shown in QE. The user works in the QE tab and can ask follow-up questions in
AI Assistant. Internal wizard panels share a URL. Link to the wizard or the specific
calculation, then name the panel. A new wizard link opens a new draft. If the
user already has a draft open, direct them within that tab.

1. **Select structure**. Import a file, choose a stored structure under
   **AiiDA database**, or start from an example. Review the cell, periodicity
   and atom positions and confirm the structure.
2. **Configure workflow**. In **2.1 Select which properties to calculate**,
   choose the relaxation and the properties needed. In **2.2 Customize
   calculation parameters**, review the workflow protocol, advanced settings
   and the tabs for the selected properties. Confirm the configuration.
3. **Choose computational resources**. Select installed codes and review
   resources for the chosen properties, the computer and the walltime. The user
   reviews the configuration and submits in QE.
4. **Status & results**. **Summary** shows the setup, **Status** the workflow
   tree, and **Results** the available property outputs. Use **Calculation
   history** to find a previous run. For a known PK or UUID, pass it to
   qe_app_guide to get its QE app workflow link, including from a child job.

# Choosing a QE plugin

Use the registered property IDs returned by qe_app_guide and the store's version
information. Registration alone does not verify codes, pseudopotentials, or
successful plugin startup. The **Plugin store** shows local readiness and
available extensions. When a plugin is missing or incompatible, link there.
For an extension outside this guide use its store description and documentation.

- **bands** plots energies along a reciprocal-space path for periodic structures.
  **pdos** resolves the density of states into atomic and orbital contributions.
  Select either or both in 2.1. Review the PDOS sampling in 2.2 and open the
  electronic structure viewer under Results. **electronic_structure** is that
  combined results viewer and has no property checkbox.
  [Bands and PDOS tutorial](https://aiidalab-qe.readthedocs.io/tutorials/basic.html)
- **bader** partitions the density to estimate atomic charges. Select **Bader
  charge analysis**, review its pseudopotential group in 2.2 and the required
  codes in the resources step. Open the Bader results to inspect atomic charges.
  [Bader tutorial](https://aiidalab-qe.readthedocs.io/tutorials/bader.html)
- **vibronic** calculates vibrational properties. Select **Vibrational
  spectroscopy (phonons)** and review the requested phonon or spectroscopy
  calculation and supercell in **Vibrational settings**.
  [Phonons tutorial](https://aiidalab-qe.readthedocs.io/tutorials/phonons.html)
- **wannier90** constructs Wannier functions. Select **Wannier functions**,
  review the projection and target states in its settings, then verify the
  Wannier and QE codes under resources.
- **xas** calculates X-ray absorption. In its settings choose the absorbing
  elements and core-hole treatment. **xps** calculates photoelectron spectra
  and core-level shifts. Choose the supported elements and core levels in its
  own tab. Both entries can come from the same package.
  [XAS guide](https://aiidalab-qe.readthedocs.io/howto/xas.html) ·
  [XPS guide](https://aiidalab-qe.readthedocs.io/howto/xps.html)
- **pp** is the **Post-processing (PP)** property. Select the QE source and
  quantity required by its panel, such as charge density or STM. For BandUPpy
  unfolding in the separate qe-postprocess app, use its own installed guide.

For an interactive walkthrough, click **Tutorials** at the top of QE, choose a
category and then a guide. The instructions appear alongside the corresponding
wizard steps. [QE tutorials](https://aiidalab-qe.readthedocs.io/tutorials/)

# Diagnosing a QE run

For a specific process start with inspect_process. For an unspecified QE app
run use search_calculations with scope=qe_app and the requested state. A paused
descendant can leave its caller waiting. Identify the affected PK, label, exit
status, exception or recorded log and the step that propagated the problem.
Trace through nested plugin workflows. If the snapshot omits branches, use
run_verdi process status to locate the relevant child and inspect its PK.
Use run_verdi process report or stored
CalcJob output for further evidence as needed. A handled failed attempt followed
by success does not explain a later failure. When evidence ends at a wrapper
exit, say what is known and what remains undetermined. A request for diagnosis
only calls for read-only inspection. In the QE GUI use **Status & results →
Status → Paused processes** when available. **Go to** selects that process in
the advanced tree. A standalone QE calculation can still be diagnosed from AI Assistant.
[Reviewing paused processes](https://aiidalab-qe.readthedocs.io/howto/paused_processes.html)
