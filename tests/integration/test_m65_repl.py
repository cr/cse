"""test_m65_repl.py — the cold start, the REPL and the debugger typed on the m65 PRG.

Owner: doc/modules/repl.md

Contract source: [doc/modules/repl.md](../../doc/modules/repl.md) (*By
width*, § Emitters, § `i` — Memory map, *On m65*),
[doc/modules/main.md § Layer 1](../../doc/modules/main.md#layer-1-_main-cold-init-one-time-setup)
(the m65 steps), [doc/modules/debugger.md § dbg_reason × command matrix](../../doc/modules/debugger.md#dbg_reason--command-matrix)
and § Break panel; [doc/platform_layer.md § Info map](../../doc/platform_layer.md#info-map).

The debug m65 PRG installed on the newest post-boot snapshot (the cold
start, the ESC mode keys and the program's base page through the
KERNAL on every ROM's) and started at `_main`, as the loader leaves it.  `M65Session` is the C64 suites'
Session on M65Emu: a command is written after the 5-column prompt in
the mode's screen and RETURN goes through the hardware typing queue;
`idle()` runs until main_loop polls with no key waiting.  The screen
is read where the VIC-IV shows it.

- T7: the cold start reaches main_loop_top with no cse_brk_handler and
  no cse_recover on the way (Principle 16's watchers); the splash and
  the prompt at 80 x 25.
- T8: `?`, `m` (16 bytes a row in 80 columns, 8 in 40; edits past 8),
  `.`, `d`, `r` (one row in 80, two in 40, each re-executing), `i`
  (the m65 rows, `b.aaaa-bbbb`), an 80-column command line, ESC 4 / 5
  at the prompt, the break panel and `t`'s re-print in both widths.
- T9: `j`, `g`, `c`, `t`, `o`, `b`, `r`, `d` typed, and the
  dbg_reason x command matrix through the REPL.
(P2's T7-T9.)  P4: the cold start selects the 45GS02; `u` and `.cpu`
take the m65 set (T6); `d` / `.` rows have five byte columns, `.`
re-entry keeps a 16-bit branch's width (T8).  Slice 3 (repl.md § Banks):
flat addresses, the map in `r` and `M`, far starts, flat breakpoints
(F1-F4); `?` in 32 bits and `;?expr range` (F5a); `g` far-starting a
flat `main`, `.` and the same-bank rule, RESTORE in `a` leaving no bank (F5b);
the address arguments of `@`, `j`, `b` and `m` as 32-bit expressions,
flat when their width is FAR (F5c).  `.` hands its line to asm_line:
the 65CE02's accumulator form (`inc a`), an undefined operand as
`;?expr undef` (repl.md § The `.` command in detail).
"""

import copy
import re

import pytest

from m65emu import M65Emu
from m65emu.harness import CSE_BP, flat
from test_kernel_transition import _local_after, _scr, DBG_NMI

DBG_NONE, DBG_RTS, DBG_BRK = 0, 1, 2     # src/dbg_reason.inc
ESC, RETURN = 0x1B, 0x0D
USER = 0x3000                            # user code, bank 0


class M65Session:
    """Cold start from `_main`, then commands typed on the prompt row.
    The cold start runs once per (PRG, snapshot); each session is a copy
    of that booted machine (testing.md § The suite's budget)."""

    _booted = {}

    def __init__(self, prg, snapshot):
        prg_path, map_path = prg
        key = (str(prg_path), str(map_path), id(snapshot))
        if key not in M65Session._booted:
            e = self.e = M65Emu(snapshot)
            e.install_prg(prg_path, map_path)
            self.WAIT = _local_after(map_path, "main_loop", "@wait")
            self.cold_hits = e.run_until_with_watch(
                e.sym("main_loop_top"), [e.sym("cse_brk_handler"), e.sym("cse_recover")],
                max_cycles=5_000_000)
            self.idle()
            M65Session._booted[key] = (snapshot, copy.deepcopy(e), self.WAIT,
                                       list(self.cold_hits))
        _, e, self.WAIT, hits = M65Session._booted[key]
        self.e = copy.deepcopy(e)
        self.cold_hits = list(hits)

    # ── CSE's cells (under the CSE map) ──
    def cell(self, name):
        return self.e.cell(name)

    def v(self, name):
        return self.e.memory[self.cell(name)]

    def w(self, name):
        a = self.cell(name)
        return self.e.memory[a] | self.e.memory[a + 1] << 8

    def call(self, name, **regs):
        """jsr a CSE routine from the idle main_loop (B = CSE_BP), then
        put PC and SP back."""
        cpu = self.e.cpu
        pc, sp = cpu.pc, cpu.sp
        self.e.jsr(self.e.sym(name), b=CSE_BP, **regs)
        cpu.pc, cpu.sp = pc, sp

    # ── the user's memory (bank 0) ──
    def poke(self, addr, data):
        for k, b in enumerate(data):
            self.e.memory.write_flat(flat(0, addr + k), b)

    def peek(self, addr, n=1):
        return [self.e.memory.read_flat(flat(0, addr + k)) for k in range(n)]

    # ── the screen ──
    @property
    def width(self):
        return self.v("scr_width")

    @property
    def height(self):
        return self.v("scr_height")

    def row(self, r):
        return self.e.screen_text(r)

    def rows(self):
        return [self.row(r) for r in range(self.height)]

    def screen(self):
        return "\n".join(self.rows())

    def write_row(self, r, text, col=0):
        base = flat(self.v("scr_bank"), 0x0800 + r * self.width)
        for k in range(col, self.width):
            self.e.memory.write_flat(base + k, 0x20)
        for k, ch in enumerate(text):
            self.e.memory.write_flat(base + col + k, _scr(ch))

    # ── driving main_loop ──
    def idle(self, max_steps=3_000_000):
        """Run until main_loop polls with no key waiting — through the
        harness's run loop, so its traps (the virtual drive's) serve."""
        e, cpu = self.e, self.e.cpu
        key = self.cell("io_key")
        end = e._steps + max_steps
        while not (cpu.pc == self.WAIT and not e.keyboard.queue and e.memory[key] == 0):
            if e._steps >= end:
                raise TimeoutError(f"main_loop not idle, pc=${cpu.pc:04X}")
            if cpu.pc == self.WAIT:
                e.run_steps(1)                  # on past the poll
            try:
                e.run_until(self.WAIT, max_cycles=max(1, end - e._steps))
            except TimeoutError:
                raise TimeoutError(f"main_loop not idle, pc=${cpu.pc:04X}") from None

    def keys(self, data, **kw):
        self.e.inject_keys(data)
        self.idle(**kw)

    def start(self, cmd):
        """Write `cmd` after the prompt (where the cursor waits: `AAAA:`
        or a flat `H.AAAA:`) and queue RETURN."""
        r, c = self.v("io_cy"), self.v("io_cx")
        self.write_row(r, cmd, col=c)
        self.e.memory[self.cell("io_cx")] = c + len(cmd)
        self.e.inject_key(RETURN)

    def line(self, text, **kw):
        """Write `text` over the whole prompt row — a row with its own
        address prefix, as a recalled row is — and RETURN on it."""
        r = self.v("io_cy")
        self.write_row(r, text, col=0)
        self.e.memory[self.cell("io_cx")] = len(text)
        self.e.inject_key(RETURN)
        self.idle(**kw)

    def type(self, cmd, **kw):
        self.start(cmd)
        self.idle(**kw)

    def enter_on(self, r):
        """RETURN on screen row `r` (a row recalled by cursor-up)."""
        self.e.memory[self.cell("io_cy")] = r
        self.e.memory[self.cell("io_cx")] = 0
        self.keys(bytes([RETURN]))

    def mode(self, key):
        self.keys(bytes([ESC, ord(key)]))

    def find(self, pattern):
        """The last row matching `pattern` (a regex), as (index, text)."""
        hits = [(k, t) for k, t in enumerate(self.rows()) if re.search(pattern, t)]
        assert hits, f"no row matches {pattern!r}:\n{self.screen()}"
        return hits[-1]


@pytest.fixture
def s(cse_m65_prg, m65_snapshot):
    return M65Session(cse_m65_prg, m65_snapshot)


@pytest.fixture
def s_each(cse_m65_prg, m65_snapshot_each):
    """Every ROM: the boot and the KERNAL's mode switch."""
    return M65Session(cse_m65_prg, m65_snapshot_each)


def mode40(s):
    s.mode("4")
    assert s.width == 40


# ── T7: the cold start ─────────────────────────────────────────────

def test_cold_start_reaches_the_prompt_without_recovery(s_each):
    """main.md § Layer 1: no cse_brk_handler / cse_recover on the way;
    80 x 25, the splash, the prompt; the 45GS02 selected (DEFAULT_CPU =
    4, build_system.md § Builds and CPU sets)."""
    s = s_each
    assert s.cold_hits == [], "cold start went through cse_brk_handler / cse_recover"
    assert (s.width, s.height) == (80, 25)
    rows = s.rows()
    assert any(r.startswith("; cse v") for r in rows)
    assert rows[24] == "2000:"
    assert (s.v("io_cy"), s.v("io_cx")) == (24, 5)
    assert s.v("asm_cpu") == 4


# ── T8: the REPL typed ─────────────────────────────────────────────

def test_m_row_is_16_bytes_in_80_columns(s):
    """repl.md *By width*: an edit takes 16 bytes; a row is 16 bytes and
    its ASCII column; read_line takes all 80 columns, so the row
    re-executes with its 16th byte (columns 52-53)."""
    data = list(range(1, 17))
    s.type("m " + " ".join(f"{b:02x}" for b in data))
    assert s.peek(0x2000, 16) == data
    assert s.w("cur_addr") == 0x2010
    s.poke(0x2000, range(0x30, 0x40))
    s.type("m $2000")
    k, row = s.find(r"^2000:m 30")
    assert row == "2000:m " + " ".join(f"{b:02x}" for b in range(0x30, 0x40)) \
        + " ;0123456789:;<=>?"                     # a space before the `;` in 80 columns
    assert s.row(k + 1) == "2010:"
    s.write_row(k, row[:52] + "ff" + row[54:])
    s.enter_on(k)
    assert s.peek(0x200F) == [0xFF]


def test_m_row_is_8_bytes_in_40_columns(s):
    """Two 8-byte rows; an edit takes past 8 (the row's 40 columns)."""
    mode40(s)
    data = list(range(1, 12))
    s.type("m " + " ".join(f"{b:02x}" for b in data))
    assert s.peek(0x2000, 11) == data
    assert s.w("cur_addr") == 0x200B
    s.poke(0x2000, range(0x30, 0x40))
    s.type("m $2000")
    k, _ = s.find(r"^2000:m 30")
    assert s.row(k) == "2000:m 30 31 32 33 34 35 36 37;01234567"
    assert s.row(k + 1) == "2008:m 38 39 3a 3b 3c 3d 3e 3f;89:;<=>?"


REG80 = r"^r pc:[0-9a-f]{4} a:[0-9a-f]{2} x:[0-9a-f]{2} y:[0-9a-f]{2} " \
        r"z:([0-9a-f]{2}) b:([0-9a-f]{2}) s:[0-9a-f]{2} [nvebdizcNVEBDIZC]{8}" \
        r" ml:[0-9a-f]{4} mh:[0-9a-f]{4}$"            # the MAP (slice 3, F2)
REG40 = r"^r pc:[0-9a-f]{4} a:[0-9a-f]{2} x:[0-9a-f]{2} y:[0-9a-f]{2} " \
        r"s:[0-9a-f]{2} [nvebdizcNVEBDIZC]{8}$"


def test_r_is_one_row_in_80_columns_and_re_executes(s):
    """debugger.md § `r`: one row with z, b and the map; it re-executes.
    Bit 5 of the flags is the 45GS02's E (a run starts with P = $20):
    `e` clears it, `E` sets it, `-` clears it as any flag."""
    s.type("r a:05 z:07 b:09")
    k, row = s.find(REG80)
    assert re.match(REG80, row).groups() == ("07", "09")
    assert row.split()[8] == "nvEbdizc", row
    assert row.endswith(" ml:e000 mh:8300")
    assert (s.v("reg_a"), s.v("reg_z"), s.v("reg_b")) == (5, 7, 9)
    s.write_row(k, row.replace("z:07", "z:11"))
    s.enter_on(k)
    assert s.v("reg_z") == 0x11
    for flags, e in (("nvebdizc", 0), ("nvEbdizc", 0x20), ("nv-bdizc", 0)):
        s.type(f"r {flags}")
        assert s.v("reg_p") & 0x20 == e, flags


def test_q_shows_16_bits_and_32(s):
    """repl.md `?`: within 16 bits the 16-bit form with its binary (80
    columns); above, the 32-bit form; quoted characters, the first the
    low byte, and the row ends with the value's characters."""
    for expr, tail in (('"ab"', '$4241  16961  %0100001001000001  "ab"'),
                       ('"abcd"', '$44434241  1145258561  "abcd"')):
        s.type(f"? {expr}")
        s.find("^; *" + re.escape(tail) + "$")


def test_q_in_40_columns_has_no_16_bit_binary(s):
    mode40(s)
    s.type("? $4241")
    s.find(r'^; \$4241  16961  "ab"$')


def test_r_is_two_rows_in_40_columns_each_re_executing(s):
    mode40(s)
    s.type("r z:07 b:09")
    k, _ = s.find(REG40)
    assert s.row(k + 1) == "r z:07 b:09 ml:e000 mh:8300"
    s.write_row(k + 1, "r z:21 b:22")
    s.enter_on(k + 1)
    assert (s.v("reg_z"), s.v("reg_b")) == (0x21, 0x22)
    k, row = s.find(REG40)
    s.write_row(k, re.sub(r"a:..", "a:33", row))
    s.enter_on(k)
    assert s.v("reg_a") == 0x33


INFO = ["; zp   0.000a-008f   134b free",
        "; zp   0.00fb-00ff     5b free",
        "; low  0.1600-1eff  2304b free",
        "; cse  0.1f00-1fff base",
        "; work 0.2000-bfff 40960b free",
        "; ext  1.2000-f6ff 55040b free",
        "; cse  3.2000-7fff code",
        "; cse  3.8000-bfff data",
        "; ext  4.0000-ffff 65536b free",
        "; ext  5.0000-ffff 65536b free"]


def test_i_prints_the_m65_rows_with_their_banks(s):
    """platform_layer.md § Info map: the rows in bank order, a loaded
    source in bank 2 between ext 1 and cse 3."""
    s.call("ed_ensure_init")
    for ch in b" nop\r":
        s.call("gb_insert", a=ch)
    lo, hi = s.w("clip_base"), 0xC000             # clip_base up to BUF_END
    assert 0x4000 <= lo < hi <= 0xC000           # the source region's offsets
    s.type("i")
    k, _ = s.find(r"^; zp   0\.000a")
    rows = s.rows()[k:k + len(INFO) + 2]
    assert rows[:6] == INFO[:6] and rows[7:11] == INFO[6:]
    assert re.match(rf"^; src  2\.{lo:04x}-{hi - 1:04x} ", rows[6]), rows[6]
    assert rows[11] == "2000:"


@pytest.mark.parametrize("key,width,height", [("4", 40, 25), ("5", 80, 50)])
def test_esc_mode_at_the_prompt_clears_and_prompts(s_each, key, width, height):
    """main.md § REPL mode keys, on each ROM's KERNAL.  In 80 x 50 bank 4
    holds the screen (4.0800-4.179F): `i` has no bank-4 row."""
    s = s_each
    s.type("? 1")
    s.mode(key)
    assert (s.width, s.height) == (width, height)
    rows = s.rows()
    assert rows[height - 1] == "2000:"
    assert all(t == "" for t in rows[:height - 1])
    s.type("? 2")                                  # the REPL goes on in the mode
    s.find(r"^;   \$02")
    if key == "5":
        s.type("i")
        k, _ = s.find(r"^; zp   0\.000a")
        assert s.rows()[k:k + 9] == INFO[:8] + INFO[9:]
        assert s.row(k + 9) == "2000:"


def test_esc_alone_only_arms(s):
    """main.md § REPL mode keys: ESC arms the mode switch and leaves the
    screen; the next key (here RETURN) ends the sequence and is
    handled as usual."""
    s.type("? 1")
    before = s.rows()
    s.keys(bytes([ESC]))
    assert s.rows() == before
    s.type("? 2")
    s.find(r"^;   \$02")
    s.find(r"^;   \$01")
    assert (s.width, s.height) == (80, 25)


def test_esc_mode_with_a_session_shows_the_prompt_alone(s):
    """main.md § main_loop_top: a redraw is not a return from userland —
    ESC 5 with a live session clears the screen and prompts; the break
    panel is not printed again, the session is kept and `c` resumes."""
    s.poke(0x3000, [0xA2, 0x07, 0x00, 0x00, 0xE8, 0x60])   # LDX #7; BRK; INX; RTS
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK
    s.mode("5")
    rows = s.rows()
    assert rows[s.height - 1] == "3002:" and all(t == "" for t in rows[:-1]), \
        "the redraw printed the break panel again:\n" + s.screen()
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 8


@pytest.mark.parametrize("key,panel", [("8", 3), ("4", 4)])
def test_break_panel_and_t_re_print(s, key, panel):
    """The panel is tag, `r` (one row in 80 columns, two in 40) and
    disassembly; `t` moves up by the panel's height, so the pre-step
    row overwrites the tag row and nothing of the old panel stays."""
    if key != "8":
        s.mode(key)
    s.poke(USER, [0xEA, 0xEA, 0xE8, 0xEA, 0x60])   # NOP NOP INX NOP RTS
    s.type("b $3001")
    s.type("j $3000")
    rows = s.rows()
    h = s.height
    assert rows[h - 1] == "3001:"
    assert rows[h - 2 - panel] .startswith("2000:j $3000")
    assert rows[h - 1 - panel] == "; brk 1 at $3001"
    assert rows[h - 2] == "3001:.  ea              eom"
    s.type("t")
    rows = s.rows()
    assert rows[h - 1] == "3002:"
    assert rows[h - 2 - panel] == "3001:.  ea              eom"   # the pre-step row
    assert rows[h - 3 - panel].startswith("2000:j $3000")
    assert rows[h - 1 - panel] == "; brk at $3002"
    assert rows[h - 2] == "3002:.  e8              inx"


# ── T9: the debugger typed, the matrix through the REPL ───────────
# (debugger.md § dbg_reason x command matrix)

def test_j_runs_to_rts(s):
    """`r` sets what the program starts with; `j` runs to its RTS; after
    it `c` and `t` have no context; `g` runs at cur_addr (no main)."""
    s.poke(USER, [0x8D, 0x00, 0x31, 0xE8, 0x60])    # STA $3100; INX; RTS
    s.type("r a:5a x:00")
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1
    assert s.peek(0x3100) == [0x5A]
    s.find(r"^; rts$")
    for cmd in ("c", "t"):
        s.type(cmd)
        assert s.row(s.v("io_cy") - 1) == ";?no ctx", cmd
    s.poke(0x3100, [0])
    s.type("@ $3000")
    s.type("g")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 2
    assert s.peek(0x3100) == [0x5A]


def test_user_brk_panel_and_c_skips_it(s):
    s.poke(USER, [0xEA, 0x00, 0x42, 0xE8, 0x60])    # NOP BRK $42 INX RTS
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
    s.find(r"^; brk at \$3001$")
    s.find(REG80)
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1


def test_b_list_and_bp_hit_then_c_deletes_it(s):
    """`b` lists the physical byte (slice 3, F4); at the hit `d` shows
    the program's bytes, not the patch; `c` runs on and the byte is the
    program's again."""
    s.poke(USER, [0xEA, 0xE8, 0x60])                # NOP INX RTS
    s.type("b $3001")
    s.find(r"^; bp 1: 0\.3001$")
    s.type("j $3000")
    assert s.w("brk_pc") == 0x3001
    s.type("@ $3000")
    s.type("d")
    s.find(r"^3001:\.  e8 +inx$")
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1
    assert s.peek(0x3001) == [0xE8]


def test_o_steps_over_and_t_into_a_jsr(s):
    """debugger.md § `t`, `o`."""
    s.poke(USER, [0x20, 0x10, 0x30, 0x20, 0x10, 0x30, 0xE8, 0x60])   # JSR; JSR; INX; RTS
    s.poke(0x3010, [0xC8, 0x60])                    # INY; RTS
    s.type("b $3000")
    s.type("j $3000")
    s.type("o")
    assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3003
    assert s.v("reg_y") == 1
    s.type("t")
    assert s.w("brk_pc") == 0x3010


def test_t_without_a_session_is_a_cold_preview(s):
    """With no session `c` has no context; `t` previews (`; dbg at`);
    `c` from the preview is a fresh start."""
    s.type("c")
    s.find(r"^;\?no ctx$")
    assert s.v("dbg_reason") == DBG_NONE
    s.poke(USER, [0xE8, 0x60])
    s.type("@ $3000")
    s.type("t")
    assert s.v("dbg_reason") == DBG_BRK
    s.find(r"^; dbg at \$3000$")
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1


def test_j_g_in_a_session_ask(s):
    """In a BRK session `g` asks; N keeps the session and the prompt;
    `j` asks too, and Y ends the session and runs."""
    s.poke(USER, [0xEA, 0x00, 0x00, 0x60])
    s.poke(0x3010, [0xE8, 0x60])
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK
    before = prompt(s)
    s.start("g")                                    # the query waits for its key
    s.keys(b"N")
    s.find(r"^;!go\? y/n")
    assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
    assert prompt(s) == before
    s.start("j $3010")
    s.keys(b"Y")
    assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1


# ── P4 T6, P4b T3: `.cpu` and `u` on m65 — the set {6502, 4510, 45gs02} ──

def test_u_selects_the_m65_set(s):
    """A member selects itself and is marked; the 6510 is refused and
    the CPU stays."""
    s.type("u")
    s.find(r"^; cpu: 6502 4510 45gs02\*$")
    s.type("u 4510")
    assert s.v("asm_cpu") == 3
    s.find(r"^; cpu: 6502 4510\* 45gs02$")
    s.type("u 6510")
    assert s.v("asm_cpu") == 3
    s.find(r"^; cpu: 6502 4510\* 45gs02$")


def test_cpu_directive_on_m65(s):
    """asm_src.md § `.cpu`: it governs the lines after it — `stz` and
    `taz` from the 4510 on, `ldq` on the 45GS02 only (one error); the
    REPL's CPU is kept."""
    s.call("ed_ensure_init")
    src = "\xa0.cpu 4510\r\xa0.org $3000\r\xa0stz $12\r\xa0taz\r\xa0ldq $12\r"
    for ch in src.upper().encode("latin-1"):
        s.call("gb_insert", a=ch)
    s.type("a", max_steps=6_000_000)
    assert s.w("asm_errors") == 1
    assert s.v("asm_cpu") == 4


# ── P4 T8: the REPL's rows on m65 — five byte columns (D-P4-1, D-P4-2) ──

def test_d_rows_have_five_columns_and_fit_40(s):
    mode40(s)
    s.poke(USER, [0xE2, 0x12, 0x42, 0x42, 0xEA, 0xB2, 0x10])   # lda ($12,sp),y; ldq [$10],z
    s.type("@ $3000")
    s.type("d")
    k, row = s.find(r"^3000:\.  e2 12           lda  \(\$12,sp\),y$")
    assert len(row) == 39 and row.index("lda") == 24      # 24 + `lda  ($12,sp),y` (15: the 4-wide column)
    assert s.row(k + 1) == "3002:.  42 42 ea b2 10  ldq  [$10],z"   # a 4-wide mnemonic column


def test_dot_pokes_five_bytes(s):
    """repl.md § The `.` command: an m65 form assembles its five bytes
    with its echo; five pairs poke five; a sixth pair is ;?syntax and
    nothing is written."""
    s.type("@ $3000")
    s.type(". staq $1234")
    assert s.peek(0x3000, 5) == [0x42, 0x42, 0x8D, 0x34, 0x12]
    s.find(r"^3000:\.  42 42 8d 34 12  stq  \$1234$")      # `stq`: the disassembler's name
    s.type(". 42 42 ea b2 10")
    assert s.peek(0x3005, 5) == [0x42, 0x42, 0xEA, 0xB2, 0x10]
    s.find(r"^3005:\.  42 42 ea b2 10  ldq  \[\$10\],z$")
    s.poke(0x300A, [0] * 6)
    s.type(". a9 42 ea ea ea ea")
    s.find(r"^;\?syntax$")
    assert s.peek(0x300A, 6) == [0] * 6


def test_return_on_an_unchanged_d_row_writes_the_same_bytes(s):
    """repl.md § `.` mode 2: the bytes match, the row re-assembles to
    them and runs on (a 16-bit branch in reach; a five-byte form)."""
    for raw in ([0xD3, 0x02, 0x00], [0x42, 0x42, 0xEA, 0xB2, 0x10]):
        s.poke(USER, raw + [0xEA] * 5)
        s.type("@ $3000")
        s.type("d")
        k, row = s.find(r"^3000:\.")
        s.enter_on(k)
        assert s.peek(USER, len(raw) + 1) == raw + [0xEA], row
        assert s.w("cur_addr") == USER + len(raw), row


def test_a_typed_branch_takes_the_usual_width(s):
    """repl.md § `.` mode 2: a typed `bne` is 8-bit; an edited 16-bit row
    stays REL16 even in reach; a re-entry refused before asm_line runs
    leaves no REL16 request behind for the next line."""
    s.poke(USER, [0xD3, 0x02, 0x00])
    s.type("@ $3000")
    s.type(". d3 02 00 bne nosuchlabel")
    s.type("@ $3100")
    s.type(". bne $3104")
    assert s.peek(0x3100, 2) == [0xD0, 0x02]
    s.type("@ $3000")
    s.type(". d3 02 00 bne $3010")
    assert s.peek(USER, 3) == [0xD3, 0x0E, 0x00]          # $3010 - ($3000 + 2)


# ── the program's base page (userland_contract.md § 3 On m65: memory regions, Zero page) ──

USER_BP = [*range(0x0A, 0x90), *range(0xFB, 0x100)]   # $0A-$8F, $FB-$FF


def fill_user_bp(s):
    """A pattern in the program's base-page cells; returns it."""
    pat = {a: (a * 37 + 0x5B) & 0xFF for a in USER_BP}
    for a, v in pat.items():
        s.poke(a, [v])
    return pat


def user_bp(s):
    return {a: s.peek(a)[0] for a in USER_BP}


# A program's BSOUT output joins the REPL's (userland_contract.md § 6;
# repl.md § hygiene_after_userland): three lines, from wherever the
# command was typed.  The escape (the Maintenance pass, 2026-11-29): CSE
# printed `; rts` from its own io_cy, over the output, unless the prompt
# was on the bottom row.
THREE = [0xA2, 0x00,                    # $3000 LDX #0
         0xBD, 0x20, 0x30,              #       LDA $3020,X
         0xF0, 0x06,                    #       BEQ $300D
         0x20, 0xD2, 0xFF,              #       JSR BSOUT
         0xE8,                          #       INX
         0xD0, 0xF5,                    #       BNE $3002
         0x60]                          # $300D RTS
LINES = b"LINE1\rLINE2\rLINE3\r\x00"      # $3020


@pytest.mark.parametrize("key", [None, "5"], ids=["80x25", "80x50"])   # the two screen banks
def test_a_programs_output_stays_above_the_prompt(s, key):
    if key:
        s.mode(key)
    s.poke(USER, THREE)
    s.poke(USER + 0x20, list(LINES))
    s.type("x")                                           # the prompt off the bottom row
    s.type(f"j ${USER:x}")
    rows = [r.rstrip() for r in s.rows()]
    k = rows.index("line1")
    assert rows[k:k + 4] == ["line1", "line2", "line3", "; rts"], s.screen()


def test_a_step_over_bsout_keeps_its_output(s):
    s.poke(USER, [0xA9, 0x48, 0x20, 0xD2, 0xFF, 0xA9, 0x0D, 0x20, 0xD2, 0xFF, 0x60])
    s.type("x")
    s.type(f"@ ${USER:x}")
    for _ in range(4):                                    # LDA, JSR (over), LDA, JSR
        s.type("o")
    rows = [r.rstrip() for r in s.rows()]
    assert "h" in rows, s.screen()                         # the H and its CR, kept


def test_a_session_leaves_the_programs_base_page_alone(s_each):
    """$0A-$8F and $FB-$FF are the program's: through a run that calls
    BSOUT, steps, the 80 x 50 switch and back, and the editor, neither
    CSE nor the KERNAL writes them — on each ROM's KERNAL (Tier X's
    test_m65_boot holds it on xmega65's one)."""
    s = s_each
    pat = fill_user_bp(s)
    s.poke(USER, [0xA9, 0x48, 0x20, 0xD2, 0xFF, 0x60])   # LDA #'H' · JSR BSOUT · RTS
    for cmd in [f"@ ${USER:x}", "t", "t", "t"]:
        s.type(cmd)
    s.find(rf"^; brk at \${USER + 5:04x}")                 # stepped over the JSR
    s.type("c")
    k, _ = s.find(r"^; rts")                              # and ran through BSOUT
    assert re.match(r"r pc:.... a:48 ", s.row(k + 1))      # to its RTS
    s.mode("5")
    s.mode("8")
    s.keys(bytes([0x03]))                                 # into the editor
    s.keys(b"AB\r")
    s.keys(bytes([0x03]))                                 # and out
    assert user_bp(s) == pat


# ── flat addresses (slice 3, F1: repl.md § Banks) ──────────────────

def fpeek(s, bank, addr, n=1):
    return [s.e.memory.read_flat(flat(bank, addr + k)) for k in range(n)]


def fpoke(s, bank, addr, data):
    for k, b in enumerate(data):
        s.e.memory.write_flat(flat(bank, addr + k), b)


def prompt(s):
    return s.row(s.v("io_cy")).rstrip()


def test_del_keeps_a_flat_prompt(s):
    """main.md § REPL mode keys: DEL deletes the command character after
    the prompt, never the prompt — a flat one (`:` in column 6) too."""
    want = "4.2000:"
    s.type("@ 4.2000")
    assert prompt(s) == want and s.v("io_cx") == len(want)
    s.keys(b"M")                                # PETSCII m
    assert prompt(s) == want + "m"
    s.keys(bytes([0x14] * 3))                   # the m, then two refused
    assert prompt(s) == want and s.v("io_cx") == len(want)


def test_home_goes_after_a_flat_prompt(s):
    """main.md § REPL mode keys: HOME rests after a flat prompt's `:`
    (column 7 on `4.2000:`), at column 0 on a row without a prompt."""
    s.type("@ 4.2000")
    s.keys(b"MM")                               # "4.2000:mm"
    s.keys(bytes([0x13]))                       # HOME
    assert prompt(s) == "4.2000:mm" and s.v("io_cx") == 7
    r = s.v("io_cy")
    s.write_row(r, "; a note, no prompt")
    s.e.memory[s.cell("io_cx")] = 12
    s.keys(bytes([0x13]))
    assert s.v("io_cx") == 0


def test_clr_clears_the_row_to_an_empty_prompt(s):
    """main.md § REPL mode keys: CLR rewrites the cursor's row as the
    prompt show_prompt writes (the flat current address with its bank)
    and blanks the rest; the other rows are untouched — no redraw."""
    s.type("@ 4.2000")
    s.keys(b"MM")
    r, before = s.v("io_cy"), s.rows()
    s.keys(bytes([0x93]))                       # CLR
    after = s.rows()
    assert prompt(s) == "4.2000:" and s.v("io_cx") == 7
    assert after[:r] == before[:r] and after[r + 1:] == before[r + 1:]


def test_a_flat_prefix_edits_and_dumps_the_bank(s):
    s.line("4.2000:m 11 22")
    assert fpeek(s, 4, 0x2000, 2) == [0x11, 0x22]
    assert fpeek(s, 0, 0x2000, 2) != [0x11, 0x22]        # not bank 0
    fpoke(s, 4, 0x2002, range(0x41, 0x4F))
    s.line("4.2000:m")
    k, row = s.find(r"^4\.2000:m ")
    assert row == '4.2000:m 11 22 41 42 43 44 45 46 47 48 49 4a 4b 4c 4d 4e ;."abcdefghijklmn'
    assert s.row(k + 1).rstrip() == "4.2010:"
    s.write_row(k, row.replace("11 22", "33 44", 1))
    s.enter_on(k)                                         # the row re-executes
    assert fpeek(s, 4, 0x2000, 2) == [0x33, 0x44]


def test_dot_assembles_into_a_bank_at_the_low_word(s):
    """`.` at a flat address, its branch in the low word; `d` lists it."""
    s.type("@ 4.2000")
    s.type(". lda #$01")
    s.type(". bne $2000")                   # from $2004, the low word: -4
    assert fpeek(s, 4, 0x2000, 4) == [0xA9, 0x01, 0xD0, 0xFC]
    assert prompt(s) == "4.2004:"
    s.type("@ 4.2000")
    s.type("d")
    _, row = s.find(r"^4\.2002:\. ")
    assert row.split()[-2:] == ["bne", "$2000"]
    _, row = s.find(r"^4\.2000:\. ")
    assert row.split()[-2:] == ["lda", "#$01"]


def test_a_walk_carries_into_the_next_bank(s):
    """`m` walks on into bank 5; an edit across the edge lands its tail
    there; `d` lists a bank's last byte and carries."""
    s.type("@ 4.fff0")
    s.type("m")
    assert prompt(s) == "5.0000:"
    s.type("m")
    s.find(r"^5\.0000:m ")
    s.line("4.fffc:m 01 02 03 04 05 06 07 08")
    assert fpeek(s, 5, 0x0000, 4) == [5, 6, 7, 8]
    assert prompt(s) == "5.0004:"
    fpoke(s, 4, 0xFFFF, [0xEA])
    s.line("4.ffff:d")
    s.find(r"^4\.ffff:\.  ea +eom$")
    assert prompt(s) == "5.0000:"
    s.type("@ 4.0000")
    assert prompt(s) == "4.0000:"
    s.type("d 4.ffff")                            # the address as `d`'s argument
    s.find(r"^4\.ffff:\.  ea +eom$")
    assert prompt(s) == "5.0000:", "`d 4.ffff` did not list at its argument"


# The write guard (memory_design.md § The write guard): every writer
# refused where a write would stop CSE, nothing written.
GUARDED = [(0, 0x1F00, 1), (0, 0x1FF0, 16), (1, 0x1FFF, 1), (1, 0xFFFE, 2), (2, 0x0000, 2),
           (2, 0x4000, 1), (3, 0x2000, 1), (3, 0xD000, 1), (3, 0xE000, 2)]


@pytest.mark.parametrize("cmd", ["1f00:m 00",                     # CSE's page, CPU space
                                 "0.1fff:m 00",                   # CSE's page, flat
                                 "1.1fff:m 00",                   # the DOS buffers
                                 "2.4000:m 00",                   # the source region
                                 "3.2000:m 00",                   # CSE
                                 "3.d000:m 00",                   # character set B
                                 "m $e000 00",                    # the KERNAL, 3.E000
                                 "1.fffe:m 11 22 33 44",          # a flat run into bank 2
                                 "m $dffe 11 22 33 44",           # a CPU run into a ROM page
                                 "1f00:. nop",                    # `.` into CSE's page
                                 "f $1e00 $1f00 77",              # f's last byte
                                 "f $cff0 $e000 77",              # f: a later page
                                 "T $3000 $300f $1ff8"],          # T's destination
                         ids=["page-cpu", "page-flat", "dos", "source", "cse", "charset",
                              "kernal", "flat-run", "cpu-run", "dot", "fill-end",
                              "fill-page", "transfer"])
def test_the_write_guard_refuses_cse_and_the_rom_banks(s, cmd):
    """memory_design.md § The write guard: ;?range and nothing written,
    the whole run refused when any byte would land where CSE lives."""
    fpoke(s, 1, 0xFFFE, [0xAA, 0xAA])
    before = [fpeek(s, *g) for g in GUARDED]
    if ":" in cmd:
        s.line(cmd)
    else:
        s.type(cmd)
        assert prompt(s) == "2000:"                     # the address did not move
    s.find(r"^;\?range$")
    assert [fpeek(s, *g) for g in GUARDED] == before


@pytest.mark.parametrize("cmd,bank,addr", [("1600:m 5a", 0, 0x1600),   # low memory
                                           ("0.0002:m 5a", 0, 0x0002),  # the base page
                                           ("0.ff00:m 5a", 0, 0xFF00),  # the shared top page
                                           ("1.f700:m 5a", 1, 0xF700),  # bank 1's top
                                           ("800.0000:m 5a", 0x800, 0), # the Attic RAM
                                           ("1600:. lda #$5a", 0, 0x1601),
                                           ("f 0.1600 0.1600 5a", 0, 0x1600)],
                         ids=["low", "base-page", "top-page", "bank1-top", "attic",
                              "dot", "fill"])
def test_the_write_guard_takes_the_rest_of_memory(s, cmd, bank, addr):
    """memory_design.md § The write guard: everything else is written."""
    fpoke(s, bank, addr, [0x00])
    s.line(cmd) if ":" in cmd else s.type(cmd)
    assert fpeek(s, bank, addr) == [0x5A]
    assert ";?range" not in s.screen()


def test_a_flat_m_row_in_40_columns_has_no_ascii_column(s):
    s.mode("4")
    fpoke(s, 4, 0x2000, range(0x41, 0x49))
    s.line("4.2000:m")
    _, row = s.find(r"^4\.2000:m ")
    assert row.rstrip() == "4.2000:m 41 42 43 44 45 46 47 48"


def test_flat_zero_is_ram_the_cpu_view_is_the_programs_port(s):
    fpoke(s, 0, 0x0000, [0x5A])
    s.line("0.0000:m")
    _, row = s.find(r"^0\.0000:m ")
    assert row.split()[1] == "5a"
    s.line("0000:m")
    _, row = s.find(r"^0000:m ")
    assert row.split()[1] == "ff"                       # the run premise's port


def test_flat_walks_wrap_at_28_bits(s):
    s.type("@ 0.0010")
    s.type("- $20")
    assert prompt(s) == "fff.fff0:"
    s.line("0fff.fff8:m")
    assert prompt(s) == "0.0008:"


# ── h / f / T on m65: both spaces (TODO § Phase E) ──────────────────

def m_hits(s):
    return [r.split(":")[0] for r in s.rows() if re.match(r"^[0-9a-f.]+:m ", r)]


def test_h_hunts_a_bank(s):
    """The length form: a hit on the last byte, not in the tail past it."""
    fpoke(s, 4, 0x2000, [0] * 0x100)
    fpoke(s, 4, 0x2080, [0xA9, 0x42])
    fpoke(s, 4, 0x20FF, [0xA9])
    fpoke(s, 4, 0x2100, [0x42])                 # the tail past END
    s.type("h 4.2000 $100 a9 42")
    assert m_hits(s)[-2:] == ["4.2080", "4.20ff"]


def test_f_fills_a_bank_and_t_copies_the_programs_view(s):
    fpoke(s, 4, 0x2000, [0] * 16)
    s.type("f 4.2000 4.2008 11 22")
    assert fpeek(s, 4, 0x2000, 10) == [0x11, 0x22] * 4 + [0x11, 0]
    assert prompt(s) == "2000:"
    s.poke(0x3000, range(0x40, 0x50))
    s.type("T $3000 $300f 4.2000")
    assert fpeek(s, 4, 0x2000, 16) == list(range(0x40, 0x50))


@pytest.mark.parametrize("addr,want", [("$1600", "0.1600"), ("0.1000", "0.1000"),
                                       ("800.0000", "800.0000")])
def test_a_breakpoint_anywhere_else_is_taken(s, addr, want):
    """memory_design.md § The write guard: low memory, the KERNAL's pages
    in bank 0, the Attic RAM."""
    s.type(f"b {addr}")
    assert ";?range" not in s.screen()
    s.type("b")
    assert any(want in r for r in s.rows() if r.startswith("; bp 1")), s.screen()


def test_hft_range_errors(s):
    """More than 64 K, the m65's own limit."""
    fpoke(s, 4, 0x2000, [0x99] * 16)
    s.type("f 4.0000 5.0000 00")
    s.find(r"^;\?range")
    assert fpeek(s, 4, 0x2000, 16) == [0x99] * 16


# ── the program's map (slice 3, F2: repl.md § Banks, mem.md § far_user) ──

def test_a_mapped_program_is_shown_what_it_sees(s):
    """`m` reads and writes through the program's map; `M` follows it."""
    fpoke(s, 4, 0x2000, [0x5A, 0xA5])
    s.type("r ml:e400")                     # $2000-$7FFF -> 4.2000
    s.type("m $2000")
    _, row = s.find(r"^2000:m ")
    assert row.split()[1:3] == ["5a", "a5"]
    s.type("m $2000 66")                     # and an edit lands there
    assert fpeek(s, 4, 0x2000) == [0x66]
    assert fpeek(s, 0, 0x2000) != [0x66]
    s.type("M")
    s.find(r"^; map  2000-7fff 4\.2000 mapped")


def test_a_row_across_a_page_edge_is_translated_again(s):
    """`m bff8` reads the interface ROM from $C000; a write there reaches
    the RAM beneath."""
    fpoke(s, 0, 0xBFF8, range(0x30, 0x38))
    s.type("m $bff8")
    _, row = s.find(r"^bff8:m ")
    rom = fpeek(s, 2, 0xC000, 8)
    want = list(range(0x30, 0x38)) + rom
    assert row.split(";")[0].split()[1:17] == [f"{b:02x}" for b in want]
    s.type("m $c000 77")
    assert fpeek(s, 0, 0xC000) == [0x77]
    assert fpeek(s, 2, 0xC000, 8) == rom
    assert ";?range" not in s.screen()


STANDARD_MAP = ["; map  0000-1fff 0.0000",
                "; map  2000-7fff 0.2000 mapped",
                "; map  8000-bfff 0.8000",
                "; map  c000-cfff 2.c000 rom",
                "; map  d000-dfff ffd.3000 io",
                "; map  e000-ffff 3.e000 mapped"]


def test_M_lists_the_programs_map(s):
    """repl.md § `M`: the six rows and the command row, which sets the
    megabytes and $D030."""
    s.type("M")
    k, _ = s.find(r"^; map  0000-")
    assert [r.rstrip() for r in s.rows()[k:k + 6]] == STANDARD_MAP
    assert s.row(k + 6).rstrip() == "M mb:0000 d030:64"
    s.type("M mb:0000 d030:20")
    s.type("M")
    s.find(r"^M mb:0000 d030:20$")


# ── far starts (slice 3, F3: repl.md § Far starts) ─────────────────

FAR_PROG = [0xA9, 0x48, 0x20, 0xD2, 0xFF,   # $2000 LDA #'H' · JSR BSOUT
            0xA9, 0x5A, 0x60]               # $2005 LDA #$5A · RTS


def far_prog(s, bank=4):
    fpoke(s, bank, 0x2000, FAR_PROG)
    fpoke(s, 0, 0x2000, [0xEA] * 8)         # bank 0: other bytes at $2000


def ran_to_rts(s):
    k, _ = s.find(r"^; rts")
    return s.row(k + 1)


def test_j_at_a_flat_address_starts_the_bank(s):
    """Bank 0 is the plain start; a bare `j` at a flat prompt starts that
    bank (bank 4 by `j 4.2000`: the far-bp tests)."""
    s.poke(0x3000, [0xA9, 0x77, 0x60])
    s.type("j 0.3000")
    row = ran_to_rts(s)
    assert " a:77 " in row and row.rstrip().endswith("ml:e000 mh:8300")
    far_prog(s, 1)
    s.type("@ 1.2000")
    s.type("j")
    row = ran_to_rts(s)
    assert re.search(r" a:5a .* ml:e100 mh:8300", row), row


def test_a_cold_t_previews_and_steps_in_the_bank(s):
    far_prog(s)
    s.type("@ 4.2000")
    s.type("t")
    s.find(r"^; dbg at \$2000")
    s.find(r"^2000:\.  a9 48 .* lda +#\$48")
    _, row = s.find(r"^r pc:")
    assert row.rstrip().endswith("ml:e400 mh:8300")
    s.type("t")
    s.find(r"at \$2002")
    s.type("o")                                 # over the JSR into the KERNAL
    s.find(r"at \$2005")
    s.type("c")
    s.find(r"^; rts")
    assert fpeek(s, 4, 0x2000, len(FAR_PROG)) == FAR_PROG   # no BRK left behind
    assert fpeek(s, 0, 0x2000, 8) == [0xEA] * 8             # bank 0 untouched


@pytest.mark.parametrize("addr", ["4.8000", "2.2000"])    # above the window; a ROM bank
def test_a_far_start_outside_the_window_is_refused(s, addr):
    s.type("@ $3000")
    s.type(f"j {addr}")
    s.find(r"^;\?range$")
    assert prompt(s) == "3000:"


# ── flat breakpoints (slice 3, F4: debugger.md § b, breakpoints.md) ──

def test_b_takes_a_flat_address_and_a_far_start_hits_it(s):
    far_prog(s)
    s.type("b 4.2005")
    s.find(r"^; bp 1: 4\.2005$")
    s.type("j 4.2000")
    s.find(r"at \$2005")
    assert fpeek(s, 4, 0x2005) == [0xA9]                    # unpatched
    assert fpeek(s, 0, 0x2005) == [0xEA]
    s.type("b")
    s.find(r"^; bp 1: 4\.2005$")


def test_a_breakpoint_belongs_to_its_physical_byte(s):
    """A breakpoint set at $2005 in the standard map is 0.2005: a far
    start that runs bank 4 at $2005 does not stop there, and bank 0's
    byte is back when the run ends; bank 4 never held a BRK."""
    far_prog(s)
    s.type("b $2005")
    s.type("j 4.2000")
    row = ran_to_rts(s)
    assert " a:5a " in row
    assert fpeek(s, 0, 0x2005) == [0xEA]
    assert fpeek(s, 4, 0x2000, len(FAR_PROG)) == FAR_PROG


@pytest.mark.parametrize("addr", ["$d020", "$e000", "0.1f80", "1.0000", "2.4000"])
def test_a_breakpoint_where_it_cannot_work_is_refused(s, addr):
    """memory_design.md § The write guard: the I/O through the map, the
    KERNAL through it, CSE's page, the DOS buffers, banks 2-3."""
    s.type(f"b {addr}")
    s.find(r"^;\?range")
    s.type("b")
    assert all(r.rstrip().endswith("$----") or not r.startswith("; bp")
               for r in s.rows()), s.screen()


# ── 32-bit values (slice 3, F5a/F5c: expr.md § 32-bit values, repl.md § Banks) ──

@pytest.mark.parametrize("cmd", ["B 4.2000",               # a 16-bit argument
                                 "@ $10000000"])           # outside 28 bits
def test_an_argument_outside_its_width_is_expr_range(s, cmd):
    s.type(cmd)
    s.find(r"^;\?expr range$")
    assert prompt(s) == "2000:"


@pytest.mark.parametrize("expr,shown", [("4.2000+$10", "4.2010"),
                                        ("$12345-$12000", "0.0345")])   # FAR width kept
def test_at_takes_an_expression_flat_when_its_width_is_far(s, expr, shown):
    s.type(f"@ {expr}")
    assert prompt(s) == f"{shown}:"


# ── `a`, `g` and `.` in a bank (slice 3, F5b: repl.md § Banks) ──────

def _assemble(s, text):
    from test_m65_asm_src import assemble
    return assemble(s, text)


def test_g_far_starts_main_in_a_bank(s):
    assert _assemble(s, "\t.org 4.2000\rmain:\tlda #$5a\r\trts\r") == 0
    assert prompt(s) == "4.2000:"
    s.type("g")
    row = ran_to_rts(s)
    assert re.search(r" a:5a .* ml:e400 mh:8300", row), row


def test_g_with_main_outside_the_far_window_is_range(s):
    assert _assemble(s, "\t.org 1.9000\rmain:\trts\r") == 0
    s.type("g")
    s.find(r"^;\?range$")


def test_dot_at_a_flat_address_takes_its_own_banks_values(s):
    s.type("@ 4.2000")
    s.type(". jmp 4.2010")
    assert fpeek(s, 4, 0x2000, 3) == [0x4C, 0x10, 0x20]
    fpoke(s, 4, 0x2003, [0x00])
    s.type(". jmp 5.0000")                 # another bank: refused
    k, _ = s.find(r"^;\?expr range$")
    assert ". jmp 5.0000" in s.row(k - 1)
    assert fpeek(s, 4, 0x2003) == [0x00]
    s.type("B $40010")                     # the bank does not outlive `.`
    k, _ = s.find(r"^;\?expr range$")
    assert "B $40010" in s.row(k - 1)


def test_at_j_and_b_follow_a_flat_label(s):
    """repl.md § Banks F5c: the address arguments are expressions, flat
    when their width is FAR; `m`'s first word is an address unless it
    is two hex digits (then the edit bytes) — `m 2000` is decimal, and a
    label of four hex letters needs no parentheses any more."""
    assert _assemble(s, "\t.const buf $3000\r\t.const cafe $3000\r"
                        "\t.org 4.2000\rmain:\tlda #$5a\rloop:\trts\r") == 0
    s.type("@ $3000")
    s.type("@ main+3")
    assert prompt(s) == "4.2003:"
    for arg, row in (("main", r"^4\.2000:m "), ("2000", r"^07d0:m "),
                     ("cafe", r"^3000:m "), ("(cafe)", r"^3000:m ")):
        s.type("@ $5000")                  # not where the argument points
        s.type(f"m {arg}")
        s.find(row)
    s.type("@ $3000")
    s.type("m 33 44")                      # two hex digits: the edit bytes
    assert s.peek(0x3000, 2) == [0x33, 0x44]
    s.type("b loop")
    s.find(r"^; bp 1: 4\.2002$")
    s.type("j main")                       # a far start, stopped at loop
    k, _ = s.find(r"^; brk 1 at \$2002$")
    assert re.search(r" a:5a .* ml:e400 mh:8300", s.row(k + 1)), s.row(k + 1)
    s.type("m main+1 11 22")
    assert fpeek(s, 4, 0x2001, 2) == [0x11, 0x22]


def test_an_undefined_address_is_expr_undef(s):
    """Nothing runs, nothing is written."""
    s.poke(0x3000, [0xEA] * 3)
    s.type("j nosuch")
    s.find(r"^;\?expr undef$")
    assert s.v("dbg_reason") == DBG_NONE
    s.type("@ $3000")
    s.type(". jmp nosuch")
    assert s.row(s.v("io_cy") - 1) == ";?expr undef"
    assert s.peek(0x3000, 3) == [0xEA] * 3


def test_dot_takes_the_accumulator_form(s):
    """`inc a`: the 65CE02 form the C64's set lacks (asl a etc.: test_repl)."""
    s.poke(0x3000, [0x00])
    s.type("@ $3000")
    s.type(". inc a")
    assert s.peek(0x3000) == [0x1A], s.screen()


# ── RESTORE (main.md § NMI dispatch, § refresh_body) ─────────────────

def test_restore_alone_does_nothing_in_the_editor_or_at_the_prompt(s):
    """main.md § NMI dispatch: in kernel mode only RUN/STOP+RESTORE
    redraws the REPL; RESTORE alone returns to the interrupted work."""
    s.keys(b"\x03")                                     # RUN/STOP: the editor
    assert s.v("state") == 2
    s.e.press_restore()
    s.e.run_steps(2000)
    s.idle()
    assert s.v("state") == 2, "RESTORE alone left the editor"
    s.keys(b"X")
    assert s.v("ed_dirty") == 1, "the editor no longer takes keys"
    s.keys(b"\x03")                                     # back to the REPL
    s.type("? $10")
    s.find(r"^; +\$10")
    s.e.press_restore()
    s.e.run_steps(2000)
    s.idle()
    s.find(r"^; +\$10")                                  # the screen kept


def test_restore_alone_keeps_a_program_running_stop_restore_breaks(s):
    """main.md § NMI dispatch: in userland too, RESTORE alone returns
    to the program untouched (with its IRQs off); RUN/STOP+RESTORE
    breaks in."""
    prog = [0x78, 0xEE, 0x00, 0x31, 0x4C, 0x01, 0x30]       # SEI; INC $3100; JMP $3001
    s.poke(0x3000, prog)
    s.start("j $3000")
    s.e.run_steps(20_000)
    s.e.press_restore()
    s.e.run_steps(20_000)
    assert s.v("in_userland") & 0x80, "RESTORE alone broke into the program"
    count = s.e.memory[0x3100]
    s.e.run_steps(20_000)
    assert s.e.memory[0x3100] != count, "the program stopped running"
    s.e.press_stop()
    s.e.press_restore()
    s.e.run_steps(2000)
    s.e.release_stop()
    s.idle()
    assert s.v("dbg_reason") == DBG_NMI


def test_restore_mid_assembly_keeps_the_repls_cpu(s):
    """RUN/STOP+RESTORE during `a`, past a `.cpu 4510` and into a flat
    segment: refresh_body's asm_abort puts the REPL's 45gs02 back
    (asm_src.md § asm_set_cpu / asm_abort), and expr_reset leaves no
    bank and no 32-bit opt-in, so a 16-bit argument keeps its range."""
    e = s.e
    s.call("ed_ensure_init")
    for ch in b"\xa0.CPU 4510\r\xa0.ORG 4.2000\r" + b"\xa0NOP\r" * 150:
        s.call("gb_insert", a=ch)
    s.start("a")
    bank = s.cell("expr_bank")
    for _ in range(8000):
        e.run_steps(100)
        if s.v("asm_cpu") == 3 and e.memory[bank] == 4:
            break
    assert s.v("asm_cpu") == 3 and e.memory[bank] == 4, "into the flat segment"
    e.memory[s.cell("_ex_far")] = 0x80                    # as if inside a `?`
    e.press_stop(); e.press_restore(); e.run_steps(2000); e.release_stop()
    s.idle(max_steps=6_000_000)
    assert s.v("asm_cpu") == 4
    s.type("B $40010")
    s.find(r"^;\?expr range$")


@pytest.mark.parametrize("entry", ["cse_refresh", "cse_recover"])
def test_warm_start_reset_table_m65_rows(s, entry):
    """main.md § Warm-start reset table, the refresh row on m65: entered
    with the cells dirty, cse_refresh and cse_recover reset the prompt
    and key state, esc_armed, expr_reset's cells and the REPL's CPU
    (45gs02); the source is kept.  cse_recover (hw_reinit_body ->
    dbg_init) also seeds the run premise again after a far start."""
    e = s.e
    premise = [e.memory[s.cell("um_map") + k] for k in range(6)]
    far_prog(s)
    s.type("j 4.2000")
    assert s.v("run_bank") == 4
    s.call("ed_ensure_init")
    for ch in b"\xa0NOP\r":
        s.call("gb_insert", a=ch)
    kept = (s.w("gap_lo"), s.w("gap_hi"))
    dirty = {"ed_prompt": 1, "fk_chain": 1, "esc_armed": 1, "asm_cpu": 3,
             "_ex_far": 1, "expr_bank": 4}
    for name, val in dirty.items():
        e.memory[s.cell(name)] = val
    pc, sp = e.cpu.pc, e.cpu.sp
    e.jsr(0xFF47, b=0, a=0x00, carry=False)             # SYSFLAGS: a program's
    e.cpu.b, e.cpu.pc, e.cpu.sp = CSE_BP, pc, sp
    e.cpu.pc = e.sym(entry)
    s.idle()
    pc, sp = e.cpu.pc, e.cpu.sp
    e.jsr(0xFF47, b=0, carry=True)
    e.cpu.b, e.cpu.pc, e.cpu.sp = CSE_BP, pc, sp
    assert e.a & 0xA0 == 0xA0, "CSE's SYSFLAGS bits"
    assert {n: s.v(n) for n in dirty} == {"ed_prompt": 0, "fk_chain": 0, "esc_armed": 0,
                                          "asm_cpu": 4, "_ex_far": 0, "expr_bank": 0}
    assert (s.w("gap_lo"), s.w("gap_hi")) == kept
    assert s.v("state") == 1
    if entry == "cse_recover":
        assert s.v("run_bank") == 0
        assert [e.memory[s.cell("um_map") + k] for k in range(6)] == premise


# ── the break-path stack budget (TODO § Test gaps, 2026-11-21) ───────

def test_break_path_stays_within_64_bytes(s):
    """userland_contract.md § Kernel stack budget: the break (its 8-byte
    frame) and the REPL commands typed at it stay within the 64 bytes
    below the user's SP — measured from `reg_sp`."""
    from test_kernel_transition import AT_A_BREAK, LOW_SP, lowest_sp
    s.poke(USER, [0xA2, LOW_SP, 0x9A] + [0xEA] * 8)   # LDX #$A0 · TXS · NOPs
    s.type("b $3003")

    def at_a_break():
        s.type("j $3000")
        assert s.v("reg_sp") == LOW_SP
        for cmd in AT_A_BREAK:
            s.type(cmd)
    depth = LOW_SP - lowest_sp(s.e.cpu, at_a_break)
    print(f"m65 break-path depth: {depth} B")
    assert s.v("reg_sp") == LOW_SP
    assert not any(r.startswith(";?") for r in s.rows())
    assert depth <= 64


# ── the name heap's bound on m65 (TODO § Test gaps, 2026-11-21) ──────

SYM_HEAP, SYM_HEAP_END = 0xA700, 0xB000     # platform.inc (m65), CSE map
NAME_AT = 0xBF00                            # a name's scratch: REPL_SCREEN's tail


def test_name_heap_stops_below_the_repl_screen(s):
    """symtab.md § Caveats on m65: the heap ends at SYM_HEAP_END = $B000,
    where REPL_SCREEN begins — a name that does not fit is refused (C=1)
    with nothing written at $B000+, and the names before it are found."""
    mem = s.e.memory
    s.call("sym_clear")
    for a in range(SYM_HEAP_END, SYM_HEAP_END + 0x100):
        mem[a] = 0xA5

    def at(name):
        for k, ch in enumerate(name.encode() + b"\0"):
            mem[NAME_AT + k] = ch
        mem[s.cell("sym_name")], mem[s.cell("sym_name") + 1] = NAME_AT & 0xFF, NAME_AT >> 8

    names = []
    for i in range(100):
        name = f"n{i:03d}" + "x" * 34          # 38 characters + NUL
        at(name)
        for k, b in enumerate(i.to_bytes(4, "little")):
            mem[s.cell("sym_val") + k] = b
        mem[s.cell("sym_wide")] = 1
        s.call("sym_define")
        if s.e.carry:
            break
        names.append(name)
    assert len(names) == (SYM_HEAP_END - SYM_HEAP) // 39
    assert all(mem[a] == 0xA5 for a in range(SYM_HEAP_END, SYM_HEAP_END + 0x100))
    assert s.w("_st_heap") <= SYM_HEAP_END
    for i, name in enumerate(names):
        at(name)
        s.call("sym_lookup")
        assert not s.e.carry and s.w("sym_val") == i, name


# ── the function keys (main.md § Keyboard, § Layer 4; Phase D) ────────

F1, F3 = b"\x85", b"\x86"
FK_PROG = b"\xa0.ORG $3000\rMAIN:\xa0LDX #$42\r\xa0RTS\r"


def test_f1_assembles_and_runs_main(s):
    """F1 stops at an assembly error (no run); with the error gone it
    assembles and runs `main`.  `a`'s save line carries the project
    name (on m65 it was read in bank 3, slice 3 F0)."""
    from test_m65_source_editor import put_source
    bad = b"\xa0LDX #\r"
    put_source(s, FK_PROG + bad)
    s.keys(F1, max_steps=8_000_000)
    assert s.w("asm_errors") == 1
    assert not any(re.search(r"^; rts", r) for r in s.rows())
    assert s.v("fk_chain") == 0
    for _ in bad:
        s.call("gb_backspace")
    name = s.cell("cur_project_name")     # as `l "proj"` leaves it
    for k, c in enumerate(b"PROJ\0"):
        s.e.memory[name + k] = c
    s.keys(F1, max_steps=8_000_000)
    assert s.w("asm_errors") == 0
    _, row = s.find(r"^3000:s ")
    assert row.rstrip() == '3000:s "proj" $3002'
    row = ran_to_rts(s)
    assert re.search(r" x:42 ", row), row
    assert s.v("fk_chain") == 0


def _cell_at(s, r, c):
    return s.e.memory.read_flat(flat(s.v("scr_bank"), 0x0800 + r * s.width + c))


def test_f3_turns_quote_mode_on_and_off(s):
    """editor.md § Rendering: the editor shows `@[]` and a C= graphic
    as the REPL does (pet_to_scr).  F3 on: the status cell, and MEGA+K
    (a command), MEGA+A and MEGA+Z (Undo) type their graphics; F3 off."""
    from test_m65_source_editor import load_source
    load_source(s, b"@[]\xb0\r")
    status = s.height - 3
    s.keys(b"\x03")
    assert any([_cell_at(s, k, c) & 0x7F for c in range(4)]    # & $7F: the cursor
               == [0x00, 0x1B, 0x1D, 0x70] for k in range(status)), \
        "no row shows @[] and the C=+A graphic"
    assert _cell_at(s, status, 18) == 0xA0
    s.keys(F3)
    assert s.v("ed_quote") != 0 and _cell_at(s, status, 18) == 0x91
    s.keys(b"\xa1\xb0\xad")                 # MEGA+K, MEGA+A, MEGA+Z
    r, c = s.v("io_cy"), s.v("io_cx")
    assert [_cell_at(s, r, c - k) for k in (3, 2, 1)] == [0x61, 0x70, 0x6D]
    s.keys(F3)
    assert s.v("ed_quote") == 0 and _cell_at(s, status, 18) == 0xA0


def test_m_address_is_the_shared_expression(s):
    """repl.md § Banks: `m`'s address is the expression every address
    argument is — `m 2000` is decimal (the row at $07d0, as `j 2000`),
    and an edit after it lands there."""
    s.poke(0x07D0, [0x11])
    s.type("m 2000")
    s.find(r"^07d0:m 11")
    s.type("m 2000 66")
    assert s.peek(0x07D0) == [0x66]


@pytest.mark.parametrize("sp,row", [(0x5F, r"^;!stk 55$"), (0x70, None)])
def test_stack_headroom_counts_from_the_kernals_cells(s, sp, row):
    """userland_contract.md § 4, the runtime warning on m65: the headroom
    is the bytes above $0128 (reg_sp - $28), compared with the same 64 —
    SP $5F warns `;!stk 55`, SP $70 (72 left) does not."""
    s.poke(0x3000, [0xA2, sp, 0x9A, 0x00, 0x00])            # LDX #sp; TXS; BRK
    s.type("j $3000")
    assert s.v("reg_sp") == sp                                # the program's SP (its frame above)
    hits = [t for t in s.rows() if t.startswith(";!stk")]
    assert bool(hits) == (row is not None), hits
    if row:
        s.find(row)
