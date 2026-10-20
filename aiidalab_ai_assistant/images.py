"""Validated image inputs shared by the composer, history and providers."""

import base64
import io
import warnings
from pathlib import PurePosixPath

from PIL import Image, UnidentifiedImageError

MAX_IMAGES = 4
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_MESSAGE_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 20_000_000
MIME_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def validate_image(name, data):
    data = bytes(data)
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Each image must be nonempty and at most 8 MiB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in MIME_TYPES:
                    raise ValueError("Use a PNG, JPEG or WebP image.")
                if getattr(image, "is_animated", False):
                    raise ValueError("Use a still image, not an animation.")
                width, height = image.size
                if width * height > MAX_PIXELS:
                    raise ValueError("Use an image with at most 20 million pixels.")
                mime = MIME_TYPES[image.format]
                image.load()
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ValueError(
            "This image could not be read. Use a valid PNG, JPEG or WebP."
        ) from exc
    name = PurePosixPath(str(name).replace("\\", "/")).name[:200] or "image"
    return {"name": name, "mime": mime, "width": width, "height": height, "data": data}


def validate_images(images):
    if len(images) > MAX_IMAGES:
        raise ValueError("Attach at most four images per message.")
    if sum(len(image["data"]) for image in images) > MAX_MESSAGE_BYTES:
        raise ValueError("Images in one message must total at most 16 MiB.")
    return [validate_image(image["name"], image["data"]) for image in images]


def data_url(image):
    return f"data:{image['mime']};base64," + base64.b64encode(image["data"]).decode(
        "ascii"
    )


def provider_messages(messages, kind):
    """Convert only user attachments; tool/assistant text stays ordinary text."""
    converted = []
    for message in messages:
        images = message.get("images", [])
        if not images:
            converted.append({k: message[k] for k in ("role", "content")})
            continue
        if message["role"] != "user":
            raise ValueError("Images must belong to a user message.")
        if kind == "openai":
            content = [{"type": "input_text", "text": message["content"]}]
            content.extend(
                {
                    "type": "input_image",
                    "image_url": image["data_url"],
                    "detail": "high",
                }
                for image in images
            )
        else:
            content = [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": image["mime"],
                        "data": image["data_url"].split(",", 1)[1],
                    },
                }
                for image in images
            ]
            content.append({"type": "text", "text": message["content"]})
        converted.append({"role": message["role"], "content": content})
    return converted
