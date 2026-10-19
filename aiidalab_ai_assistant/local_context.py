"""Comprehensive host-mediated, read-only AiiDA inventory."""

from math import dist


def _short(value, limit=120):
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _structure_line(node):
    formula = node.get_formula()
    elements = sorted({kind.symbols[0] for kind in node.kinds})
    lengths = [sum(component * component for component in vector) ** 0.5 for vector in node.cell]
    positions = [site.position for site in node.sites]
    spans = [
        max((position[index] for position in positions), default=0)
        - min((position[index] for position in positions), default=0)
        for index in range(3)
    ]
    return (
        f"formula={formula}; elements={','.join(elements)}; atoms={len(node.sites)}; "
        f"pbc={tuple(node.pbc)}; cell_lengths={tuple(round(x, 2) for x in lengths)} A; "
        f"cartesian_spans={tuple(round(x, 2) for x in spans)} A; "
        f"label={_short(node.label)!r}; description={_short(node.description)!r}; "
        f"ctime={node.ctime.isoformat()}; UUID={node.uuid}"
    )


def _process_line(node):
    incoming_structures = node.base.links.get_incoming(
        node_class=__import__("aiida.orm", fromlist=["StructureData"]).StructureData
    ).all()
    outgoing_structures = node.base.links.get_outgoing(
        node_class=__import__("aiida.orm", fromlist=["StructureData"]).StructureData
    ).all()
    process_type = node.process_type or ""
    return (
        f"class={node.process_label}; type={_short(process_type, 180)}; "
        f"label={_short(node.label)!r}; description={_short(node.description)!r}; "
        f"state={node.process_state}; exit_status={node.exit_status}; "
        f"ctime={node.ctime.isoformat()}; UUID={node.uuid}; "
        f"input_structures={[f'{link.link_label}:{link.node.get_formula()}:{link.node.uuid}' for link in incoming_structures]}; "
        f"output_structures={[f'{link.link_label}:{link.node.get_formula()}:{link.node.uuid}' for link in outgoing_structures]}"
    )


def collect_local_context(text, structure_limit=2000, process_limit=2000):
    """Return a bounded inventory; this function never mutates AiiDA state."""
    try:
        from aiida import load_profile
        from aiida.orm import ProcessNode, QueryBuilder, StructureData

        load_profile()
        structure_total = QueryBuilder().append(StructureData).count()
        process_total = QueryBuilder().append(ProcessNode).count()
        structures = (
            QueryBuilder()
            .append(StructureData, project="*", tag="node")
            .order_by({"node": {"ctime": "desc"}})
            .limit(structure_limit)
            .all(flat=True)
        )
        processes = (
            QueryBuilder()
            .append(ProcessNode, project="*", tag="node")
            .order_by({"node": {"ctime": "desc"}})
            .limit(process_limit)
            .all(flat=True)
        )
        coverage = ("exhaustive" if len(structures) == structure_total and len(processes) == process_total else "newest-first and truncated")
        lines = [
            "Host-generated read-only AiiDA inventory.",
            f"Coverage: {len(structures)} of {structure_total} structures and "
            f"{len(processes)} of {process_total} processes; "
            f"coverage is {coverage} (caps: {structure_limit}/{process_limit}).",
            "Use labels/descriptions, composition, geometry, and provenance together. "
            "Element presence alone does not prove substrate identity.",
            "",
            "STRUCTURES:",
        ]
        lines.extend(f"- {_structure_line(node)}" for node in structures)
        lines.append("")
        lines.append("PROCESSES/CALCULATIONS/WORKFLOWS:")
        lines.extend(f"- {_process_line(node)}" for node in processes)
        return "\n".join(lines)
    except Exception as exc:
        return f"Host read-only AiiDA inventory failed: {type(exc).__name__}: {exc}"
