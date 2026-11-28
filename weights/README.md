# weights/ - tools for Ramabhadra's additional weights

Ramabhadra has a single weight. These tools derive lighter weights from its original
outlines by **proportional stroke thinning**: every outline point moves into the stroke by
a fixed share of the local stroke thickness, so thick strokes lose more than thin joins,
the letterforms keep their shape and no joint breaks. Every glyph is checked (no part may
vanish, split, merge or cross itself), and the OpenType layout (GSUB) is unchanged, so every
weight shapes exactly like the original.

| Path | What |
|---|---|
| `tools/raifonts/` | the library: thickness measurement, thinning, checks, naming, hinting, proofs |
| `scripts/build_family.py` | builds all weights from `families/ramabhadra/family.toml` |
| `scripts/export_sources.py` | writes the editable sources in `../sources/`: the Regular and Thin UFO masters (point-compatible), the designspace and the shaping rules as `features.fea` |
| `scripts/preview_pdf.py` | a vector PDF preview of every weight: all characters, guninthalu, vattu forms, text |
| `scripts/calibrate.py` | measures weight targets on multi-weight Telugu reference families |
| `scripts/dev/` | debugging tools for single glyphs |
| `families/ramabhadra/` | the family settings and the source used (the published `Ramabhadra-Regular.ttf`) |

Build (from this folder):

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt      (Windows; .venv/bin/python elsewhere)
.venv\Scripts\python -I scripts\build_family.py families\ramabhadra
```

The editable sources are in [`../sources/`](../sources/README.md) and the built fonts in `../fonts/`.
Preview: [`../documentation/Ramabhadra-weights-preview.pdf`](../documentation/Ramabhadra-weights-preview.pdf)
(every Telugu character, the full guninthalu table and the vattu forms in each weight, sentences,
numerals and Latin). Weight names are provisional.

Tools by Rajesh Yukta (RAi Works), developed with the help of an AI assistant (Claude, by
Anthropic). License: SIL Open Font License 1.1, as the rest of the repository.
