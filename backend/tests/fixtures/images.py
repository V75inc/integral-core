"""Small, valid local fixtures for MIME and size checks."""

from io import BytesIO

from PIL import Image


def png_bytes() -> bytes:
    # A magic prefix alone can be identified as plain text on some platforms.
    stream = BytesIO()
    Image.new("RGB", (2, 2), color="white").save(stream, format="PNG")
    return stream.getvalue()
