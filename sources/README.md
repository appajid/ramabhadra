# Ramabhadra sources

Editable sources for Ramabhadra with additional weights, ready for a type designer.

| File | What |
|---|---|
| `Ramabhadra-Regular.ufo` | the published Ramabhadra (version 1.0.5, 830 units per em), glyph for glyph |
| `Ramabhadra-Thin.ufo` | the lightest master, derived from the Regular by proportional stroke thinning |
| `Ramabhadra.designspace` | the weight axis 100-400 and the named instances |
| `config.yaml` | the build, for [gftools builder](https://github.com/googlefonts/gftools) |
| `marked-glyphs.tsv` | the glyphs that need a designer's attention (also colour-marked in the Thin master) |
| `features.fea` (in each UFO) | the Telugu shaping rules (GSUB), the same in both masters |

## Opening the sources

Open `Ramabhadra.designspace` (or the two UFOs) in any editor that reads UFO and designspace:
FontLab, Glyphs (through its UFO / designspace import), RoboFont or FontForge.

The two masters are **point-compatible**: every glyph has the same contours, points and point
types in both, so the editor can interpolate every weight in between. Keep them compatible when
editing (add or remove a point in both masters, never in one).

The outlines are TrueType (quadratic) curves, as in the published font. Editors that work in
cubic curves can convert on import; then keep both masters in the same curve type.

## Weights (provisional names)

The published style stays **Regular 400**, unchanged. The new styles are lighter:

| Style | wght | Stroke (vs Regular) | Designspace location |
|---|---|---|---|
| Thin | 100 | 0.47 (master) | 46.5 |
| ExtraLight | 200 | 0.64 | 63 |
| Light | 300 | 0.81 | 80 |
| Regular | 400 | 1.0 (master) | 100 |

The designspace location is the stroke width in percent of the Regular. Names and the mapping
are provisional until agreed.

## Marked glyphs (the Thin master)

71 of 1235 glyphs are colour-marked; `marked-glyphs.tsv` lists them with what to do.

| Mark | Count | Meaning | What to do |
|---|---|---|---|
| yellow | 52 | full weight, but the thinning left a tiny speck (under 60 units^2, invisible at text sizes) | remove the speck |
| orange | 14 | thinned less than the rest (0.2-0.9 of the full amount), because full thinning broke a joint | thin it to match its neighbours; check the joint |
| red | 5 | the original shape: these glyphs are drawn as overlapping or touching shapes that come apart when thinned (the gha and cha below-base forms, kha-ra-i) | draw the thin form |

Every other glyph was checked automatically: no part vanishes, splits, merges or crosses itself.

## Building

```
pip install gftools
gftools builder sources/config.yaml
```

This writes `fonts/variable/Ramabhadra[wght].ttf` and the hinted statics in `fonts/ttf/`.

## Verified (2026-11-28)

- The variable font at wght 400 has the same outlines (points and contour direction), advance
  widths and shaping as the published Ramabhadra-Regular.ttf; the shaping rules give identical
  results on 12,338 Telugu test strings (every character, every consonant with every vowel sign,
  every consonant pair with a virama, triple conjuncts, sentences).
- `features.fea` is the published GSUB rule for rule. Three repeated ligature rules in the
  published font can never apply (the first match wins); they are kept as comments.
- Google Fonts' checker (fontbakery, `googlefonts` profile): every outline and OpenType check
  passes. Open: the copyright notice format ("The Ramabhadra Project Authors") and the GF Latin
  Core glyph set.

## How the Thin master was made

`weights/scripts/export_sources.py` (see `weights/README.md`) measures every outline point's
local stroke thickness and moves the point inward by a fixed share of it, so thick strokes lose
more than thin joins. Run it again only before design work starts: it rewrites both masters.
