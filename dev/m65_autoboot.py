#!/usr/bin/env python3
"""m65_autoboot.py — the m65 D81's boot stub, `autoboot.bas`.

Owner: doc/build_system.md (§ The m65 builds, *Distribution*)

    python3 dev/m65_autoboot.py <BGF> <out.bas> [NAME=BGF ...]

<BGF> is the build's theme code (border, background, foreground, one
hex digit each, as `make THEME=` resolves it); the NAME=BGF arguments
are the named themes (the Makefile's _THEME_MAP, screen.md § Theme
System's table).  The stub is BASIC 65 text for `petcat -w65`: line 5
ends at READY when CSE's quit marker ($51 $AE at $1EFD, main.md § Exit
path) is there, clearing it; then the marker POKE to $1EF0, a GOSUB to
the build's theme, a note on the VIC palette, `RUN "cse"`, and from
line 1000 one subroutine per named theme — a REM with its name and
code, then its twelve POKEs to $1EF1-$1EFC (six a line), RETURN — so
another default is a change of the GOSUB's line number; a build whose
code names no theme gets a `custom` subroutine first.  The twelve
colours are the palette rules' results for the theme (screen.md § The
highlighting palette), so the stub starts CSE as its built-in defaults
would; the loader takes them from the top of the low free area, below
CSE's base page (loader.md § The m65 sequence: BASIC 65 clears 0.1F00,
its graphics base page, when it starts a program).
"""

import sys

MARKER = 0xC5
HANDOFF = 0x1EF0                 # platform.inc's THEME_HANDOFF
NAMES = ["border", "background", "foreground", "label", "mnemonic", "number",
         "string", "comment", "symbol", "error", "warning", "info"]

# The MEGA65 default palette, four bits a channel (screen.md).
RGB = ["000", "FFF", "F00", "0FF", "F0F", "0F0", "00F", "FF0",
       "F60", "A40", "F77", "555", "888", "9F9", "99F", "BBB",
       "E00", "F50", "FB0", "EE0", "7F0", "6E6", "0E3", "0F9",
       "0DD", "09F", "03F", "00E", "70F", "C0F", "F0B", "F36"]
LUMA = [0, 32, 10, 22, 13, 19, 4, 28, 17, 11, 20, 11, 17, 27, 21, 23]
# The accents, by C's position (3 = label ... 11 = info); comment (7) and
# info (11) take the grey.
ACCENTS = {3: 14, 4: 24, 5: 18, 6: 20, 8: 14, 9: 10, 10: 18}
GREYS = (7, 11)


def apart(a, b):
    """The squared RGB distance is more than 25."""
    return sum((int(x, 16) - int(y, 16)) ** 2 for x, y in zip(RGB[a], RGB[b])) > 25


def grey(bg, fg):
    order = (15, 12, 11) if LUMA[fg] >= LUMA[bg] else (11, 12, 15)
    return next((g for g in order if g != fg and apart(g, bg)), fg)


def colours(border, bg, fg):
    """The twelve colours, by C's positions, as palette indices."""
    out = [border, bg, fg]
    for k in range(3, 12):
        if k in GREYS:
            out.append(grey(bg, fg))
        else:
            a = ACCENTS[k]
            out.append(a if apart(a, bg) else fg)
    return out


THEME_LINE = 1000                # the first theme's subroutine
THEME_STEP = 100                 # a theme's lines: REM, POKEs, POKEs + RETURN


def themes_of(args):
    """[(name, code)] from NAME=BGF arguments (the Makefile's _THEME_MAP)."""
    return [(a.split("=")[0].lower(), a.split("=")[1].lower()) for a in args]


def subroutine(line, name, code):
    """A theme's three lines: `rem name (code)`, then the twelve POKEs
    six a line, the last line ending in RETURN."""
    border, bg, fg = (int(c, 16) for c in code)
    pokes = [f"poke ${HANDOFF + k + 1:04x},${v:02x}" for k, v in enumerate(colours(border, bg, fg))]
    return [f"{line} rem {name} ({code})",
            f"{line + 10} " + ":".join(pokes[:6]),
            f"{line + 20} " + ":".join(pokes[6:]) + ":return"]


def stub(code, themes=()):
    """autoboot.bas for the build's theme `code` (e.g. "fbf"), with a
    subroutine for each of `themes` ([(name, code)]) and the GOSUB on
    the build's."""
    code = code.lower()
    themes = list(themes)
    if code not in [c for _, c in themes]:
        themes.insert(0, ("custom", code))
    lines = [ln for k, (name, c) in enumerate(themes)
             for ln in subroutine(THEME_LINE + THEME_STEP * k, name, c)]
    default = [c for _, c in themes].index(code)
    head = ["5 if peek($1efd)=81 and peek($1efe)=174 then poke $1efd,0: end:"
            " rem q in cse ends here",
            "10 rem cse's colours: one subroutine a theme below; the gosub picks",
            "20 rem the default (c in cse shows the twelve; edit a theme's pokes)",
            f"30 poke ${HANDOFF:04x},${MARKER:02x}: rem marker: the values below are cse's",
            f"40 gosub {THEME_LINE + THEME_STEP * default}: rem {themes[default][0]}",
            "50 rem the vic palette is the rom's: a palette statement here",
            "60 rem changes it (e.g. palette color 11,3,3,3)",
            '70 run "cse"',
            "900 rem a theme's twelve: border, background, foreground, label,",
            "910 rem mnemonic, number, string, comment, symbol, error, warning, info"]
    return "".join(ln + "\n" for ln in head + lines)


if __name__ == "__main__":
    code, out = sys.argv[1], sys.argv[2]
    with open(out, "w") as f:
        f.write(stub(code, themes_of(sys.argv[3:])))
