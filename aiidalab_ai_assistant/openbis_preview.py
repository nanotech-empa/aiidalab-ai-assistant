"""Return an image from a verified molecule's ELN_PREVIEW dataset to this chat."""

from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import requests

from .images import MAX_IMAGE_BYTES


def read_preview(client, dataset):
    # The file server is discovered from a dataset returned by this connection.
    base = urlsplit(dataset._get_download_url())
    origin = urlsplit(client.url)
    if (
        (base.scheme, base.netloc) != ("https", origin.netloc)
        or base.username
        or base.password
        or base.query
        or base.fragment
    ):
        raise PreviewUnavailable(
            "The preview file server is outside the configured openBIS origin."
        )
    files = dataset.get_dataset_files(start_with=0, count=51)
    if files.totalCount > 50:
        raise PreviewUnavailable("The preview dataset has more than 50 file entries.")
    images = []
    for row in files.df.to_dict("records"):
        name = str(row["path"])
        path = PurePosixPath(name)
        if not row["directory"] and path.suffix.lower() in {
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
        }:
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                raise PreviewUnavailable("Unexpected path in preview dataset.")
            images.append((name, int(row["fileLength"])))
    if len(images) != 1:
        raise PreviewUnavailable(
            "The dataset must contain one unambiguous PNG, JPEG or WebP preview."
        )
    name, size = images[0]
    if not 0 < size <= MAX_IMAGE_BYTES:
        raise PreviewUnavailable("The preview exceeds the supported size or is empty.")
    url = (
        f"{base.geturl().rstrip('/')}/datastore_server/"
        f"{quote(dataset.permId, safe='')}/{quote(name, safe='/')}"
    )
    with requests.get(
        url,
        params={"sessionID": client.token},
        stream=True,
        timeout=(5, 15),
        allow_redirects=False,
    ) as response:
        if response.status_code != 200:
            raise PreviewUnavailable(
                "The file server could not return the selected preview."
            )
        data = bytearray()
        for chunk in response.iter_content(64 * 1024):
            if len(data) + len(chunk) > size:
                raise PreviewUnavailable("The preview exceeds the declared file size.")
            data.extend(chunk)
    if len(data) != size:
        raise PreviewUnavailable("The preview download was incomplete.")
    return PurePosixPath(name).name, data


def register_preview(registry, save):
    from . import openbis as bridge
    from .tools import object_schema

    @bridge._guard
    def preview(molecule_permid, dataset_permid=""):
        client = bridge.connect()
        molecules = bridge._search(
            client, "objects", type_code="MOLECULE", identifier=molecule_permid
        )["items"]
        if (
            len(molecules) != 1
            or molecules[0].get("permId") != molecule_permid
            or molecules[0].get("type") != "MOLECULE"
        ):
            return {
                "error": "Select a visible MOLECULE permID. "
                "For a substance, resolve its parent molecule first."
            }
        args = {"identifier": dataset_permid} if dataset_permid else {}
        result = bridge._search(
            client,
            "datasets",
            type_code="ELN_PREVIEW",
            related_to=molecule_permid,
            limit=20,
            **args,
        )
        if result["total"] != 1:
            return bridge._evidence(
                client,
                items=result["items"],
                total=result["total"],
                next_offset=result.get("next_offset"),
                message="No matching preview."
                if not result["total"]
                else "Select one of the linked preview datasets by permID.",
            )
        record = result["items"][0]
        if (
            not record.get("sample")
            or (dataset_permid and record["permId"] != dataset_permid)
            or record.get("type") != "ELN_PREVIEW"
            or record.get("sample")
            not in {
                molecule_permid,
                molecules[0].get("identifier", ""),
            }
        ):
            return {
                "error": "The selected preview has no verified link to this molecule."
            }
        dsid = record["permId"]
        dataset = client.get_dataset(dsid)
        try:
            name, data = read_preview(client, dataset)
        except PreviewUnavailable as exc:
            return bridge._evidence(client, items=result["items"], message=str(exc))
        return bridge._evidence(
            client,
            items=[*molecules, record],
            dataset_permid=dsid,
            preview=save(name, data),
        )

    field = {"type": "string", "pattern": "^[0-9]+-[0-9]+$", "maxLength": 100}
    registry.add(
        "openbis_molecule_preview",
        "Display the stored preview of an exact molecule in this chat. Select a "
        "linked dataset if several exist. Image bytes stay in the local chat.",
        object_schema(
            {"molecule_permid": field, "dataset_permid": field}, ["molecule_permid"]
        ),
        preview,
    )


class PreviewUnavailable(ValueError):
    """An availability message written locally for display in the chat."""
