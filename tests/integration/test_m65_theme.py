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
THEMES = dict(t.split("=") for t in (
    "CLOUDY=fc1 CONCRETE=fbf ASPHALT=fc0 JIFFY=e61 GREENLAND=d51 MOSS=d5d "
    "RADIOACTIVITY=cb5 MATRIX=005 HERCULES=009 MILKYWAY=001 BRUCELEE=770 "
    "LEEBRUCE=007 MSPIGGY=a21 ORANGE=880 MUDDY=990 C64=e6e C128=dbd MEGA=661").split())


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
    s.type("C")
    assert shown(s) == listing(s, CONCRETE)
    assert theme(s) == CONCRETE[:3] + [UNSET] * 9          # nothing set


def test_the_command_row_fits_40_columns(s):
    s.type("C")
    assert len(shown(s)[-1]) == 37


# ── setting ──────────────────────────────────────────────────────────

FULL = [0x00, 0x06, 0x0E, 0x01, 0x1D, 0x03, 0x04, 0x05, 0x07, 0x08, 0x09, 0x1A]


def test_twelve_bytes_set_every_colour(s):
    s.type("C " + " ".join(f"{v:02x}" for v in FULL))
    assert theme(s) == FULL
    assert in_effect(s) == FULL
    assert shown(s) == listing(s, FULL)


def test_a_colour_above_15_is_stored_bold(s):
    s.type("C 0f 0b 0f 1e")
    assert s.e.memory[s.cell("hl_pal") + 1] == 0x4E


def test_one_digit_bytes_and_upper_case_are_bytes_too(s):
    s.type("C 0 6 E")
    assert theme(s)[:3] == [0x00, 0x06, 0x0E]


def test_border_and_background_take_a_full_byte(s):
    s.type("C ff 80")
    assert theme(s)[:2] == [0xFF, 0x80]


def test_a_short_c_lets_the_rules_choose_the_rest(s):
    """D-H14-2: the highlight colours after the last byte given go back
    to the rules; the theme bytes not given stay."""
    s.type("C " + " ".join(f"{v:02x}" for v in FULL))
    s.type("C 0c 06")
    assert theme(s) == [0x0C, 0x06, 0x0E] + [UNSET] * 9
    want = m65_autoboot.colours(0x0C, 0x06, 0x0E)
    assert in_effect(s) == want


def test_a_partial_highlight_list_keeps_what_it_names(s):
    s.type("C 0f 0b 0f 0e 18 12 14 03")                   # through comment
    t = theme(s)
    assert t[:8] == [0x0F, 0x0B, 0x0F, 0x0E, 0x18, 0x12, 0x14, 0x03]
    assert t[8:] == [UNSET] * 4
    assert in_effect(s)[7] == 0x03


@pytest.mark.parametrize("cmd,err", [
    ("C 0f 0b 20", "range"),                               # foreground > 1f
    ("C 0f 0b 0f 0e 18 12 14 0c 0e 0a 12 ff", "range"),     # info > 1f
    ("C 0g", "syntax"),
    ("C 123", "syntax"),
    ("C 0f,0b", "syntax"),
    ("C " + " ".join(["01"] * 13), "syntax"),             # a thirteenth byte
], ids=["fg", "info", "digit", "three", "comma", "thirteen"])
def test_a_bad_c_changes_nothing(s, cmd, err):
    before = theme(s)
    s.type(cmd)
    s.find(rf"^;\?{err}$")
    assert theme(s) == before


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


def test_the_built_in_defaults_are_the_theme_and_the_rules(s):
    a = s.e.sym("theme_defaults")
    assert [s.e.memory[a + k] for k in range(12)] == CONCRETE[:3] + [UNSET] * 9


# ── the boot stub's generator (build_system.md § The m65 builds) ─────

@pytest.mark.parametrize("name", list(THEMES))
def test_the_stubs_colours_are_the_rules_for_each_theme(s, name):
    """dev/m65_autoboot.py's values = restore_colors' for the theme, so
    the stub starts CSE as the built-in defaults would."""
    border, bg, fg = (int(c, 16) for c in THEMES[name])
    a = s.cell("theme_border")
    for k, v in enumerate([border, bg, fg] + [UNSET] * 9):
        s.e.memory[a + k] = v
    s.call("restore_colors")
    assert m65_autoboot.colours(border, bg, fg) == in_effect(s)


def test_the_stub_pokes_a_colour_a_line_then_runs_cse():
    text = m65_autoboot.stub("fbf")
    lines = text.strip().split("\n")
    pokes = [ln for ln in lines if " poke " in ln]
    assert re.fullmatch(r"\d+ poke \$1ef0,\$c5: rem marker.*", pokes[0])
    for k, (ln, name) in enumerate(zip(pokes[1:], NAMES)):
        assert re.fullmatch(rf"\d+ poke \$1ef{k + 1:x},\${CONCRETE[k]:02x}: rem {name}", ln), ln
    assert len(pokes) == 13
    assert any("palette" in ln for ln in lines if " rem " in ln)
    assert lines[-1].endswith('run "cse"')
    assert "palette color" not in "\n".join(ln for ln in lines if " rem " not in ln)
