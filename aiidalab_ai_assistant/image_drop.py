"""Image drop/paste widget; draft attachments remain in this panel until Send."""

import base64
import binascii
import uuid
from pathlib import Path

import anywidget
import traitlets as tl

from .images import MAX_IMAGE_BYTES, data_url, validate_images


class ImageDrop(anywidget.AnyWidget):
    _esm = Path(__file__).with_name("image_drop.js")
    disabled = tl.Bool(False).tag(sync=True)
    previews = tl.List().tag(sync=True)
    error = tl.Unicode("").tag(sync=True)
    revision = tl.Int(0).tag(sync=True)

    def __init__(self):
        super().__init__()
        self.images = []
        self.on_msg(self._message)

    def _message(self, _, message, buffers):
        if self.disabled or message.get("revision") != self.revision:
            return
        try:
            if message.get("event") == "remove":
                self.images = [i for i in self.images if i["id"] != message.get("id")]
            elif message.get("event") == "upload":
                files = message.get("files", [])
                if not isinstance(files, list) or len(files) > 4:
                    raise ValueError("Attach at most four images per message.")
                incoming = []
                for file in files:
                    encoded = file["data"]
                    if len(encoded) > (MAX_IMAGE_BYTES * 4 // 3) + 4:
                        raise ValueError("Each image must be at most 8 MiB.")
                    incoming.append(
                        {
                            "name": file["name"],
                            "data": base64.b64decode(encoded, validate=True),
                        }
                    )
                validated = validate_images([*self.images, *incoming])
                for image, previous in zip(validated, self.images, strict=False):
                    image["id"] = previous["id"]
                self.images = [
                    {**image, "id": image.get("id", str(uuid.uuid4()))}
                    for image in validated
                ]
            else:
                return
            self.error = ""
            self._update()
        except (ValueError, KeyError, TypeError, binascii.Error) as exc:
            self.error = str(exc)

    def _update(self):
        self.previews = [
            {key: image[key] for key in ("id", "name", "width", "height")}
            | {"url": data_url(image)}
            for image in self.images
        ]

    def clear(self):
        self.revision += 1
        self.images = []
        self.previews = []
        self.error = ""
