"""
test_help_text.py — the help popup's text and its generator (Tier U)

Owner: doc/modules/help.md

Contract source: help.md § The text.  `src/help.txt` is the cheat sheet
as the user reads it: at most 37 characters a line, four sections
(repl, keys, directives, expressions).  `dev/help_text.py` writes
`src/help_text.s`: `HELP_LINES` and `help_text`, each line a length
byte and its screen codes in the lower/upper set; a line too long or a
character without a glyph stops it.  The text covers every REPL
command of repl.md and every directive of assembler_syntax.md.
"""

import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dev"))
import help_text as H                            # noqa: E402

TEXT = (ROOT / "src" / "help.txt").read_text(encoding="utf-8")
SECTIONS = ("repl", "keys", "directives", "expressions")
CMD_COLUMN = 18                 # a line's command column: its first 18 characters


def sections():
    """{name: [lines]} — a section is its header line and the lines up to
    the next blank one."""
    out, name = {}, None
    for line in TEXT.split("\n"):
        if not line:
            name = None
        elif name is None:
            name = line.split()[0].rstrip(":")
            out[name] = []
        else:
            out[name].append(line)
    return out


def doc_commands():
    """The command keys of repl.md's `### Commands — …` tables."""
    keys, inside = set(), False
    for line in (ROOT / "doc" / "modules" / "repl.md").read_text().split("\n"):
        if line.startswith("### "):
            inside = line.startswith("### Commands — ")
        elif inside:
            m = re.match(r"\| `([^`]+)` +\|", line)
            if m:
                keys.add(m.group(1))
    return keys


def doc_directives():
    """The directives of assembler_syntax.md § Directives › Summary."""
    text = (ROOT / "doc" / "assembler_syntax.md").read_text()
    summary = text[text.index("### Summary"):text.index("### `.org`")]
    return set(re.findall(r"^\| `(\.[a-z]+)` \|", summary, re.M))


# ── the text ─────────────────────────────────────────────────────────

def test_lines_fit_the_window_and_end_clean():
    for n, line in enumerate(TEXT.rstrip("\n").split("\n"), 1):
        assert len(line) <= H.MAX_COL == 37, (n, line)
        assert line == line.rstrip(), (n, line)


def test_the_four_sections_in_order():
    assert tuple(sections()) == SECTIONS


def test_headers_end_in_a_colon_and_descriptions_are_marked():
    """help.md § The text: a header (the first line, or one after a blank
    line) ends in a colon and is marked by bit 7 on its first code; a
    command's or a directive's description begins at the first
    non-blank at column 18 or later after a blank — bit 7 there; and
    nowhere else.  A line with no such place has no description."""
    lines = TEXT.rstrip("\n").split("\n")
    heads = H.headers(lines)
    assert [ln.split()[0] for ln, h in zip(lines, heads) if h] == [s + ":" for s in SECTIONS]
    for line, header in zip(lines, heads):
        if line.split()[0].rstrip(":") in SECTIONS if line else False:
            assert line.split()[0].endswith(":"), line
        k = H.description(line)
        marked = H.encode_marked(line, header)
        want = sorted({0} if header else set()) + ([k] if k is not None else [])
        assert [i for i, c in enumerate(marked) if c & 0x80] == want, line
        assert bytes(c & 0x7F for c in marked) == H.encode(line)
        if k is not None:
            assert k >= H.DESC_COL and line[k - 1] == " " and line[k] != " ", line
    for name, body in sections().items():
        if name in ("repl", "directives"):
            assert all(H.description(line) is not None for line in body), name
    assert H.description("4.2000            flat: bank.addr") == 18
    assert H.description("M [mb:xxxx d030:xx] the map") == 20
    assert H.description("4.2000") is None


def test_every_repl_command_has_its_line():
    cmds = doc_commands()
    assert {"m", ".", "d", "a", "j", "g", "c", "r", "M", "b", "t", "o", "@",
            "+", "-", "l", "s", "$", "i", "?", "k", "B", "C", "u", "Q", "R",
            "x", ";"} <= cmds
    listed = {tok for line in sections()["repl"] for tok in line[:CMD_COLUMN].split()}
    assert cmds - listed == set()


def test_every_directive_has_its_line():
    dirs = doc_directives()
    assert {".org", ".const", ".cpu", ".db", ".dw", ".dd", ".str", ".scr",
            ".res", ".align", ".bas"} <= dirs
    listed = {line.split()[0] for line in sections()["directives"]}
    assert dirs - listed == set()


# ── the generator ────────────────────────────────────────────────────

def test_encode_maps_to_the_lower_upper_set():
    """One character per range of the lower/upper set."""
    for ch, code in (("a", 0x01), ("A", 0x41), ("@", 0x00), ("£", 0x1C),
                     ("]", 0x1D), ("^", 0x1E)):
        assert H.encode(ch) == bytes([code]), ch


def test_encode_refuses_a_character_without_a_glyph():
    for ch in ("|", "\t", "é"):
        with pytest.raises(H.HelpTextError):
            H.encode("ab" + ch)


def test_load_refuses_a_line_too_long():
    H.load("x" * 37 + "\n")
    with pytest.raises(H.HelpTextError, match="2"):
        H.load("ok\n" + "x" * 38 + "\n")


def test_load_refuses_a_bad_character_naming_its_line():
    with pytest.raises(H.HelpTextError, match="3"):
        H.load("a\nb\nc|d\n")


def test_load_keeps_blank_lines_and_drops_the_final_newline():
    assert H.load("a\n\nb\n") == ["a", "", "b"]


def _rows(source):
    """(HELP_LINES, [bytes of each .byte row]) of a rendered file."""
    count = int(re.search(r"^HELP_LINES\s*=\s*(\d+)", source, re.M).group(1))
    rows = [bytes(int(v.strip().lstrip("$"), 16 if v.strip().startswith("$") else 10)
                  for v in m.group(1).split(";")[0].split(","))
            for m in re.finditer(r"^\s*\.byte\s+(.*)$", source, re.M)]
    return count, rows


def test_render_is_a_length_byte_then_the_codes_per_line():
    lines = ["ab", "", "Q $"]
    source = H.render(lines)
    assert 'segment "HELP"' in source and re.search(r"^help_text:", source, re.M)
    assert re.search(r"\.export\s+help_text", source)
    count, rows = _rows(source)
    assert count == 3
    # "ab" and "Q $" are headers (the first line, a line after a blank):
    # bit 7 on their first code
    assert rows == [bytes([2, 0x81, 0x02]), bytes([0]), bytes([3, 0xD1, 0x20, 0x24])]


def test_the_generated_file_is_current():
    assert (ROOT / "src" / "help_text.s").read_text() == H.render(H.load(TEXT))
