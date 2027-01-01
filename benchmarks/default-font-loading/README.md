# Reusing Pillow's embedded font data

Measuring and drawing four labels on a 320×240 RGB image took 1.189 ms per frame with the change and 1.357 ms on main. Both versions produced identical pixel bytes. The first font load still decodes the font. Loading it just once and passing the font object explicitly remains a good choice when possible.

## Why measure this?

[ImageDraw._getfont](https://github.com/python-pillow/Pillow/blob/348a2eef5b5d4e77770ed74f363ff81fc2ee1341/src/PIL/ImageDraw.py#L130-L134) calls `load_default` whenever a size is specified without an explicit font. Measuring and drawing four labels this way loads eight fonts. A second workflow follows the Pillow portion of [torchvision's bounding box helper](https://github.com/pytorch/vision/blob/4174d08e42fb04453a373a1208bb086913347adf/torchvision/utils.py#L373-L411), which loads the default once for each image with boxes when the caller omits the font.

I investigated the embedded font after reading the code. [Pillow #6618](https://github.com/python-pillow/Pillow/issues/6618) describes the wider cost of rendering dynamic overlays with other fonts. It did not report this particular bottleneck. In a separate cProfile run over 1,000 two-label images, 1,000 Base64 decodes used about 19 ms out of 338 ms. These measurements cover Pillow operations only. They exclude model inference, tensor conversion, disk I/O and video encoding.

[Patch](https://github.com/plumspace/Pillow/commit/a1f9dc89594aa75c846f82581570c2abda689a17) against [348a2eef](https://github.com/python-pillow/Pillow/commit/348a2eef5b5d4e77770ed74f363ff81fc2ee1341) caches one immutable 12,676-byte payload on demand. Each call still builds its own stream and FreeType font. Concurrent cold calls can each decode the data before the cache fills.

## Results

Microseconds per call, median ± median absolute deviation over 32 fresh processes per version. Change compares the two medians. The last column counts pairs in which the changed version took less time.

| Workload | Main, µs | Change, µs | Time change | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| Import Image, ImageDraw, ImageFont and features | 35297.95 ± 504.70 | 35374.75 ± 439.90 | +0.2% | 17/32 |
| First default font load | 80.60 ± 2.80 | 82.55 ± 2.35 | +2.4% | 15/32 |
| Repeated default font load | 23.29 ± 0.33 | 5.08 ± 0.07 | −78.2% | 32/32 |
| One box and label, one load per frame | 330.07 ± 8.34 | 309.31 ± 7.28 | −6.3% | 29/32 |
| Four boxes and labels, one load per frame | 533.92 ± 13.59 | 510.78 ± 7.63 | −4.3% | 27/32 |
| Two boxes and labels, 1280×720 | 1330.41 ± 19.58 | 1301.23 ± 21.98 | −2.2% | 22/32 |
| Four sizes, measure and paint labels | 1356.58 ± 15.13 | 1188.78 ± 16.04 | −12.4% | 30/32 |
| Four sizes, measure only | 492.69 ± 4.60 | 412.16 ± 3.82 | −16.3% | 31/32 |
| One box, preloaded font | 113.11 ± 4.35 | 113.71 ± 2.93 | +0.5% | 18/32 |
| One textbbox, same Draw and no size | 20.44 ± 0.20 | 20.49 ± 0.27 | +0.2% | 15/32 |

Each pair runs in sequence. Order alternates AB/BA in [forward.json](forward.json) and BA/AB in [reverse.json](reverse.json), each with 16 pairs. Import and first load run once per worker. Other cases have three warm-ups and one timed batch per worker. Frame measurements include copying the resized [Pillow test image](https://github.com/python-pillow/Pillow/blob/348a2eef5b5d4e77770ed74f363ff81fc2ee1341/Tests/images/hopper.png) and exporting raw RGB bytes. The four-size batch averages 48 frames per worker. Each frame measures four labels at 12, 14, 16 and 18 pixels, paints their backgrounds and draws the text. The two runs reduced this time by 12.3% and 12.6% respectively. The median paired change across all 32 pairs was −12.56%.

The first load and the two controls show no clear improvement. The 1280×720 result is small relative to its spread. A separate tracemalloc pass after clearing the cache, loading 32 sizes and collecting garbage found 12,869 extra retained Python bytes. Peak traced bytes rose from 26,897 to 27,057. This excludes native allocations.

## Reproduction

Windows x64, Ryzen 5 7600, CPython 3.11.9, FreeType 2.15.0. Both trees supplied their own Python sources and used identical extension modules from the December 30 [Pillow nightly](https://github.com/python-pillow/Pillow/actions/runs/52657072169) for Windows AMD64. The wheel was `pillow-13.1.0.dev0-cp311-cp311-win_amd64.whl` with SHA-256 `1185413b6516c286223f382c81bd51e7e8a77c9d5945633678ced8960aa18be1`. The [nightly index](https://pypi.anaconda.org/scientific-python-nightly-wheels/simple/pillow/) rotates builds. Check the checksum before comparing. Another option is to build one wheel from the baseline with FreeType support and use it for both trees. Record the new build details.

Run [bench.py](bench.py) from outside the checkouts in a fresh environment with that wheel installed. The script checks the source and extension locations. Save results to new paths.

```sh
git clone --no-checkout https://github.com/plumspace/Pillow.git baseline
git -C baseline checkout --detach 348a2eef5b5d4e77770ed74f363ff81fc2ee1341
git -C baseline worktree add --detach ../changed a1f9dc89594aa75c846f82581570c2abda689a17
python -I -B bench.py baseline changed run1.json --pairs 16
python -I -B bench.py baseline changed run2.json --pairs 16 --reverse
python -I -B bench.py --read run1.json run2.json
```

## Checks and limits

- Both versions matched on frame hashes, measurements and invalid size errors. An additional digest covers the font bytes, bounding boxes and cumulative pixels across 11 size arguments, three image modes and five strings. Closing one font's stream did not affect another.
- The regression test fails with the original code. selftest passed all 59 checks on both sides. Seven font and drawing test files passed 574 tests before and 575 after, with 223 skips and one expected failure each. This includes the bitmap fallback without FreeType. RAQM was unavailable.
- A broader local headless run passed 5,102 tests before and 5,103 after, with 301 skips, three expected failures and the same three failures on each side. The two missing tile dimension checks used binaries predating [the TIFF change](https://github.com/python-pillow/Pillow/pull/11191). The WMF DPI test reported the same 2.5883 pixel difference against a tolerance of 2.1. Seven desktop, Qt and subprocess test files were excluded. Ruff 0.17.6 and Black 26.12.0 passed on the changed files.
- OpenAI Codex (GPT-6) identified this opportunity during a search for practical performance improvements, implemented the patch, ran the experiments and drafted this note.
