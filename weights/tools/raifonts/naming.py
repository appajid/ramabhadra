"""Family naming, metadata and style linking for a static weight."""
from __future__ import annotations

from fontTools.otlLib.builder import buildStatTable
from fontTools.ttLib import TTFont

OFL_TEXT = ("This Font Software is licensed under the SIL Open Font License, Version 1.1. "
            "This license is available with a FAQ at https://openfontlicense.org")
OFL_URL = "https://openfontlicense.org"

WEIGHT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
                600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}


def apply_names(font: TTFont, fam: dict, weight: int, weights: list[int]) -> None:
    family = fam["name"]
    style = WEIGHT_NAMES[weight]
    ribbi = weight in (400, 700)
    legacy_family = family if ribbi else f"{family} {style}"
    legacy_sub = "Bold" if weight == 700 else "Regular"
    full = f"{family} {style}" if weight != 400 else f"{family} Regular"
    ps = f"{fam['ps_name']}-{style}"
    version = fam["version"]

    name = font["name"]
    name.names = []
    records = {
        0: fam["copyright"],
        1: legacy_family,
        2: legacy_sub,
        3: f"{version};{fam['vendor']};{ps}",
        4: full,
        5: f"Version {version}",
        6: ps,
        8: fam["manufacturer"],
        9: fam["designer"],
        10: fam["description"],
        11: fam["url"],
        12: fam["url"],
        13: OFL_TEXT,
        14: OFL_URL,
    }
    if not ribbi:
        records[16] = family
        records[17] = style
    for nid, text in records.items():
        name.setName(text, nid, 3, 1, 0x409)   # Windows, Unicode BMP, English (US)

    os2 = font["OS/2"]
    os2.usWeightClass = weight
    if os2.version < 4:
        os2.version = 4
    for attr in ("ulCodePageRange1", "ulCodePageRange2", "sxHeight", "sCapHeight",
                 "usDefaultChar", "usBreakChar", "usMaxContext"):
        if not hasattr(os2, attr):
            setattr(os2, attr, 0)
    os2.achVendID = fam["vendor"]
    sel = os2.fsSelection
    sel &= ~((1 << 0) | (1 << 5) | (1 << 6))      # italic, bold, regular
    if weight == 700:
        sel |= 1 << 5
    elif weight == 400:
        sel |= 1 << 6
    sel |= 1 << 7                                 # USE_TYPO_METRICS (typo == win here)
    os2.fsSelection = sel

    head = font["head"]
    head.macStyle = 0x01 if weight == 700 else 0x00
    head.fontRevision = float(version)

    font["post"].isFixedPitch = 0
    buildStatTable(font, [{
        "tag": "wght",
        "name": "Weight",
        "values": [
            {"value": w, "name": WEIGHT_NAMES[w],
             **({"flags": 0x2, "linkedValue": 700} if w == 400 else {})}
            for w in weights
        ],
    }], elidedFallbackName="Regular")


def drop_build_noise(font: TTFont) -> None:
    for tag in ("DSIG", "FFTM"):
        if tag in font:
            del font[tag]
