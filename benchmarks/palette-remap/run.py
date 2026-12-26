"""Drive two worker interpreters, changing which one goes first each round."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from statistics import median


def run(before, after, rounds, reverse, short):
    workers = {}
    script = Path(__file__).resolve().with_name("bench.py")
    try:
        meta = {}
        for key, root in [("base", before), ("patch", after)]:
            cmd = [sys.executable, "-s", "-B", "-X", "utf8", "-u"]
            cmd += [
                "-c",
                'import runpy,sys;sys.path.insert(0,"src");runpy.run_path(sys.argv[1],run_name="__main__")',
                str(script),
            ]
            p = subprocess.Popen(
                cmd, cwd=root, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE
            )
            workers[key] = p
            meta[key] = json.loads(p.stdout.readline())
        assert meta["base"] == meta["patch"], "Environment or results differ"
        order = ["patch", "base"] if reverse else ["base", "patch"]
        out = {"environment": meta["base"], "order": order, "warmup": 2, "ms": {}}
        cases = list(meta["base"]["calls"])
        if short:
            cases = [k for k in cases if k not in ["chi_all_frames", "large_gray_gif"]]
        if reverse:
            cases.reverse()
        for name in cases:
            samples = out["ms"][name] = {"base": [], "patch": []}
            for i in range(-2, rounds):
                for key in order if i % 2 == 0 else order[::-1]:
                    p = workers[key]
                    p.stdin.write(name + "\n")
                    p.stdin.flush()
                    value = float(p.stdout.readline())
                    if i >= 0:
                        samples[key].append(value)
            a, b = map(median, samples.values())
            print(f"{name:20} {a:10.5f} → {b:10.5f}   {(b/a-1)*100:+6.1f}%", flush=True)
        return out
    finally:
        for p in workers.values():
            p.stdin.close()
            p.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("patch", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--rounds", type=int, default=15)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--short", action="store_true")
    a = parser.parse_args()
    record = run(a.base, a.patch, a.rounds, a.reverse, a.short)
    a.out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
