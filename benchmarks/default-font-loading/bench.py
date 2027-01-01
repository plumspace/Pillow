"""Compare two Pillow source trees with the same installed binary modules."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path


def run(root):
    from importlib.util import find_spec

    binary = Path(find_spec("PIL").origin).parent
    sys.path.insert(0, str(root / "src"))
    import PIL as source

    from_path = Path(source.__file__).resolve().parent
    assert from_path == (root / "src/PIL").resolve()
    source.__path__.append(str(binary))

    start = time.perf_counter_ns()
    from PIL import Image, ImageDraw, ImageFont, features

    imported = time.perf_counter_ns()
    font = ImageFont.load_default()
    loaded = time.perf_counter_ns()
    assert isinstance(font, ImageFont.FreeTypeFont)
    assert Path(ImageFont.__file__).parent.resolve() == from_path
    assert Path(Image.core.__file__).parent.resolve() == binary.resolve()
    assert Path(ImageFont.core.__file__).parent.resolve() == binary.resolve()

    with Image.open(root / "Tests/images/hopper.png") as im:
        picture = im.convert("RGB").resize((320, 240))
        large = picture.resize((1280, 720))

    canvas = Image.new("RGB", (320, 240))
    pen = ImageDraw.Draw(canvas)
    labels = ("bike 0.90", "car 0.87", "person 0.83", "dog 0.72")
    boxes = (
        (8, 16, 139, 93),
        (152, 40, 292, 121),
        (39, 140, 188, 230),
        (199, 145, 316, 215),
    )

    def frame(photo, count, fixed=False):
        # Mirror just the Pillow operations of a bounding-box overlay.
        out = photo.copy()
        default = font if fixed else ImageFont.load_default()
        draw = ImageDraw.Draw(out)
        for i in range(count):
            b = boxes[i]
            draw.rectangle(b, outline="red", width=2)
            draw.text((b[0] + 3, b[1] + 3), labels[i], font=default, fill="white")
        return out.tobytes()

    def measure_labels():
        return [
            pen.textbbox((0, 0), label, font_size=12 + 2 * i)
            for i, label in enumerate(labels)
        ]

    def annotate():
        out = picture.copy()
        draw = ImageDraw.Draw(out)
        for i, label in enumerate(labels):
            position = boxes[i][:2]
            size = 12 + 2 * i
            rect = draw.textbbox(position, label, font_size=size)
            draw.rectangle(rect, fill="black")
            draw.text(position, label, fill="white", font_size=size)
        return out.tobytes()

    # Work per invocation, including output bytes for all frame cases.
    cases = {
        "load": (ImageFont.load_default, 1800),
        "one_box": (lambda: frame(picture, 1), 200),
        "four_boxes": (lambda: frame(picture, 4), 75),
        "large_frame": (lambda: frame(large, 2), 24),
        "sized_labels": (annotate, 48),
        "measure_labels": (measure_labels, 160),
        "fixed_font": (lambda: frame(picture, 1, True), 200),
        "same_draw": (lambda: pen.textbbox((0, 0), labels[0]), 1200),
    }

    elapsed = {"import": imported - start, "first_load": loaded - imported}
    outputs = {}
    for name, (call, n) in cases.items():
        for _ in range(3):
            result = call()
        if isinstance(result, bytes):
            outputs[name] = hashlib.sha256(result).hexdigest()
        elif isinstance(result, (list, tuple)):
            outputs[name] = result
        gc.collect()
        start = time.perf_counter_ns()
        for _ in range(n):
            call()
        elapsed[name] = (time.perf_counter_ns() - start) / n
    assert outputs["one_box"] == outputs["fixed_font"]

    # Verify more sizes, changing one stream without affecting another.
    a, b = ImageFont.load_default(13), ImageFont.load_default(13)
    assert a is not b and a.path is not b.path
    a.path.close()
    assert b.getbbox("overlay") == ImageFont.load_default(13).getbbox("overlay")
    out = hashlib.sha256()
    for size in (None, 1, 5, 9.5, 10, 12, 15, 18, 22, 35, 60):
        f = ImageFont.load_default(size)
        out.update(f.font_bytes)
        for mode in ("L", "RGB", "RGBA"):
            im = Image.new(mode, (240, 96))
            d = ImageDraw.Draw(im)
            for text in ("", "A", "12:34:56", "café", "x\ny"):
                box = d.textbbox((2, 1), text, font=f)
                out.update(repr(box).encode())
                d.text((2, 1), text, font=f, fill="white")
                out.update(im.tobytes())
    outputs["matrix"] = out.hexdigest()
    for size in (0, -4):
        try:
            ImageFont.load_default(size)
        except ValueError as e:
            outputs[str(size)] = str(e)
        else:
            raise AssertionError(size)

    # Excludes native FreeType memory. Counts only new traced Python allocations.
    def memory():
        helper = getattr(ImageFont, "_get_default_font_bytes", None)
        if helper:
            helper.cache_clear()
        gc.collect()
        tracemalloc.start()
        for size in range(10, 42):
            ImageFont.load_default(size)
        gc.collect()
        retained, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return {"retained": retained, "peak": peak}

    return {
        "ns": elapsed,
        "checks": outputs,
        "memory": memory(),
        "pillow": source.__version__,
        "python": platform.python_version(),
        "freetype": features.version("freetype2"),
        "payload": len(font.font_bytes),
    }


def summarize(rows):
    median = statistics.median
    for key in rows[0]["base"]["ns"]:
        a, b = ([row[v]["ns"][key] / 1000 for row in rows] for v in ("base", "change"))
        ratios = [100 * (y / x - 1) for x, y in zip(a, b)]

        def fmt(samples):
            m = median(samples)
            return f"{m:.2f} ± {median(abs(x-m) for x in samples):.2f}"

        print(
            f"{key:14} {fmt(a):>20} {fmt(b):>20} us "
            f"{(median(b)/median(a)-1)*100:+.1f}% "
            f"paired {fmt(ratios)}% wins {sum(r<0 for r in ratios)}/{len(a)}"
        )
    for version in ("base", "change"):
        print(
            version,
            "traced bytes",
            {
                k: median(row[version]["memory"][k] for row in rows)
                for k in ("retained", "peak")
            },
        )


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        print(json.dumps(run(Path(sys.argv[2]).resolve())))
    elif sys.argv[1] == "--read":
        all_rows = []
        for file in sys.argv[2:]:
            all_rows.extend(json.loads(Path(file).read_text(encoding="utf8")))
        assert all(
            row["base"]["checks"]
            == row["change"]["checks"]
            == all_rows[0]["base"]["checks"]
            for row in all_rows
        )
        summarize(all_rows)
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("base", type=Path)
        parser.add_argument("change", type=Path)
        parser.add_argument("output", type=Path)
        parser.add_argument("--pairs", type=int, default=24)
        parser.add_argument("--reverse", action="store_true")
        args = parser.parse_args()
        if args.output.exists():
            sys.exit("Choose a new output path")
        rows = []
        for pair in range(args.pairs):
            order = ["base", "change"]
            if (pair + args.reverse) % 2:
                order.reverse()
            row = {"order": order}
            for v in order:
                path = getattr(args, v).resolve()
                result = subprocess.check_output(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        str(Path(__file__).resolve()),
                        "--worker",
                        str(path),
                    ],
                    cwd=path,
                )
                row[v] = json.loads(result)
            assert row["base"]["checks"] == row["change"]["checks"]
            if rows:
                assert row["base"]["checks"] == rows[0]["base"]["checks"]
            rows.append(row)
            args.output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf8")
        summarize(rows)
