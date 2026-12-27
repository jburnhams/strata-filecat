"""A Display P3 photo's thumbnail is in sRGB."""

import io
import struct

from PIL import Image

from filecat import thumbs


def srgb_curve(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def profile(colorants: tuple[tuple[float, float, float], ...], gamma: float | None = None) -> bytes:
    """A minimal matrix ICC profile: the given primaries, with a plain gamma or (None) sRGB's curve as a table."""

    def xyz(x: float, y: float, z: float) -> bytes:
        return b"XYZ \0\0\0\0" + struct.pack(">3i", *(round(v * 65536) for v in (x, y, z)))

    if gamma:
        curve = b"curv\0\0\0\0" + struct.pack(">IH", 1, round(gamma * 256))
    else:
        curve = b"curv\0\0\0\0" + struct.pack(
            ">I1024H", 1024, *(round(srgb_curve(i / 1023) * 65535) for i in range(1024))
        )
    desc = b"desc\0\0\0\0" + struct.pack(">I", 3) + b"XY\0" + bytes(78)
    tags = [(b"desc", desc), (b"wtpt", xyz(0.9642, 1.0, 0.8249))]
    tags += [(n, xyz(*c)) for n, c in zip((b"rXYZ", b"gXYZ", b"bXYZ"), colorants, strict=True)]
    tags += [(n, curve) for n in (b"rTRC", b"gTRC", b"bTRC")]
    offset, table, body = 128 + 4 + 12 * len(tags), b"", b""
    for name, data in tags:
        data += bytes(-len(data) % 4)
        table += name + struct.pack(">II", offset + len(body), len(data))
        body += data
    head = bytearray(128)
    head[0:4] = struct.pack(">I", offset + len(body))
    head[8:12] = struct.pack(">I", 0x02400000)
    head[12:24] = b"mntrRGB XYZ "
    head[36:40] = b"acsp"
    head[68:80] = struct.pack(">3i", 63190, 65536, 54061)
    return bytes(head) + struct.pack(">I", len(tags)) + table + body


P3 = ((0.5151, 0.2412, -0.0011), (0.2920, 0.6922, 0.0419), (0.1571, 0.0666, 0.7841))  # D50-adapted colorants


def test_a_display_p3_photo_gets_an_srgb_thumbnail(tmp_path):
    for name, extra in (("p3.jpg", {"icc_profile": profile(P3)}), ("plain.jpg", {})):
        Image.new("RGB", (64, 48), (200, 100, 60)).save(tmp_path / name, quality=95, **extra)
    wide, plain = (
        Image.open(io.BytesIO(thumbs.render(str(tmp_path / n), 320, False))) for n in ("p3.jpg", "plain.jpg")
    )
    assert wide.getpixel((32, 24))[0] - plain.getpixel((32, 24))[0] > 5  # redder
    assert "icc_profile" not in wide.info
