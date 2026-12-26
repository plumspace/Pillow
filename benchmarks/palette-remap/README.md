# A direct index lookup in Pillow’s palette remapper

[Base](https://github.com/python-pillow/Pillow/commit/bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc) · [Patch](https://github.com/plumspace/Pillow/commit/b1537b7718c233a144bfdfe981b126822cb9a8c6) · [Changed lines](https://github.com/plumspace/Pillow/compare/bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc...b1537b7718c233a144bfdfe981b126822cb9a8c6)

Pillow’s [GIF writer](https://github.com/python-pillow/Pillow/blob/bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc/src/PIL/GifImagePlugin.py#L525-L582) can reduce the palette to the set of colors in use. `Image.remap_palette` already computes 256 integer output indices. It then copies the source image, installs a temporary grayscale palette and converts the entire image to luminance. The patch uses Pillow’s existing core point operation to apply those 256 entries directly. The final palette and transparency index are still installed separately.

Profiling 25 remaps of a 1,600 × 1,200 indexed image attributed 49.2 ms to native conversion and 5.8 ms to copying on the [baseline](Pillow-base-profile.json). On the [patch](Pillow-patch-profile.json), the point operation took 15.5 ms. A first trial with the public `Image.point` wrapper sped up the larger case but slowed down a 1 × 1 image. That wrapper rounds each table entry. All entries are already integer indices here.

## Results

The first frame of [chi.gif](https://github.com/python-pillow/Pillow/blob/bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc/Tests/images/chi.gif) uses 30 colors at 320 × 240. Saving this frame with palette optimization enabled took **0.358 → 0.280 ms**, lower in all 66 pairs. The full 31-frame read and write varied between runs and does not show a consistent gain. Saving the first frame without optimization bypasses the changed path.

Times are milliseconds per call, shown as median ± median absolute deviation across 66 pairs. Changes compare the two pooled medians. Negative percentages indicate a shorter time. The final column follows the order of the four runs below.

| Workload | Original ms | Patch ms | Time change | Faster pairs | Individual runs |
| --- | ---: | ---: | ---: | ---: | ---: |
| chi_indices | 0.09711 ± 0.00182 | 0.02653 ± 0.00052 | -72.7% | 66/66 | -72.9%, -72.4%, -74.2%, -72.4% |
| chi_gif | 0.35817 ± 0.01079 | 0.28038 ± 0.00514 | -21.7% | 66/66 | -21.6%, -26.6%, -25.8%, -20.6% |
| chi_all_frames | 50.05370 ± 4.21070 | 49.20640 ± 4.61950 | -1.7% | 53/66 | +1.5%, +2.8%, -6.7%, -4.4% |
| chi_no_opt | 0.21545 ± 0.00282 | 0.21716 ± 0.00343 | +0.8% | 29/66 | -2.7%, +0.3%, +0.8%, -1.3% |
| hopper_indices | 0.04813 ± 0.00095 | 0.03155 ± 0.00131 | -34.4% | 66/66 | -38.2%, -36.3%, -21.5%, -36.1% |
| large_indices | 2.29217 ± 0.05200 | 0.60463 ± 0.01617 | -73.6% | 66/66 | -73.5%, -73.1%, -73.1%, -73.7% |
| large_gray_gif | 12.02415 ± 0.21380 | 10.37685 ± 0.19065 | -13.7% | 66/66 | -14.5%, -14.5%, -14.3%, -13.9% |
| small_32 | 0.01132 ± 0.00019 | 0.00595 ± 0.00015 | -47.4% | 66/66 | -48.1%, -43.9%, -46.8%, -47.8% |
| one_pixel | 0.00905 ± 0.00014 | 0.00546 ± 0.00014 | -39.7% | 66/66 | -42.3%, -33.9%, -38.7%, -39.4% |
| unused_256 | 0.03256 ± 0.00057 | 0.02721 ± 0.00139 | -16.4% | 48/66 | -17.9%, -17.9%, +3.0%, -18.1% |

- `chi_indices` remaps the first frame to the 30 used colors. `chi_gif` writes that frame to a new BytesIO. `chi_no_opt` disables optimization. `chi_all_frames` also includes opening, decoding and saving the entire animation.
- `hopper_indices` reverses all indices of the 128 × 128 [hopper.gif](https://github.com/python-pillow/Pillow/blob/bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc/Tests/images/hopper.gif) fixture. `large_indices` uses the same image resized with nearest-neighbor sampling before timing. `large_gray_gif` writes the enlarged image after converting to L outside the timer.
- `small_32` and `one_pixel` use a two-entry map. `unused_256` uses a 256-entry reversal on a 32 × 32 single-color image. One of its four runs got slower.
- The direct microbenchmark and the end-to-end writer overlap. Their percentages should not be combined. No timing here measures a third-party app.

## Measurement and verification

Windows x64, AMD Ryzen 5 7600, CPython 3.11.9, Pillow 13.1.0.dev0. Both worktrees used the same native modules built from the base with MSVC, libjpeg-turbo 3.2.2 and zlib-ng 2.3.3. The patch changes Python code only. The local workers ran with restricted file and network access. The machine was shared.

Two resident processes, one for each tree, warmed up each workload twice. The order of the two versions alternated on each pair. A reversed run also reversed the workload order. Samples within a worker share that process. We timed batches using `perf_counter_ns` and divided by the call count in each JSON file. The original 15-pair runs were followed by two 18-pair repeats because the animation varied between runs.

1. [15 pairs, original order](forward.json)
2. [15 pairs, reversed](reverse.json)
3. [18 pairs, reversed](repeat-reverse.json)
4. [18 pairs, original order](repeat-forward.json)

Both versions produced the same output fingerprints across all ten timed workloads. [check.py](check.py) compared 5,376 combinations of mode, dimensions, source palette, transparency and index mapping plus four GIF encodes and decodes. The checks include missing indices, duplicate destinations, caller-supplied palettes, input preservation, RGBA values and warnings. All 5,380 records matched. The script uses the upstream fixtures in place. It prints a JSON object for comparison.

- Self-test passed 59 checks on both versions. The focused image, palette, GIF, conversion and point modules passed 441 tests on the base and 444 on the patch, with six skipped each.
- A broader run excluding desktop capture, GUI, window and command-line tests passed 4,436 on the base and 4,439 on the patch, with 913 skips and four expected failures on each. Both failed `Tests/test_file_wmf.py::test_load_set_dpi` with the same mean pixel difference, 2.5883 against a tolerance of 2.1. That Windows drawing test does not call the palette remapper.
- Black and Ruff passed on the changed Python files. The test for byte-valued transparency caught a dropped warning in the prototype.

## Rerun

Use Python 3.11+ and a Pillow build environment. Run the commands in a fresh directory. Follow the [Pillow build instructions](https://github.com/python-pillow/Pillow/blob/bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc/docs/installation/building-from-source.rst) for your platform. Build the native extensions in both worktrees so each has an importable `src/PIL`. No generated images are required.

```sh
git clone --single-branch --branch codex/benchmark-palette-remap https://github.com/plumspace/Pillow.git measurements
git -C measurements worktree add --detach ../base bdb90fd209a0e2cbbb82f55c7d2edcd22a68ccdc
git -C measurements worktree add --detach ../patch b1537b7718c233a144bfdfe981b126822cb9a8c6
python3 -m pip install setuptools pybind11 wheel pytest
(cd base && python3 setup.py build_ext --inplace)
(cd patch && python3 setup.py build_ext --inplace)
study=measurements/benchmarks/palette-remap
python3 "$study/run.py" base patch local-forward.json --rounds 15
python3 "$study/run.py" base patch local-reverse.json --rounds 15 --reverse
python3 "$study/run.py" base patch local-repeat-reverse.json --rounds 18 --reverse
python3 "$study/run.py" base patch local-repeat-forward.json --rounds 18
python3 "$study/summary.py"
for tree in base patch
do
  (cd "$tree" && PYTHONPATH=src python3 "../$study/check.py") > "$tree-outputs.json"
  (cd "$tree" && PYTHONPATH=src python3 "../$study/bench.py" profile) > "$tree-profile.json"
done
cmp base-outputs.json patch-outputs.json
```

[summary.py](summary.py) reads the four archived JSON files next to it. To summarize your own run, place a copy of the script next to your four results and remove the `local-` prefix from their filenames.

Code, benchmarks and prose prepared with OpenAI Codex assistance.
