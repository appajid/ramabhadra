"""Build every weight of a family from its family.toml.

    .venv\\Scripts\\python -I scripts\\build_family.py families\\ramabhadra
    options: --weights 300,500   only these derived weights (the source weight is always rebuilt)
             --no-hint           skip ttfautohint (faster, for trying parameters)
             --no-proofs         skip the proof images

Writes fonts/ttf/*.ttf, fonts/webfonts/*.woff2, proofs/*.png and BUILD-REPORT.md
inside the family folder.
"""
from __future__ import annotations

import argparse
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from fontTools.ttLib import TTFont  # noqa: E402

from raifonts import derive, hinting, naming, prepare, proof, thickcache  # noqa: E402
from raifonts.naming import WEIGHT_NAMES  # noqa: E402

SAMPLES = {
    "sentence": "తెలుగు భాష తియ్యనైనది. అక్షరాలు అందంగా ఉండాలి, చదవడానికి సులువుగా ఉండాలి.",
    "letters": "అ ఆ ఇ ఈ ఉ ఊ ఋ ఎ ఏ ఐ ఒ ఓ ఔ క ఖ గ ఘ ఙ చ ఛ జ ఝ ఞ ట ఠ డ ఢ ణ త థ ద ధ న ప ఫ బ భ మ య ర ల వ శ ష స హ ళ ఱ",
    "signs": "కా కి కీ కు కూ కృ కె కే కై కొ కో కౌ కం కః గా గి గీ గు గూ గె గే గై గొ గో గౌ",
    "conjuncts": "క్ష స్త్రీ ప్రజ్ఞ శ్రీకృష్ణ ద్వారం సమ్మేళనం అభ్యర్థి రాష్ట్రం స్వాతంత్ర్యం విద్యార్థులు",
    "latin": "Ramabhadra 0123456789 The quick brown fox jumps over the lazy dog.",
}


def log(msg: str) -> None:
    print(msg, flush=True)


def finish(font: TTFont, cfg: dict, weight: int, weights: list[int], hint: bool) -> TTFont:
    naming.drop_build_noise(font)
    hinting.strip(font)
    naming.apply_names(font, cfg["family"], weight, weights)
    if hint:
        font = hinting.autohint(font, cfg["hinting"])
    return font


def save(font: TTFont, fam_dir: Path, cfg: dict, weight: int) -> Path:
    base = f"{cfg['family']['ps_name']}-{WEIGHT_NAMES[weight]}"
    ttf = fam_dir / "fonts" / "ttf" / f"{base}.ttf"
    web = fam_dir / "fonts" / "webfonts" / f"{base}.woff2"
    ttf.parent.mkdir(parents=True, exist_ok=True)
    web.parent.mkdir(parents=True, exist_ok=True)
    font.flavor = None
    font.save(ttf)
    w = TTFont(ttf)
    w.flavor = "woff2"
    w.save(web)
    log(f"  wrote {ttf.relative_to(fam_dir)} ({ttf.stat().st_size // 1024} KB), {web.name} ({web.stat().st_size // 1024} KB)")
    return ttf


def proofs(fam_dir: Path, files: dict[int, Path]) -> None:
    rs = [(w, proof.Renderer(p)) for w, p in sorted(files.items())]
    out = fam_dir / "proofs"
    for key, px in (("sentence", 40), ("letters", 34), ("signs", 34), ("conjuncts", 40), ("latin", 30)):
        rows = [(f"{w} {WEIGHT_NAMES[w]}", r.line(SAMPLES[key], px)) for w, r in rs]
        proof.sheet(rows, out / f"{key}.png")
    words = SAMPLES["sentence"].replace(".", "").replace(",", "").split()
    rows = [("mixed weights", proof.mixed_line(rs, words, 56))]
    proof.sheet(rows, out / "mixed-weights.png")
    big = [(f"{w}", r.line("గ క్ష శ్రీ మ", 150)) for w, r in rs]
    proof.sheet(big, out / "large.png", label_w=60)
    log(f"  proofs in {out.relative_to(fam_dir)}")


def family_win_metrics(files: dict[int, Path], src_os2) -> tuple[int, int]:
    """One Windows clipping box for the whole family, covering every weight.

    Line spacing comes from the typo metrics (USE_TYPO_METRICS), which stay as
    the source has them, so this only prevents clipping.
    """
    asc, desc = src_os2.usWinAscent, src_os2.usWinDescent
    for p in files.values():
        head = TTFont(p)["head"]
        asc, desc = max(asc, head.yMax), max(desc, -head.yMin)
    for p in files.values():
        f = TTFont(p)
        os2 = f["OS/2"]
        if (os2.usWinAscent, os2.usWinDescent) != (asc, desc):
            os2.usWinAscent, os2.usWinDescent = asc, desc
            f.save(p)
            web = p.parent.parent / "webfonts" / (p.stem + ".woff2")
            w = TTFont(p)
            w.flavor = "woff2"
            w.save(web)
    return asc, desc


def report_md(cfg: dict, reports: list[derive.Report], metrics: dict, merged: list[str], elapsed: float) -> str:
    lines = [f"# Build report - {cfg['family']['name']}", "",
             f"Source: `{cfg['source']['file']}` (sha256 `{cfg['source']['sha256'][:16]}...`), "
             f"used as weight {cfg['source']['weight']}.", "",
             "Merged/closed before thinning (derived weights only; the Bold keeps the upstream outlines): "
             + (", ".join(f"`{n}`" for n in merged) or "none") + ".", "",
             "| weight | stroke target | stroke measured | width target | width measured | rx | ry | sx | cleaned | reconnected | thinned less | unchanged |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    targets = {w["value"]: w for w in cfg["weight"]}
    for r in reports:
        t = targets[r.weight]
        p = r.plan
        lines.append(f"| {r.weight} | {t['stroke']} | {r.measured_stroke:.3f} | {t['width']} | "
                     f"{r.measured_width:.3f} | {p.rx:.3f} | {p.ry:.3f} | {p.sx:.3f} | {len(r.cleaned)} | "
                     f"{len(r.reconnected)} | {len(r.weakened)} | {len(r.unchanged)} |")
    lines += ["", "Cleaned = tiny offset debris removed (outline rebuilt); reconnected = parts that thinning "
              "separated were rejoined with the source's own ink at the joint; thinned less = glyph "
              "could not be thinned fully without breaking, so it was thinned at the strength shown.", ""]
    for r in reports:
        if r.weakened or r.unchanged or r.final_census_changed or r.reconnected:
            lines.append(f"## {r.weight}")
            if r.reconnected:
                lines.append("Reconnected: " + ", ".join(f"`{n}`" for n in r.reconnected))
            if r.weakened:
                lines.append("Thinned less: " + ", ".join(f"`{n}` ({s:.1f})" for n, s in sorted(r.weakened.items())))
            if r.unchanged:
                lines.append("Unchanged (source outline kept): " + ", ".join(f"`{n}`" for n in r.unchanged))
            if r.final_census_changed:
                lines.append("Pieces changed after rounding: " + ", ".join(f"`{n}`" for n in r.final_census_changed))
            lines.append("")
    lines.append("## Vertical extents")
    for w, (lo, hi) in sorted(metrics["extents"].items()):
        lines.append(f"- {w}: yMin {lo}, yMax {hi} (win metrics -{metrics['win'][1]} / {metrics['win'][0]})")
    lines.append(f"\nBuild time {elapsed / 60:.1f} min.")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("family")
    ap.add_argument("--weights")
    ap.add_argument("--no-hint", action="store_true")
    ap.add_argument("--no-proofs", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    fam_dir = Path(a.family).resolve()
    cfg = tomllib.loads((fam_dir / "family.toml").read_text(encoding="utf-8"))
    upstream = fam_dir / cfg["source"]["file"]
    if thickcache.sha256(upstream) != cfg["source"]["sha256"]:
        sys.exit(f"source checksum does not match family.toml: {upstream}")
    src = ROOT / "build" / "cache" / f"prepared-{cfg['family']['ps_name']}-{cfg['source']['sha256'][:16]}.ttf"
    close = cfg.get("prepare", {}).get("close", {})
    merged = prepare.prepare(upstream, src, close)
    log(f"prepared source (derived weights only): {len(merged)} glyphs merged/closed: {', '.join(merged)}")
    font = TTFont(src)
    cmap = font.getBestCmap()
    calib_names = [cmap[c] for lo, hi in cfg["calibration"]["codepoints"] for c in range(lo, hi + 1) if c in cmap]
    rho = thickcache.load_or_measure(src, ROOT / "build" / "cache", cfg["calibration"]["rho_cap"], log)
    deriver = derive.Deriver(font, rho, calib_names, cfg["calibration"]["top_keep"], log)

    src_weight = cfg["source"]["weight"]
    all_weights = sorted([w["value"] for w in cfg["weight"]] + [src_weight])
    wanted = {int(x) for x in a.weights.split(",")} if a.weights else None
    files: dict[int, Path] = {}
    reports = []
    extents = {}
    for w in cfg["weight"]:
        if wanted and w["value"] not in wanted:
            continue
        spec = derive.WeightSpec(**w)
        log(f"weight {spec.value}: calibrating")
        plan = deriver.calibrate(spec)
        log(f"weight {spec.value}: deriving all glyphs")
        glyphs, rep = deriver.derive(spec, plan)
        log(f"  stroke {rep.measured_stroke:.3f} (target {spec.stroke}), width {rep.measured_width:.3f} "
            f"(target {spec.width}); cleaned {len(rep.cleaned)}, reconnected {len(rep.reconnected)}, thinned less {len(rep.weakened)}, "
            f"unchanged {len(rep.unchanged)}")
        out = TTFont(src)
        derive.write_weight(out, glyphs, plan.sx)
        out = finish(out, cfg, spec.value, all_weights, not a.no_hint)
        files[spec.value] = save(out, fam_dir, cfg, spec.value)
        g = TTFont(files[spec.value])["head"]
        extents[spec.value] = (g.yMin, g.yMax)
        reports.append(rep)

    log(f"weight {src_weight}: upstream outlines, untouched")
    out = finish(TTFont(upstream), cfg, src_weight, all_weights, not a.no_hint)
    files[src_weight] = save(out, fam_dir, cfg, src_weight)
    g = TTFont(files[src_weight])["head"]
    extents[src_weight] = (g.yMin, g.yMax)

    # every weight on disk (a partial build still compares and shares metrics)
    ttf_dir = fam_dir / "fonts" / "ttf"
    for w in all_weights:
        p = ttf_dir / f"{cfg['family']['ps_name']}-{WEIGHT_NAMES[w]}.ttf"
        if p.exists():
            files.setdefault(w, p)
    win = family_win_metrics(files, font["OS/2"])
    metrics = {"extents": {w: (TTFont(p)["head"].yMin, TTFont(p)["head"].yMax) for w, p in files.items()},
               "win": win}
    if not a.no_proofs:
        proofs(fam_dir, files)
    if reports:
        (fam_dir / "BUILD-REPORT.md").write_text(report_md(cfg, reports, metrics, merged, time.time() - t0), encoding="utf-8")
    log(f"done in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
