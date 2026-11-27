"""test_m65_d81.py — the m65 PRG on a D81, through CBDOS, in xmega65 (Tier X).

Owner: doc/modules/disk.md

Contract source: [disk.md § On m65](../../doc/modules/disk.md#on-m65),
[build_system.md § The m65 builds](../../doc/build_system.md#the-m65-builds)
(the D81), [testing.md § The m65 PRG on M65Emu](../../doc/testing.md#the-m65-prg-on-m65emu)
(*The disk on m65*), [repl.md § Far starts](../../doc/modules/repl.md#far-starts),
[userland_contract.md § 5.5](../../doc/userland_contract.md#55-on-m65-memory-maps-and-kernal-calls)
(rule 2).

On each ROM that has an M65Emu snapshot, a D81 written by c1541 as
`make disk PLATFORM=m65` writes it — the debug PRG as "cse", the boot
stub as "autoboot.c65" (dev/m65_autoboot.py, tokenised by `petcat
-w65`), here for MATRIX (005), not the build's theme — is mounted on
unit 8 — CBDOS's, which M65Emu does not model — and xmega65 boots it.
Typed as test_m65_boot.py types (`type_key()`: one key, then on to
main_loop until it is taken):

- the D81 starts CSE to the prompt, through the stub: CSE's twelve
  colours are the stub's POKEs (loader.md § The m65 sequence, the
  boot stub's theme);
- `$` lists the disk as c1541 does — name, id, the file and its
  blocks, blocks free — and the drive's status; the screen keeps the
  VIC-IV's internal character set (CHARPTR $001800), so the directory
  in DIR_BUF (2.D000, the ROM's font C) does not reach the display;
- `s` of a PRG range and `l` back: the bytes equal, the file ("t1.",
  the REPL's PRG name) the header and the bytes; the source saved from
  the editor reads back from the D81 (c1541) as typed;
- `j 4.2000` starts a program poked into bank 4 as JSRFAR would: its
  first instructions copy the KERNAL's map record to 0.1600 — the far
  map (`00 e4 00 83`); it opens and closes command channel 15 on unit 8
  (a CBDOS call, whose return path reinstates the record's map), sets a
  marker and returns: back from the disk call into bank 4, run to its
  RTS, `r` showing `ml:e400`.  M65Emu models no floppy controller, so
  xmega65 alone.

Not collected by a plain `pytest` (testpaths); run it by path:

    pytest tests/emulator
"""

import pathlib
import re
import shutil
import subprocess
import sys
import time

import pytest

from emu_base import decode_screen_codes
from m65emu.harness import BANK_CSE, CSE_BP, flat, load_snapshot
from xmega65 import CHIP_ROM, PER_ROM, XMega65, missing, snapshot_dir

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "integration"))
sys.path.insert(0, str(ROOT / "dev"))
from test_m65_repl import M65Session                            # noqa: E402
import m65_autoboot                                             # noqa: E402

STUB_THEME = "005"               # MATRIX: black, black, green

WORK = ROOT / "build" / "m65_disk"
STOP = 0x03
OK = "; 00,ok,00,00"             # CBDOS's status: no space after the code (a 1541's has one)
DATA = bytes((k * 11 + 3) & 0xFF for k in range(32))
OUT = 0x1600                     # the far program's record copy, +4 its marker
FAR = 0x42000
FAR_CODE = [0xA2, 0x03, 0xBD, 0x1C, 0x01, 0x9D, 0x00, 0x16,   # LDX #3 · LDA $011C,X · STA $1600,X
            0xCA, 0x10, 0xF7,                                 # DEX · BPL $2002
            0xA9, 0x00, 0x20, 0xBD, 0xFF,                     # SETNAM "" (length 0)
            0xA9, 0x0F, 0xA2, 0x08, 0xA0, 0x0F, 0x20, 0xBA, 0xFF,  # SETLFS 15,8,15
            0x20, 0xC0, 0xFF,                                 # OPEN
            0xA9, 0x0F, 0x20, 0xC3, 0xFF,                     # CLOSE 15
            0xA9, 0x5A, 0x8D, 0x04, 0x16, 0x60]               # the marker · RTS



_MISSING = missing("c1541", "petcat")
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=str(_MISSING))


def c1541(*args):
    return subprocess.run(["c1541", *args], capture_output=True, text=True,
                          check=True).stdout


def screen(xm, width=80, height=25):
    raw = xm.read(0x0800, width * height)
    return [decode_screen_codes(raw[r * width:(r + 1) * width]) for r in range(height)]


def _quit_to_basic(xm, s, wait=20):
    """`Q` and `y`; the reset boots the D81 again: the screen once
    BASIC 65's READY shows, or CSE's splash if the stub started it."""
    before = screen(xm)
    xm.addkeys([0xD1])                      # `Q` (shifted)
    xm.run_to(s("main_loop"))
    xm.addkeys(b"\rY")                      # RETURN, then y for the query
    xm.cmd("b 0")
    xm.cmd("t0")
    deadline = time.time() + wait
    while True:
        time.sleep(0.3)
        xm.cmd("t1")                        # read in trace mode
        rows = screen(xm)
        xm.cmd("t0")
        text = "\n".join(rows)
        new = rows != before and "quit?" not in text      # CSE's screen gone
        if new and ("ready." in text or "; cse v" in text) or time.time() > deadline:
            xm.cmd("t1")
            return rows


@pytest.fixture(scope="module", **PER_ROM)
def run(request, cse_m65_prg):
    """One xmega65 session on the D81: what each step left."""
    d = snapshot_dir(request)
    snap = load_snapshot(d)
    prg, map_path = cse_m65_prg
    s = M65Session((prg, map_path), snap).e.sym
    work = WORK / d.name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    rom = work / "rom.bin"
    rom.write_bytes(snap["chip"][CHIP_ROM])
    d81 = work / "cse.d81"
    (work / "autoboot.bas").write_text(m65_autoboot.stub(STUB_THEME))
    subprocess.run(["petcat", "-w65", "-o", str(work / "autoboot.prg"), "--",
                    str(work / "autoboot.bas")], check=True, capture_output=True)
    c1541("-format", "cse test,01", "d81", str(d81),
          "-write", str(work / "autoboot.prg"), "autoboot.c65", "-write", str(prg), "cse")
    listing = c1541("-attach", str(d81), "-list")
    out = {"c1541": listing}
    try:
        with XMega65(work / "run", rom=rom, d81=d81) as xm:
            xm.run_to_page(s("_main"), CSE_BP)
            xm.run_to(s("main_loop"), timeout=60)
            out["prompt"] = screen(xm)
            out["theme"] = list(xm.read(flat(BANK_CSE, s("theme_border")), 12))

            def typed(keys):
                for k in keys:
                    xm.type_key(k, s("main_loop"), idle=[CSE_BP << 8 | s("io_key")],
                                timeout=120)
                return screen(xm)

            out["dir"] = typed(b"$\r")
            out["charptr"] = list(xm.read_cpu(0xD068, 3))
            xm.write(0x3000, DATA)
            typed(b"@ $3000\r")
            out["save"] = typed(b'S "T1" $301F\r')
            xm.write(0x3000, bytes(len(DATA)))
            out["load"] = typed(b'L "T1" 0\r')
            out["loaded"] = xm.read(0x3000, len(DATA))
            typed(bytes([STOP]) + b"NOP\r" + bytes([STOP]))
            out["src"] = typed(b'S "SRC"\r')
            xm.write(OUT, bytes(5))
            xm.write(FAR, FAR_CODE)
            out["far"] = typed(b"J 4.2000\r")
            out["far_out"] = list(xm.read(OUT, 5))
            disk = xm.mounted_d81()
            out["quit"] = _quit_to_basic(xm, s)
        out["after"] = c1541("-attach", str(disk), "-list")
        c1541("-attach", str(disk), "-read", "t1.", str(work / "t1.prg"))   # the PRG: "name."
        c1541("-attach", str(disk), "-read", "src,s", str(work / "src.seq"))
        out["t1_file"] = (work / "t1.prg").read_bytes()
        out["src_file"] = (work / "src.seq").read_bytes()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def test_the_d81_starts_cse_to_the_prompt(run):
    rows = run["prompt"]
    assert any(r.startswith("; cse v") for r in rows)
    assert rows[24] == "2000:"


def test_the_stub_hands_its_colours_to_cse(run):
    """The stub's twelve POKEs, through the loader, are CSE's theme: the
    theme bytes and hl_user (screen.md § Theme System)."""
    border, bg, fg = (int(c, 16) for c in STUB_THEME)
    assert run["theme"] == m65_autoboot.colours(border, bg, fg)


def test_dollar_lists_the_disk_as_c1541_does(run):
    """c1541: `0 "cse test        " 01 3d`, `3    "autoboot.c65" prg`,
    `120  "cse" prg`, `3040 blocks free.`"""
    text = run["c1541"]
    head = re.search(r'^0 (".*") (\S\S \S\S)', text, re.M)
    entries = re.findall(r'^(\d+)\s+"(.*?)"\s+(\w)\w\w', text, re.M)
    free = re.search(r"^(\d+) blocks free", text, re.M)
    rows = run["dir"]
    k = next(i for i, r in enumerate(rows) if r.startswith('; "'))
    assert rows[k] == f"; {head.group(1)} {head.group(2)}"
    assert [n for _, n, _ in entries] == ["autoboot.c65", "cse"]
    for j, (blocks, name, kind) in enumerate(entries, 1):
        assert rows[k + j] == f'l "{name},{kind}"; {blocks} blocks'
    assert rows[k + 3] == f"; {free.group(1)} blocks free."
    assert rows[k + 4] == OK


def test_the_display_keeps_the_vic_ivs_own_font(run):
    """CHARPTR $001800: the internal set, not the ROM's font C at 2.D000,
    which DIR_BUF overwrites."""
    assert run["charptr"] == [0x00, 0x18, 0x00]


def test_a_prg_saved_and_loaded_back(run):
    assert run["t1_file"] == b"\x00\x30" + DATA
    assert run["loaded"] == DATA
    assert "; prg  0.3000-301f    32b" in run["save"]
    assert OK in run["load"]


def test_the_source_saved_from_the_editor(run):
    assert run["src_file"] == b"\xa0NOP\r\xa0"
    assert OK in run["src"]


def test_a_far_start_runs_through_a_cbdos_call_in_its_far_map(run):
    """The record held the far map from the first instruction, the disk
    call returned into bank 4, and the program ran to its RTS in the far
    map (userland_contract.md § 5.5 rule 2: CSE has done what JSRFAR does)."""
    assert run["far_out"][:4] == [0x00, 0xE4, 0x00, 0x83]
    assert run["far_out"][4] == 0x5A, "back from the disk call"
    rows = run["far"]
    k = next(i for i, r in enumerate(rows) if r.rstrip() == "; rts")
    assert rows[k + 1].rstrip().endswith("ml:e400 mh:8300")


def test_q_from_the_d81_ends_in_basic_65(run):
    """The reset boots the D81 again; the stub finds the quit marker and
    ends at READY instead of starting CSE (main.md § Exit path)."""
    text = "\n".join(run["quit"])
    assert "ready." in text
    assert "; cse v" not in text
