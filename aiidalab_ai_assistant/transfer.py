"""Keep the user's reviewed ELN destination across app navigation in one chat."""

from urllib.parse import urlencode
from uuid import UUID

from . import openbis
from .tools import object_schema


def register_transfer(registry, store, sid, adapter):
    def select_experiment(name="", permid=""):
        if bool(name.strip()) == bool(permid):
            raise ValueError("Supply either an experiment name or its openBIS permID.")
        store.configure(sid, transfer={})
        result = openbis.search(
            kind="collections",
            type_code="EXPERIMENT",
            identifier=permid,
            where=None if permid else {"NAME": name.strip()},
            limit=40,
        )
        if "error" in result:
            return result
        candidates = []
        for row in result["items"]:
            title = str(row.get("NAME") or row.get("$NAME") or row.get("$name") or "")
            if row.get("type") != "EXPERIMENT" or not row.get("permId"):
                continue
            if (
                row["permId"] == permid
                if permid
                else title.casefold() == name.strip().casefold()
            ):
                candidates.append(
                    {
                        "type": "EXPERIMENT",
                        "permid": row["permId"],
                        "identifier": row["identifier"],
                        "name": title,
                        "modified": row.get("modificationDate"),
                    }
                )
        if len(candidates) != 1 or result.get("next_offset") is not None:
            return {
                "status": "choose_experiment",
                "candidates": candidates,
                "message": "Choose the experiment here or in the native form.",
            }
        destination = dict(candidates[0], instance=result["instance"].rstrip("/"))
        store.configure(sid, transfer={"destination": destination})
        return {"status": "selected", "destination": destination}

    def review(source_uuid, expected_revision):
        source_uuid = str(UUID(source_uuid))
        selected = store.settings(sid).get("transfer", {}).get("destination")
        if selected and selected.get("type") != "EXPERIMENT":
            # Old conversations may have stored a physical sample as the destination.
            selected = None
        if selected:
            verified = openbis.search(
                kind="collections",
                type_code="EXPERIMENT",
                identifier=selected["permid"],
                limit=2,
            )
            if "error" in verified:
                return verified
            rows = verified["items"]
            if (
                verified["instance"].rstrip("/") != selected["instance"]
                or len(rows) != 1
                or rows[0].get("type") != "EXPERIMENT"
                or rows[0].get("permId") != selected["permid"]
                or rows[0].get("identifier") != selected["identifier"]
                or rows[0].get("modificationDate") != selected["modified"]
            ):
                store.configure(sid, transfer={})
                raise ValueError(
                    "The destination or ELN has changed. Select the experiment again."
                )
        route = getattr(adapter, "open_result_export", None)
        if not route:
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
            query = {"export_uuid": source_uuid}
            if selected:
                query.update(
                    experiment_permid=selected["permid"],
                    openbis_instance=selected["instance"],
                )
            result = dict(
                result,
                url=result["url"] + "?" + urlencode(query),
                status="navigation_only",
                message=(
                    "Open the review and verify the destination experiment."
                    if selected
                    else "Open the native review and choose the destination experiment."
                ),
            )
        else:
            result = route(source_uuid, expected_revision, selected)
        evidence = dict(
            source_uuid=source_uuid,
            source_revision=expected_revision,
            destination=selected,
        )
        store.configure(sid, transfer=evidence)
        return dict(result, **evidence, published=False)

    text = {"type": "string", "minLength": 1}
    registry.add(
        "select_export_experiment",
        "Select the destination EXPERIMENT by exact name or permID. "
        "Disambiguate before use.",
        object_schema({"name": text, "permid": text}),
        select_experiment,
    )
    registry.add(
        "review_result_export",
        "Open the native result export review for the verified source and "
        "experiment, or choose the experiment in the form. Only Export publishes.",
        object_schema(
            {"source_uuid": text, "expected_revision": {"type": "string"}},
            ["source_uuid", "expected_revision"],
        ),
        review,
    )
