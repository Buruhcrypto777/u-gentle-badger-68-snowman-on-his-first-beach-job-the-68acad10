# Snowman on His First Beach Job: The Melting Ice Cream Seller

[![make.fun](https://make.fun/badge/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10.svg)](https://make.fun/bounty/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10?utm_source=github&utm_medium=readme) [![rank](https://make.fun/badge/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10/Buruhcrypto777/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10/rank.svg)](https://make.fun/bounty/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10?utm_source=github&utm_medium=readme) [![reward](https://make.fun/badge/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10/Buruhcrypto777/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10/reward.svg)](https://make.fun/bounty/u-gentle-badger-68-snowman-on-his-first-beach-job-the-68acad10?utm_source=github&utm_medium=readme)

A cheerful snowman has taken a summer job selling ice cream on the beach.
His striped umbrella carefully shades the cart — the merchandise must not
melt — while he stands in the full blaze of the sun, waving hello and
proudly offering a two-scoop cone. He is absolutely fine, he insists, even
though his carrot nose is wilting, melt-water drips from his chin and
belly, his straw hat is sliding sideways, sweat drops are flying, heat
shimmers over his head, and a puddle is spreading around his base. A small
crab watches in disbelief.

## How it is made

Everything is drawn procedurally by `main.py` using only the Python
standard library — no Pillow, no numpy, no image assets, no fonts. The
scene is authored in a 1024×1024 space, rasterised at twice that size into
a raw pixel buffer with a small hand-written canvas (scanline ellipses and
polygons, capsule strokes, Bézier curves, teardrop drips, scalloped
umbrella valance, seeded speckles), box-downsampled for anti-aliased
edges, and encoded as a PNG by hand with `zlib` and `struct`.

The result is deterministic: repeated runs produce byte-identical output.

## Running

```sh
python3 main.py
```

Writes `entry.png` (1024×1024) to `$OUTPUT_DIR` when that variable is
set, otherwise to `/output/entry.png`.
