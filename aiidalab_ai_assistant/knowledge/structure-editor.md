# Structure editor: rotate groups, change elements and add atoms or groups

Use the shared `structure_editor_inspect`, `structure_editor_preview`,
`structure_editor_apply` and `structure_editor_undo` tools on apps with an
editable atomistic draft. The same contract serves ORCA, PythTB, Surfaces and
Nanoribbons. A model Hamiltonian or QE post-processing page need not have an
atomistic editor. Tools actually registered on the current page establish access.

For a how-to question, explain the visible native controls without changing the
structure. For a request to edit, inspect the current structure and selected
atoms, resolve the consequential ambiguity, preview the operation, inspect its
returned geometry and apply it. Finish with a fresh inspection of the affected
atoms and a concise report of actual changes. Use the revision returned by
`structure_editor_inspect` for editor tools; a host form revision is different.
Never ask the user to perform a GUI step that these tools can already perform.

## Identifying a site and its neighbors

Atom indices in these tools are **one-based**. Read element, position in angstrom,
selection and neighbors for candidate atoms. Paginate large structures or request
explicit indices; never guess from a truncated list. Neighbor vectors use minimum
images and report cell shifts. They are a covalent-distance heuristic, not bond
orders, hybridization, charge or spin. An atom seen across a periodic boundary
is not a free terminal site. For an unclear “there” or “that CH”, use the actual
selection if unique or ask the user to select/name the carbon and describe the
proposed change. Report which carbon and which atoms will move before applying.

## Rotating a group

In the native GUI open **Edit structure / Edit atoms** (ORCA: the geometry editing
accordion). Select every atom that should move. Define **Starting point** and
**Ending point** for the action vector, and **Action point** for the pivot; set
the angle in degrees, then **Rotate**. The axis direction is ending minus starting
point; the axis passes through Action point. “From selection” uses the selected
atoms' geometric center and can clear the selection: select the moving group
again after defining the axis/pivot. Rotating the 3D camera changes the view only.

Through chat use `operation=rotate`, explicit moving indices, nonzero Cartesian
`direction`, Cartesian `origin` and `angle_degrees`. For rotation about a bond,
use the vector between its endpoints and an endpoint as pivot; include the whole
moving fragment and its hydrogens. Clarify the moving side/angle if unspecified.
For a periodic image use the returned displacement, not a wrapped coordinate
difference. The tool preserves the cell and periodicity and checks tight contacts.

## Changing an atom

Select the target atoms, leave **Select functional group** at its empty/default
option, choose **Select element**, then **Modify selected**. The chat equivalent
is `replace_element`, explicit indices and a chemical element symbol. Positions
are unchanged. This does not choose formal charge, bond order or spin, and may
require later geometry relaxation and a new scientific input review.

## Adding an atom or group

Select one attachment atom. Choose an element or a group from the actual catalog,
set the outward action vector, then **Add to selected**. **Use covalent radius**
sets the attachment length from the native radii. Uncheck it and set **Bond
length** only for a deliberate override. The chat's `add` operation uses these
same native templates and radii; omit `bond_length_angstrom` to keep the native
choice. Internal group coordinates are never rescaled or optimized. Report the
measured attachment and internal distances from the preview, not assumed values.

Choose a direction using the actual local environment and intended bonding.
Do not use the editor's global Z axis as a universal default. A terminal site's
outward direction often opposes its existing heavy-atom bond; check all neighbors,
including hydrogens and periodic images. In a planar trigonal center, use the
available in-plane bond direction; a saturated center may need a different 3D
geometry. If the geometry or intended hybridization does not determine a sensible
direction, ask for that physical choice. Inspect the preview's bond angles and
contacts. For two-H groups (CH2/NH2), the chat rotates the rigid template so its
H-H direction follows the local plane normal inferred from noncollinear heavy
neighbors, when defined. For a GNR in XY, the pair direction is Z, with the H atoms
on opposite sides of the sheet. A tilted GNR uses its actual normal, not global Z.
This fixes the arbitrary azimuth in the original template without changing any
internal distance or angle. Supply `hydrogen_pair_direction` for an explicit
reference; set `orient_hydrogen_pair=false` to retain the raw native azimuth.
`torsion_degrees` adds a further rotation about the attachment axis. Inspect the
returned orientation source; if no local plane exists the native azimuth remains.
Adjust that torsion/direction when contacts would occur. Do not silently move or
remove existing atoms to make room.

The native catalog calls its group **Methylene =CH2**. Do not treat it as a generic
saturated bridging -CH2- or an arbitrary carbene/radical; the coordinates do not
encode a chemical bond order. Clarify whether the user wants an added exocyclic
=CH2, a single-bonded CH2 radical, an inserted bridging methylene, or one extra H
on an existing carbon. Native covalent radii are initial distances, not a bond-order
model. If the intended double-bond length needs an override, propose it explicitly
and obtain the user's choice. Unsupported multi-anchor insertions need separate
planning; do not claim that attaching this template inserted a bridge.

## “Can you make that CH termination CH2?”

Do not add a second carbon. Identify the existing carbon and its H/heavy-atom
neighbors, clarify bonding/charge/spin or rehybridization when consequential, and
add **one H to that carbon** when that is the intended change. Preserve existing
atoms. Choose the free direction from the inspected environment and use the
native C/H attachment radius unless a length override was explicitly chosen.
An aromatic edge CH becoming CH2 can change hybridization, planarity and the
pi model; explain this before proceeding, and ask whether the user intends that
hydrogenation. Do not infer radical/spin state from the formula alone.

Do not use the GUI's functional-group **Modify selected** for this task: that
native operation can append a group's non-anchor atoms while retaining existing
hydrogens. It is not a general valence-aware “set hydrogen count” operation.
The shared replacement tool intentionally replaces chemical elements only.

## Preview, apply and undo

A preview changes no visible draft. Check its before/after formula, affected
indices, coordinates/distances, removed indices and warnings. New very short
contacts are rejected; this guard is not proof of chemically valid valence.
Apply only the returned preview ID with the unchanged editor revision. Reinspect
if the user edited the form meanwhile. Re-read the modified atoms after apply;
previous calculation reviews/results cannot certify the new geometry. One chat
edit can be undone only while the form and geometry remain unchanged.

These tools edit the visible draft, preserve source data and cell/PBC, and run no
optimization, calculation, storage or publication. Original AiiDA nodes remain
immutable. Review scientific settings separately after chemical edits.
