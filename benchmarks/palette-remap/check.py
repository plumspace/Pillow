"""Compare operation results across two Pillow checkouts. Run in each tree."""

from __future__ import annotations

import json
import warnings
from hashlib import sha256
from io import BytesIO
from itertools import product
from pathlib import Path
from random import Random

from PIL import Image


def describe(im):
    return (
        im.mode,
        im.size,
        im.tobytes().hex(),
        im.palette.mode if im.palette else None,
        bytes(im.palette.palette).hex() if im.palette else None,
        tuple(sorted(im.info.items())),
        tuple(im.getpalette("RGBA") or ()),
        (
            None
            if im.mode == "L" and isinstance(im.info.get("transparency"), bytes)
            else im.convert("RGBA").tobytes().hex()
        ),
    )


def digest(value):
    return sha256(repr(value).encode("utf-8")).hexdigest()


def matrix():
    rng = Random(35512)
    maps = [
        [],
        [19],
        [5, 1, 7, 2, 10, 69],
        [1, 0],
        [3, 0, 3, 1],
        list(range(256)),
        list(reversed(range(256))),
        [255, 0, 254, 1],
        [11] * 256,
    ]
    for size in (3, 7, 29, 57, 158, 207, 253):
        maps.append(rng.sample(range(256), size))
    colors = rng.randbytes(1024)
    for mode, wh, source, trans, idx in product(
        ["P", "RGBA", "L"],
        [(0, 0), (1, 1), (2, 7), (17, 19)],
        ["own", "RGB", "RGBA", "short"],
        ["absent", 0, 1, 3, 98, 255, b"\x00\xff"],
        range(len(maps)),
    ):
        dest = maps[idx]
        pixels = bytes(
            [i for i in [0, 1, 2, 3, 5, 7, 11, 255, 254] * 40][: wh[0] * wh[1]]
        )
        im = Image.new("L" if mode == "L" else "P", wh)
        if pixels:
            im.frombytes(pixels)
        if mode != "L":
            im.putpalette(
                colors if mode == "RGBA" else colors[:768],
                "RGBA" if mode == "RGBA" else "RGB",
            )
        im.info["custom"] = [0, 1, 2]
        if trans != "absent":
            im.info["transparency"] = trans
        src = {"own": None, "RGB": colors[:768], "RGBA": colors, "short": colors[:30]}[
            source
        ]
        key = f"{mode}-{wh[0]}x{wh[1]}-{source}-{trans}-{idx}"
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            try:
                before = describe(im)
                result = im.remap_palette(dest, src)
                out = describe(result)
                assert before == describe(im)
                assert result.info["custom"] is not im.info["custom"]
                record = ("ok", digest(out))
            except (IndexError, TypeError, ValueError, OSError) as exc:
                record = (type(exc).__name__, str(exc))
            yield key, (*record, [(w.category.__name__, str(w.message)) for w in seen])


def gifs():
    for name in ["hopper.gif", "chi.gif", "iss634.gif", "hopper.png"]:
        with Image.open(Path("Tests/images") / name) as im, BytesIO() as buf:
            im.save(buf, "GIF", optimize=True)
            data = buf.getvalue()
            with Image.open(BytesIO(data)) as decoded:
                yield name, (sha256(data).hexdigest(), digest(describe(decoded)))


if __name__ == "__main__":
    assert Path(Image.__file__).resolve() == Path("src/PIL/Image.py").resolve()
    print(json.dumps(dict([*matrix(), *gifs()]), separators=(",", ":")))
