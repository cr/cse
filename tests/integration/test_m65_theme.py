"""test_m65_theme.py — the m65's `C` with twelve bytes, the user's
highlight colours, and the defaults the boot stub hands over.

Owner: doc/modules/repl.md (§ `C`, m65)

Contract source: [repl.md § `C`](../../doc/modules/repl.md#c--color-uppercase),
[screen.md § Theme System](../../doc/modules/screen.md#theme-system) and
§ The highlighting palette, [build_system.md § The m65
builds](../../doc/build_system.md#the-m65-builds) (the stub's generator).

The real REPL on M65Emu.  The loader's hand-off from 0.1EF0 runs only
in xmega65 (M65Emu models what the loader leaves, not the loader):
tests/emulator/test_m65_d81.py boots through the stub.
"""

import pathlib
import re
import sys

import pytest

from test_m65_repl import M65Session

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dev"))
import m65_autoboot                                             # noqa: E402

NAMES = ["border", "background", "foreground", "label", "mnemonic", "number",
         "string", "comment", "symbol", "error", "warning", "info"]
CONCRETE = [0x0F, 0x0B, 0x0F, 0x0E, 0x18, 0x12, 0x14, 0x0C, 0x0E, 0x0A, 0x12, 0x0C]
UNSET = 0xFF
# The palette rule's branches (screen.md § The highlighting palette), as
# (background, foreground): every accent kept; the greys darkest first
# (11) for a darker foreground, brightest first (15) for a brighter one;
# the grey that is the foreground skipped (11 on 14, 15 on CONCRETE);
# a grey too close to the background skipped (15 on 13); an accent
# falling back to the foreground, from the low (7) and the high (14)
# half of hl_reads.  No background and foreground in 0-15 leaves no
# grey, so the "none fits" fallback is not reachable here.
PAIRS = [(0x0, 0x1), (0x1, 0x0), (0xB, 0xF), (0xD, 0x1), (0x7, 0x0), (0xE, 0xB)]


@pytest.fixture
def s(cse_m65_prg, m65_snapshot):
    return M65Session(cse_m65_prg, m65_snapshot)


def theme(s):
    """The twelve bytes from theme_border on: the theme, then hl_user."""
    a = s.cell("theme_border")
    return [s.e.memory[a + k] for k in range(12)]


def decoded(b):
    """A colour-RAM byte as a palette index: bold + n is 16 + n."""
    return (b & 0x0F) + 16 if b & 0x40 else b


def in_effect(s):
    """The twelve colours restore_colors left: border, background,
    foreground, then hl_pal's classes 1-9."""
    pal = s.cell("hl_pal")
    t = theme(s)
    return t[:3] + [decoded(s.e.memory[pal + k]) for k in range(1, 10)]


def listing(s, values):
    """repl.md § `C`: the twelve info lines, then the command row."""
    return ([f"; {v:02x} {n}" for v, n in zip(values, NAMES)]
            + ["C " + " ".join(f"{v:02x}" for v in values)])


def shown(s):
    """The thirteen rows above the prompt."""
    rows = [r.rstrip() for r in s.rows()]
    p = s.v("io_cy")
    return rows[p - 13:p]


# ── the show ─────────────────────────────────────────────────────────

def test_c_alone_lists_the_colours_and_the_command(s):
    """After the cold start: CONCRETE and the rules' colours, a command
    row that fits 40 columns, nothing set."""
    s.type("C")
    assert shown(s) == listing(s, CONCRETE)
    assert len(shown(s)[-1]) == 37
    assert theme(s) == CONCRETE[:3] + [UNSET] * 9


# ── setting ──────────────────────────────────────────────────────────

FULL = [0x00, 0x06, 0x0E, 0x01, 0x1D, 0x03, 0x04, 0x05, 0x07, 0x08, 0x09, 0x1A]


def test_twelve_bytes_set_every_colour(s):
    """Twelve bytes set all (1d, 1a: stored bold); a short C gives the
    highlight colours after its last byte back to the rules (D-H14-2);
    a list through comment keeps what it names."""
    s.type("C " + " ".join(f"{v:02x}" for v in FULL))
    assert theme(s) == FULL
    assert in_effect(s) == FULL
    assert s.e.memory[s.cell("hl_pal") + 2] == 0x4D       # 1d: bold + d
    assert shown(s) == listing(s, FULL)
    s.type("C 0c 06")
    assert theme(s) == [0x0C, 0x06, 0x0E] + [UNSET] * 9
    assert in_effect(s) == m65_autoboot.colours(0x0C, 0x06, 0x0E)
    s.type("C 0f 0b 0f 0e 18 12 14 03")                   # through comment
    t = theme(s)
    assert t[:8] == [0x0F, 0x0B, 0x0F, 0x0E, 0x18, 0x12, 0x14, 0x03]
    assert t[8:] == [UNSET] * 4
    assert in_effect(s)[7] == 0x03


def test_one_digit_bytes_and_upper_case_are_bytes_too(s):
    """And border and background take a full byte."""
    s.type("C 0 6 E")
    assert theme(s)[:3] == [0x00, 0x06, 0x0E]
    s.type("C ff 80")
    assert theme(s)[:2] == [0xFF, 0x80]


def test_a_bad_c_changes_nothing(s):
    before = theme(s)
    for cmd, err in (("C 0f 0b 20", "range"),                  # foreground > 1f
                     ("C " + " ".join(["01"] * 13), "syntax"),  # a thirteenth byte
                     ("C 0g", "syntax")):
        s.type(cmd)
        assert s.rows()[s.v("io_cy") - 1].rstrip() == f";?{err}", cmd
        assert theme(s) == before, cmd


# ── in place ─────────────────────────────────────────────────────────

def test_the_command_row_runs_again_where_it_stands(s):
    """Edit one byte of the printed row and RETURN on it."""
    s.type("C")
    p = s.v("io_cy")
    row = p - 1
    text = shown(s)[-1].replace("C 0f 0b 0f", "C 00 0b 0f", 1)
    s.write_row(row, text)
    s.enter_on(row)
    assert theme(s)[0] == 0x00
    assert theme(s)[3:] == CONCRETE[3:]                    # every colour named


# ── the defaults (screen.md § Theme System) ──────────────────────────

def test_theme_init_takes_the_defaults_table(s):
    """The loader patches theme_defaults; theme_init copies all twelve."""
    a = s.e.sym("theme_defaults")
    for k, v in enumerate(FULL):
        s.e.memory[a + k] = v
    s.call("theme_init")
    s.call("restore_colors")
    assert theme(s) == FULL
    assert in_effect(s) == FULL


# ── the boot stub's generator (build_system.md § The m65 builds) ─────

def test_the_palette_rule(s):
    """screen.md § The highlighting palette: restore_colors = the stub
    generator's colours (dev/m65_autoboot.py, the one oracle), so the
    stub starts CSE as the built-in defaults would; one pair a branch."""
    a = s.cell("theme_border")
    for bg, fg in PAIRS:
        for k, v in enumerate([0, bg, fg] + [UNSET] * 9):
            s.e.memory[a + k] = v
        s.call("restore_colors")
        assert in_effect(s) == m65_autoboot.colours(0, bg, fg), (bg, fg)


def theme_map():
    """The Makefile's _THEME_MAP as [(name, code)] (screen.md's table)."""
    text = (ROOT / "Makefile").read_text()
    m = re.search(r"^_THEME_MAP\s*=\s*((?:.*\\\n)*.*)$", text, re.M)
    return m65_autoboot.themes_of(m.group(1).replace("\\\n", " ").split())


def test_the_stub_is_a_subroutine_a_theme_and_gosubs_the_builds():
    """build_system.md § The m65 builds: the quit check, the marker, a
    GOSUB to the build's theme, RUN "cse"; from line 1000 one subroutine
    per named theme — `rem name (code)`, the twelve POKEs in C's order
    with the palette rules' values, RETURN; a code outside the table
    gets a `custom` subroutine first."""
    themes = theme_map()
    assert ("concrete", "fbf") in themes and len(themes) >= 18
    lines = m65_autoboot.stub("fbf", themes).strip().split("\n")
    assert re.fullmatch(r"5 if peek\(\$1efd\)=81 and peek\(\$1efe\)=174 then poke \$1efd,0: end:.*",
                        lines[0])                       # the quit check (main.md § Exit path)
    assert any(re.fullmatch(r"\d+ poke \$1ef0,\$c5: rem marker.*", ln) for ln in lines)
    gosub, = [ln for ln in lines if re.match(r"\d+ gosub ", ln)]   # (line 10's REM says gosub)
    target = int(re.search(r"gosub (\d+)", gosub).group(1))
    assert gosub.endswith(": rem concrete")
    run, = [ln for ln in lines if ln.endswith('run "cse"')]
    assert int(run.split()[0]) < 1000                    # before the subroutines
    poke = re.compile(r"poke \$1ef([1-9a-c]),\$([0-9a-f]{2})")
    for k, (name, code) in enumerate(themes):
        n = 1000 + 100 * k
        assert f"{n} rem {name} ({code})" in lines, name
        body = [ln for ln in lines if ln.startswith((f"{n + 10} ", f"{n + 20} "))]
        assert len(body) == 2 and body[1].endswith(":return") and all(len(ln) <= 160 for ln in body)
        got = [(int(a, 16), int(v, 16)) for a, v in poke.findall(" ".join(body))]
        border, bg, fg = (int(c, 16) for c in code)
        assert got == list(enumerate(m65_autoboot.colours(border, bg, fg), 1)), name
        if code == "fbf":
            assert target == n
    assert "palette color" not in "\n".join(ln for ln in lines if " rem " not in ln)
    custom = m65_autoboot.stub("123", themes).split("\n")
    assert "1000 rem custom (123)" in custom
    assert any(re.fullmatch(r"\d+ gosub 1000: rem custom", ln) for ln in custom)
    assert "1100 rem cloudy (fc1)" in custom
