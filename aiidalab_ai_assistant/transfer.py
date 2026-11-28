"""Keep the user's reviewed ELN destination across app navigation in one chat."""

from uuid import UUID

from . import openbis
from .tools import object_schema


def register_transfer(registry, store, sid, adapter):
    def select_sample(name="", permid=""):
        if bool(name.strip()) == bool(permid):
            raise ValueError("Supply either a sample name or its openBIS permID.")
        # An attempted change invalidates any previous destination, even if lookup
        # fails.
        store.configure(sid, transfer={})
        result = openbis.search(
            type_code="SAMPLE",
            identifier=permid,
            where=None if permid else {"NAME": name.strip()},
            limit=40,
        )
        if "error" in result:
            return result
        candidates = []
        for row in result["items"]:
            title = str(row.get("NAME") or row.get("$NAME") or row.get("$name") or "")
            if row.get("type") != "SAMPLE" or not row.get("permId"):
                continue
            if (
                row["permId"] == permid
                if permid
                else title.casefold() == name.strip().casefold()
            ):
                candidates.append(
                    {
                        "permid": row["permId"],
                        "identifier": row["identifier"],
                        "name": title,
                        "modified": row.get("modificationDate"),
                    }
                )
        if len(candidates) != 1 or result.get("next_offset") is not None:
            return {
                "status": "choose_sample",
                "candidates": candidates,
                "message": "Select the exact sample permID before preparing an export.",
            }
        destination = dict(candidates[0], instance=result["instance"].rstrip("/"))
        store.configure(sid, transfer={"destination": destination})
        return {"status": "selected", "destination": destination}

    def review(source_uuid, expected_revision):
        source_uuid = str(UUID(source_uuid))
        selected = store.settings(sid).get("transfer", {}).get("destination")
        if not selected:
            raise ValueError("Resolve the intended openBIS sample first.")
        verified = openbis.search(
            type_code="SAMPLE", identifier=selected["permid"], limit=2
        )
        if "error" in verified:
            return verified
        rows = verified["items"]
        if (
            verified["instance"].rstrip("/") != selected["instance"]
            or len(rows) != 1
            or rows[0].get("type") != "SAMPLE"
            or rows[0].get("permId") != selected["permid"]
            or rows[0].get("modificationDate") != selected["modified"]
        ):
            raise ValueError(
                "The destination or ELN has changed. Select the sample again."
            )
        route = getattr(adapter, "open_result_export", None)
        if not route:
            # The generic ELN notebook accepts an explicit source only for import.
            # Never imply that its export tab selected the sample automatically.
            state = adapter.context() if adapter else {}
            selection = store.settings(sid).get("selection", {})
            page_source = (
                state.get("process_uuid")
                or state.get("selected_process_uuid")
                or (state.get("context") or {}).get("result_uuid")
                or selection.get("process_uuid")
            )
            if source_uuid != page_source or expected_revision != state.get(
                "revision", ""
            ):
                raise ValueError(
                    "Inspect or open the selected scientific result before "
                    "requesting export."
                )
            result = openbis.open_gui("export_simulations")
            if "error" in result:
                return result
            result = dict(result, status="navigation_only")
        else:
            result = route(source_uuid, expected_revision, selected)
        evidence = dict(
            source_uuid=source_uuid,
            source_revision=expected_revision,
            destination=selected,
        )
        store.configure(sid, transfer=evidence)
        return dict(result, **evidence, published=False, sample_link_applied=False)

    text = {"type": "string", "minLength": 1}
    registry.add(
        "select_export_sample",
        "Resolve a SAMPLE by exact name or permID on the active ELN. "
        "Disambiguate before use.",
        object_schema({"name": text, "permid": text}),
        select_sample,
    )
    registry.add(
        "review_result_export",
        "Open the native result export review for the verified source and "
        "sample. Publication requires the native form.",
        object_schema(
            {"source_uuid": text, "expected_revision": {"type": "string"}},
            ["source_uuid", "expected_revision"],
        ),
        review,
    )
