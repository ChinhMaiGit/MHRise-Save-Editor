"""RE Engine .tex (version 28, single image) -> PIL image. Needs Pillow (only to build the cache)."""

import io
import struct


class TexError(Exception):
    """The file is not a texture this converter understands."""


def tex_to_image(raw):
    try:
        from PIL import Image
    except ImportError as error:
        raise TexError("Pillow is needed to convert textures (icons are skipped without it)") from error
    if raw[:4] != b"TEX\x00":
        raise TexError("not a TEX file")
    width, height = struct.unpack_from("<HH", raw, 8)
    dxgi = struct.unpack_from("<I", raw, 0x10)[0]
    offset, _, size = struct.unpack_from("<QII", raw, 0x28)
    data = raw[offset:offset + size]
    if len(data) != size:
        raise TexError("texture data is cut short")
    header = b"DDS " + struct.pack("<7I", 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, height, width, size, 0, 1)
    header += bytes(44) + struct.pack("<II4sI", 32, 4, b"DX10", 0) + bytes(16)
    header += struct.pack("<5I", 0x1000, 0, 0, 0, 0) + struct.pack("<5I", dxgi, 3, 0, 1, 0)
    try:
        return Image.open(io.BytesIO(header + data)).convert("RGBA")
    except (NotImplementedError, OSError) as error:
        raise TexError(f"cannot decode texture format {dxgi}: {error}") from error
