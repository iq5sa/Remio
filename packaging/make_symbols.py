"""Rebuild assets/symbols.ttf with every symbol the app's buttons use. Needs fonttools.

Usage: python packaging/make_symbols.py <folder with NotoSansSymbols2-Regular.ttf,
       NotoSansSymbols[wght].ttf and NotoEmoji[wght].ttf from https://github.com/google/fonts>
"""

import sys
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ("NotoSansSymbols2-Regular.ttf", "NotoSansSymbols[wght].ttf", "NotoEmoji[wght].ttf")
UNITS, ASCENT, DESCENT = 1000, 1000, 300

source = (ROOT / "jood_tv_remote.py").read_text(encoding="utf-8")
missing = {ord(character) for character in source if ord(character) > 0x2100}
glyphs, widths, cmap = {".notdef": TTGlyphPen(None).glyph()}, {".notdef": (600, 0)}, {}
for name in SOURCES:
    font = TTFont(Path(sys.argv[1]) / name)
    names, shapes, scale = font.getBestCmap(), font.getGlyphSet(), UNITS / font["head"].unitsPerEm
    for code in sorted(missing & set(names)):
        shape = DecomposingRecordingPen(shapes)
        shapes[names[code]].draw(shape)
        pen = TTGlyphPen(None)
        shape.replay(TransformPen(pen, (scale, 0, 0, scale, 0, 0)))
        glyph = f"u{code:05X}"
        glyphs[glyph], cmap[code] = pen.glyph(), glyph
        widths[glyph] = (round(shapes[names[code]].width * scale), 0)
        missing.discard(code)
if missing:
    sys.exit("No font has: " + " ".join(f"{chr(code)} (U+{code:04X})" for code in sorted(missing)))

made = FontBuilder(UNITS, isTTF=True)
made.setupGlyphOrder(list(glyphs))
made.setupCharacterMap(cmap)
made.setupGlyf(glyphs)
made.setupHorizontalMetrics({name: (width, getattr(glyphs[name], "xMin", 0) or 0) for name, (width, _) in widths.items()})
made.setupHorizontalHeader(ascent=ASCENT, descent=-DESCENT)
made.setupNameTable({"familyName": "Jood Symbols", "styleName": "Regular", "uniqueFontIdentifier": "Jood Symbols 1.0",
                     "fullName": "Jood Symbols Regular", "psName": "JoodSymbols-Regular", "version": "Version 1.0",
                     "licenseDescription": "SIL Open Font License 1.1. Made from Noto fonts."})
made.setupOS2(sTypoAscender=ASCENT, sTypoDescender=-DESCENT, usWinAscent=ASCENT, usWinDescent=DESCENT)
made.setupPost()
made.save(ROOT / "assets" / "symbols.ttf")
print(f"assets/symbols.ttf: {''.join(map(chr, sorted(cmap)))}")
