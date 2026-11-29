#!/usr/bin/env python3
"""m65_autoboot.py — the m65 D81's boot stub, `autoboot.bas`.

Owner: doc/build_system.md (§ The m65 builds, *Distribution*)

    python3 dev/m65_autoboot.py <BGF> <out.bas> [NAME=BGF ...]

<BGF> is the stub's default theme code (border, background, foreground,
one hex digit each: the Makefile's STUB_THEME, CONCRETE, resolved as
`make THEME=` resolves a name); the NAME=BGF arguments are the named
themes (the Makefile's _THEME_MAP, screen.md § Theme System's table).
The stub is BASIC 65 text for `petcat -w65`: line 5 ends at READY when
CSE's quit marker ($51 $AE at $1EFD, main.md § Exit path) is there,
clearing it; then the marker POKE to $1EF0, `gosub 1000`, a note on the
VIC palette, `RUN "cse"`.  Line 1000 is the `default` subroutine — the
default theme's twelve POKEs to $1EF1-$1EFC one a line, each with a REM
naming its colour, the place to edit one's own colours; from line 1200
every named theme is a short subroutine (a REM with its name and code,
the twelve POKEs six a line, RETURN), so another default is a change of
line 40's GOSUB.  The colours are the palette rules' results for the
theme (screen.md § The highlighting palette), so the stub starts CSE as
its built-in defaults for that theme would; the loader takes them from
the top of the low free area, below CSE's base page (loader.md § The
m65 sequence: BASIC 65 clears 0.1F00, its graphics base page, when it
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
# each colour's brightness, 0-32: Rec. 601 of the RGB (screen.s's hl_luma)
LUMA = [round((0.299 * int(c[0], 16) + 0.587 * int(c[1], 16) + 0.114 * int(c[2], 16))
              / 15 * 32) for c in RGB]
# The accents, by C's position (3 = label ... 11 = info); comment (7) and
# info (11) take the grey.
ACCENTS = {3: 14, 4: 24, 5: 18, 6: 20, 8: 14, 9: 10, 10: 18}
GREYS = (7, 11)


def apart(a, b):
    """The squared RGB distance is more than 25.  A colour above 31 is
    judged as its low five bits' (screen.md: palette entries a program
    may redefine, which CSE does not read)."""
    return sum((int(x, 16) - int(y, 16)) ** 2
               for x, y in zip(RGB[a & 31], RGB[b & 31])) > 25


def grey(bg, fg):
    order = (15, 12, 11) if LUMA[fg & 31] >= LUMA[bg & 31] else (11, 12, 15)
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


DEFAULT_LINE = 1000              # the verbose `default` subroutine: a POKE a line
THEME_LINE = 1200                # the first named theme's subroutine
THEME_STEP = 100                 # a named theme's lines: REM, POKEs, POKEs + RETURN


def themes_of(args):
    """[(name, code)] from NAME=BGF arguments (the Makefile's _THEME_MAP)."""
    return [(a.split("=")[0].lower(), a.split("=")[1].lower()) for a in args]


def pokes(code):
    """The twelve POKEs of the theme `code`, by C's positions."""
    border, bg, fg = (int(c, 16) for c in code)
    return [f"poke ${HANDOFF + k + 1:04x},${v:02x}" for k, v in enumerate(colours(border, bg, fg))]


def default_subroutine(code, name):
    """The `default` theme at DEFAULT_LINE, as the first stubs wrote it:
    one POKE a line with a REM naming the colour, so it is the place to
    edit; `name` is the theme the code names, or None."""
    what = f"{name} {code}" if name else code
    lines = [f"{DEFAULT_LINE} rem default ({what}): one poke a colour - edit the values here"]
    lines += [f"{DEFAULT_LINE + 10 * (k + 1)} {pk}: rem {n}" for k, (pk, n) in enumerate(zip(pokes(code), NAMES))]
    lines.append(f"{DEFAULT_LINE + 10 * (len(NAMES) + 1)} return")
    return lines


def subroutine(line, name, code):
    """A named theme's three lines: `rem name (code)`, then the twelve
    POKEs six a line, the last line ending in RETURN."""
    pk = pokes(code)
    return [f"{line} rem {name} ({code})",
            f"{line + 10} " + ":".join(pk[:6]),
            f"{line + 20} " + ":".join(pk[6:]) + ":return"]


def stub(code, themes=()):
    """autoboot.bas: the quit check, the marker, `gosub 1000` (the
    `default` theme, a verbose copy of `code` — the Makefile's
    STUB_THEME — to edit), `run "cse"`; then the named `themes`
    ([(name, code)]) as short subroutines from line 1200, one a hundred
    lines, for a GOSUB to pick instead."""
    code = code.lower()
    themes = list(themes)
    name = next((n for n, c in themes if c == code), None)
    head = ["5 if peek($1efd)=81 and peek($1efe)=174 then poke $1efd,0: end:"
            " rem q in cse ends here",
            "10 rem cse's colours: the gosub picks a theme, a subroutine below -",
            "20 rem default (line 1000, a poke a colour, to edit) or a named one",
            f"30 poke ${HANDOFF:04x},${MARKER:02x}: rem marker: the values below are cse's",
            f"40 gosub {DEFAULT_LINE}: rem default",
            "50 rem the vic palette is the rom's: a palette statement here",
            "60 rem changes it (e.g. palette color 11,3,3,3)",
            '70 run "cse"']
    lines = default_subroutine(code, name)
    lines += [ln for k, (n, c) in enumerate(themes)
              for ln in subroutine(THEME_LINE + THEME_STEP * k, n, c)]
    return "".join(ln + "\n" for ln in head + lines)


if __name__ == "__main__":
    code, out = sys.argv[1], sys.argv[2]
    with open(out, "w") as f:
        f.write(stub(code, themes_of(sys.argv[3:])))
