#!/usr/bin/env python3
"""m65_autoboot.py — the m65 D81's boot stub, `autoboot.bas`.

Owner: doc/build_system.md (§ The m65 builds, *Distribution*)

    python3 dev/m65_autoboot.py <BGF> <out.bas>

<BGF> is the build's theme code (border, background, foreground, one
hex digit each, as `make THEME=` resolves it).  The stub is BASIC 65
text for `petcat -w65`: line 5 ends at READY when CSE's quit marker
($51 $AE at $1EFD, main.md § Exit path) is there, clearing it; then a
marker POKE to $1EF0, one POKE per colour to
$1EF1-$1EFC with a REM naming it, a note on the VIC palette, then
`RUN "cse"`.  The twelve colours are the palette rules' results for the
theme (screen.md § The highlighting palette), so the stub starts CSE
as its built-in defaults would; the loader takes them from the top of
the low free area, below CSE's base page (loader.md § The m65
sequence: BASIC 65 clears 0.1F00, its graphics base page, when it
starts a program).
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


def stub(code):
    """autoboot.bas for the theme code `code` (e.g. "fbf")."""
    border, bg, fg = (int(c, 16) for c in code)
    lines = ["rem cse's colours: edit the pokes, then run (c in cse shows them)",
             f"poke ${HANDOFF:04x},${MARKER:02x}: rem marker: the values below are cse's"]
    lines += [f"poke ${HANDOFF + k + 1:04x},${v:02x}: rem {n}"
              for k, (v, n) in enumerate(zip(colours(border, bg, fg), NAMES))]
    lines += ["rem the vic palette is the rom's: a palette statement here",
              "rem changes it (e.g. palette color 11,3,3,3)",
              'run "cse"']
    quit = ("5 if peek($1efd)=81 and peek($1efe)=174 then poke $1efd,0: end:"
            " rem q in cse ends here\n")
    return quit + "".join(f"{10 * (k + 1)} {ln}\n" for k, ln in enumerate(lines))


if __name__ == "__main__":
    code, out = sys.argv[1], sys.argv[2]
    with open(out, "w") as f:
        f.write(stub(code))
