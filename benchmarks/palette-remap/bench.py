"""Run this worker in each Pillow checkout. See README for the paired driver."""

from __future__ import annotations

import cProfile
import hashlib
import io
import json
import platform
import pstats
import sys
from pathlib import Path
from time import perf_counter_ns

import PIL
from PIL import Image


def inputs():
    assert Path(Image.__file__).resolve() == Path("src/PIL/Image.py").resolve()
    fixtures = Path("Tests/images")
    with Image.open(fixtures / "hopper.gif") as f:
        hopper = f.copy()
    with Image.open(fixtures / "chi.gif") as f:
        chi = f.copy()

    def gif(im, optimize=True):
        out = io.BytesIO()
        im.save(out, "GIF", optimize=optimize)
        return out.getvalue()

    def animation():
        with Image.open(fixtures / "chi.gif") as seq:
            out = io.BytesIO()
            seq.save(out, "GIF", save_all=True, optimize=True)
            return out.getvalue()

    reverse = list(reversed(range(256)))
    used = [i for i, count in enumerate(chi.histogram()) if count]
    assert len(used) == 30
    large = hopper.resize((1600, 1200), Image.Resampling.NEAREST)
    gray = large.convert("L")
    tiny = Image.new("P", (1, 1), 0)
    tiny.putpalette(b"\x00\x00\x00\xff\xff\xff")
    small = Image.new("P", (32, 32))
    small.putpalette(hopper.getpalette())
    return {
        "chi_indices": (100, lambda: chi.remap_palette(used)),
        "chi_gif": (15, lambda: gif(chi)),
        "chi_all_frames": (1, animation),
        "chi_no_opt": (15, lambda: gif(chi, False)),
        "hopper_indices": (150, lambda: hopper.remap_palette(reverse)),
        "large_indices": (8, lambda: large.remap_palette(reverse)),
        "large_gray_gif": (1, lambda: gif(gray)),
        "small_32": (500, lambda: small.remap_palette([1, 0])),
        "one_pixel": (500, lambda: tiny.remap_palette([1, 0])),
        "unused_256": (160, lambda: small.remap_palette(reverse)),
    }


def fingerprint(out):
    h = hashlib.sha256()
    if isinstance(out, bytes):
        h.update(out)
    else:
        h.update(out.tobytes())
        h.update(bytes(out.getpalette("RGBA") or ()))
        h.update(repr((out.mode, out.size, out.info)).encode("utf-8"))
    return h.hexdigest()


def measure(n, action):
    t0 = perf_counter_ns()
    for _ in range(n):
        action()
    return (perf_counter_ns() - t0) / n / 1e6


def profile(action):
    p = cProfile.Profile()
    p.enable()
    for _ in range(25):
        action()
    p.disable()
    data = pstats.Stats(p)
    return [
        {"function": fn, "calls": stats[1], "self_ms": round(stats[2] * 1000, 4)}
        for (_, _, fn), stats in sorted(
            data.stats.items(), key=lambda item: -item[1][2]
        )[:10]
    ]


def main():
    cases = inputs()
    if len(sys.argv) > 1 and sys.argv[1] == "profile":
        print(
            json.dumps(
                {k: profile(cases[k][1]) for k in ["large_indices", "chi_gif"]},
                indent=2,
            )
        )
        return
    meta = {
        "python": platform.python_version(),
        "pillow": PIL.__version__,
        "os": platform.system(),
        "machine": platform.machine(),
        "calls": {k: v[0] for k, v in cases.items()},
        "outputs": {k: fingerprint(action()) for k, (_, action) in cases.items()},
    }
    print(json.dumps(meta), flush=True)
    for line in sys.stdin:
        case = line.strip()
        if not case:
            break
        n, action = cases[case]
        print(measure(n, action), flush=True)


if __name__ == "__main__":
    main()
