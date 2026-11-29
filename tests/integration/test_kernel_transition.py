"""
test_kernel_transition.py — the kernel/userland transitions on the C64.

Owner: doc/modules/debugger.md, doc/modules/main.md

Cold init, the BRK/NMI entries, the warm starts, the debugger's commands
typed through main_loop, the function keys and the no-self-modifying-code
guard, on C64Emu with the production PRG (testing.md Principle 6).

The cold init runs once per build: a `Session` is a copy of the booted
machine (testing.md § The suite's budget).
"""

import copy
import pathlib
import re

import pytest
from c64emu import C64Emu

# main.s's cold-init ZP snapshot (platform.inc, memory_design.md § Banked layout)
COLD_ZP = int(re.search(r"^COLD_ZP\s*=\s*\$([0-9A-Fa-f]+)",
                        (pathlib.Path(__file__).resolve().parents[2] / "src" /
                         "platform.inc").read_text(), re.M).group(1), 16)


# dbg_reason enum — ordered by liveness (dbg_reason.inc).
DBG_NONE = 0    # no session
DBG_RTS  = 1    # alive-but-terminal: landed at RTS/RTI or clean exit
DBG_BRK  = 2    # resumable: non-return break
DBG_NMI  = 3    # resumable: NMI


# ── Fixtures and helpers ─────────────────────────────────────────

_LOADED = {}


def _loaded(cse_prg):
    """The PRG loaded, not started: loaded once per build, copied."""
    key = tuple(map(str, cse_prg))
    if key not in _LOADED:
        e = C64Emu()
        e.load_prg(*cse_prg)
        _LOADED[key] = e
    return copy.deepcopy(_LOADED[key])


@pytest.fixture
def emu(cse_prg):
    return _loaded(cse_prg)


@pytest.fixture
def emu_per_cpu(cse_prg_per_cpu):
    """Each production debug PRG in turn (6510 / 6502), loaded."""
    return _loaded(cse_prg_per_cpu)


def _bp_count(e):
    """The set user breakpoints (slots 0-7 of bp_table, 4 bytes each), counted
    here: a slot is set when its address is not $0000 (breakpoints.md
    § Table layout)."""
    t = e.sym("bp_table")
    return sum(1 for k in range(8) if e.memory[t + 4 * k] | e.memory[t + 4 * k + 1])


def _minimal_init(emu):
    """setup_interrupts + dbg_init + reset_globals' effect, without the
    cold init: for a routine that needs only the debug state."""
    emu.jsr(emu.sym("setup_interrupts"))
    emu.jsr(emu.sym("dbg_init"))
    emu.memory[emu.sym("state")]            = 1  # ST_REPL
    emu.memory[emu.sym("cur_device")]       = 8
    emu.write_word(emu.sym("block_size"),     0x0010)
    emu.write_word(emu.sym("cur_addr"),       0x0800)
    emu.memory[emu.sym("run_user_pending")] = 0


def _local_after(map_path, scope, local):
    """Address of `local` inside `scope` from the .lbl beside the map.
    ld65 lists a scope's cheap locals just before (above) its global
    in descending address order, so scan the file backwards."""
    lines = pathlib.Path(map_path).with_suffix(".lbl").read_text().split("\n")
    seen = False
    for ln in reversed(lines):
        p = ln.split()
        if len(p) < 3:
            continue
        if p[2] == "." + scope:
            seen = True
            continue
        if seen and p[2] == "." + local:
            return int(p[1], 16)
    raise KeyError(f"{scope}/{local}")


def _scr(ch):
    """ASCII → screen code for typing onto the prompt row."""
    c = ord(ch)
    if 0x61 <= c <= 0x7A:
        return c - 0x60
    if c in (0x40, 0x5B, 0x5D):     # '@' '[' ']': screen codes $00 $1B $1D
        return c - 0x40
    return c


class Session:
    """Real cold init, then commands typed on the prompt row and
    executed by RETURN through main_loop — the path a user takes.
    `idle()` runs until main_loop polls an empty keyboard buffer.
    The cold init runs once per build; each session is a copy of that
    booted, idle machine."""

    _booted = {}

    def __init__(self, cse_prg):
        prg, map_path = cse_prg
        key = (str(prg), str(map_path))
        if key not in Session._booted:
            e = self.e = C64Emu()
            e.load_prg(prg, map_path)
            self.WAIT = _local_after(map_path, "main_loop", "@wait")
            e.run_until(e.sym("main_loop_top"), start_at=e.sym("_main"),
                        max_cycles=3_000_000)
            self.idle()
            Session._booted[key] = (e, self.WAIT)
        e, self.WAIT = Session._booted[key]
        self.e = copy.deepcopy(e)

    def v(self, name):
        return self.e.memory[self.e.sym(name)]

    def w(self, name):
        return self.e.read_word(self.e.sym(name))

    def at_idle(self, fn):
        """Run `fn` (a jsr() from the idle main_loop), then put PC and SP
        back — and the stack's top two bytes, where C64Emu's jsr() plants
        its sentinel: the idle iteration's return address to
        main_loop_top's loop (main.md § Layer 4)."""
        e, ram = self.e, self.e._mem.ram
        pc, sp, top = e._cpu.pc, e._cpu.sp, ram[0x01FE:0x0200]
        fn()
        e._cpu.pc, e._cpu.sp = pc, sp
        ram[0x01FE:0x0200] = top

    def call(self, name, **regs):
        """jsr a routine from the idle main_loop (at_idle)."""
        self.at_idle(lambda: self.e.jsr(self.e.sym(name), **regs))

    def idle(self, max_steps=3_000_000):
        """Through the emulator's run loop, so its traps (the virtual
        drive's) serve, as M65Session.idle."""
        e, cpu = self.e, self.e._cpu
        end = e._steps + max_steps
        while not (cpu.pc == self.WAIT and e.memory[0xC6] == 0):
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

    def type(self, cmd, **kw):
        """Write `cmd` after the 5-column prompt, press RETURN, and
        run until main_loop is idle again."""
        self.start(cmd)
        self.idle(**kw)

    def start(self, cmd):
        """Write `cmd` after the 5-column prompt and queue RETURN."""
        e = self.e
        base = 0x0400 + e.memory[0xD6] * 40
        for i in range(5, 40):
            e.memory[base + i] = 0x20
        for i, ch in enumerate(cmd):
            e.memory[base + 5 + i] = _scr(ch)
        e.memory[0xD3] = 5 + len(cmd)
        e.inject_keys(b"\x0d")

    def screen(self):
        return "\n".join(self.e.screen_text(r) for r in range(25))


@pytest.fixture
def session(cse_prg):
    return Session(cse_prg)


def _insert_source(s, text):
    s.at_idle(lambda: s.e.insert_text(text))


def _brk_session(s):
    """A live DBG_BRK session: b $3001, j $3000 (NOP; NOP; RTS)."""
    for i, b in enumerate((0xEA, 0xEA, 0x60)):
        s.e.memory[0x3000 + i] = b
    s.type("b $3001")
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK


# ── Cold init (main.md § Layer 1; testing.md Principles 16-18) ───

# CHRGET / CHRGOT as BASIC's cold start copies them to $73-$8A
CHRGET = bytes.fromhex("E67AD002E67BAD0002C93AB00AC920F0EF38E93038E9D060")


def _boot(cse_prg, planted):
    """Cold init from `_main`, watching the fault path; `planted`: what
    BASIC leaves in zero page after RUN ($A5 and CHRGET at $73-$8A)."""
    e = C64Emu()
    e.load_prg(*cse_prg)
    if planted:
        for a in range(0x02, 0x80):
            e.memory[a] = 0xA5
        for i, b in enumerate(CHRGET):
            e.memory[0x73 + i] = b
    hits = e.run_until_with_watch(
        e.sym("main_loop_top"), [e.sym("cse_brk_handler"), e.sym("cse_recover")],
        start_at=e.sym("_main"), max_cycles=2_000_000)
    return e, hits


def test_cold_init(cse_prg_per_cpu):
    """On every C64 build (the Principle-16 fault was layout- and
    CMOS-dependent): cold init reaches the prompt without ever entering
    cse_brk_handler or cse_recover (the silent fault-and-recover), in
    the REPL, no session.  From BASIC's zero page (step 2): CSE's ZP is
    the same as from zeroed RAM, `$80` (the user's, CHRGET's) is kept,
    and COLD_ZP holds BASIC's bytes for cse_exit_to_basic."""
    clean, hits = _boot(cse_prg_per_cpu, planted=False)
    assert hits == [], f"cold init entered the fault path: {hits}"
    assert (clean.memory[clean.sym("state")], clean.memory[clean.sym("in_userland")],
            clean.memory[clean.sym("dbg_reason")]) == (1, 0, DBG_NONE)
    dirty, hits = _boot(cse_prg_per_cpu, planted=True)
    assert hits == []
    for name in ("in_userland", "warm_cont", "kernal_out",
                 "ed_prompt", "fk_chain", "ed_quote", "ed_undo"):
        assert dirty.memory[dirty.sym(name)] == 0, name
    diff = [f"${a:02X}: ${dirty.memory[a]:02X} != ${clean.memory[a]:02X}"
            for a in range(0x02, 0x80) if dirty.memory[a] != clean.memory[a]]
    assert not diff, "ZP differs from a zeroed-RAM boot: " + ", ".join(diff)
    assert dirty.memory[0x80] == 0xC9, "the free-ZP fill reached $80"
    assert dirty.memory.ram[COLD_ZP + 0x7C - 1] == 0xC9
    assert dirty.memory.ram[COLD_ZP + 0x57 - 1] == 0xA5


def test_cold_init_terminal_state(session):
    """main.md § Layer 1 steps 8 and 11: `workstart` resolves to $0800
    and `workend` to buf_base-1; the free workspace up to CODE's page
    is $00."""
    s, e = session, session.e

    def lookup(name):
        e.write_word(e.sym("sym_name"), e.sym(name))
        s.call("sym_lookup")
        return None if e.carry else s.w("sym_val")

    assert lookup("s_workstart") == 0x0800
    assert lookup("s_workend") == (s.w("buf_base") - 1) & 0xFFFF
    s.call("cse_start")
    end = (e.a | e.x << 8) & 0xFF00                     # __BORDER_RUN__'s page
    nonzero = [hex(a) for a in range(0x0800, end) if e.memory.ram[a]]
    assert nonzero == [], f"free workspace not cleared: {nonzero[:8]}"


# ── The BRK and NMI entries ──────────────────────────────────────

def test_brk_in_kernel_routes_to_recover(session):
    """main.md § cse_brk_handler: a BRK with in_userland = 0 is CSE's
    own fault and goes to cse_recover, not to a user break."""
    e = session.e
    e.memory[e.sym("in_userland")] = 0
    for b in (0x99, 0x9B, 0x30, 0, 0, 0):       # PC+2 hi/lo, P (B=1), A, X, Y
        e.memory[0x0100 + e.sp] = b
        e.sp = (e.sp - 1) & 0xFF
    rec = e.sym("cse_recover")
    hits = e.run_until_with_watch(e.sym("main_loop_top"), [rec],
                                  start_at=e.sym("cse_brk_handler"),
                                  max_cycles=500_000)
    assert [pc for pc, _ in hits] == [rec]


def test_user_pushes_survive_a_break_and_a_resume(session):
    """userland_contract.md § Shared stack: the break's frame sits below
    the user's SP, so what the program pushed before it is still there
    when `c` resumes it."""
    s, e = session, session.e
    prog = (0xA9, 0xAB, 0x48, 0xA9, 0xCD, 0x48,     # LDA #$AB; PHA; LDA #$CD; PHA
            0xEA,                                   # NOP (the breakpoint)
            0x68, 0x8D, 0x00, 0x31,                 # PLA; STA $3100
            0x68, 0x8D, 0x01, 0x31, 0x60)           # PLA; STA $3101; RTS
    for i, b in enumerate(prog):
        e.memory[0x3000 + i] = b
    s.type("b $3006")
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS and s.v("warm_guard") == 0
    assert (e.memory[0x3100], e.memory[0x3101]) == (0xCD, 0xAB)


def test_the_users_zero_page_survives_a_break_and_a_resume(session):
    """userland_contract.md § 2, Preserved: ZP $00-$7F; zp.md § What the
    handlers read.  The program fills $02-$7F with a pattern that puts
    0 at $57 and breaks: a user break (not CSE's fault, which ran
    on the program's bytes), CSE's state kept, `m` at $50 shows the program's bytes; after `c` the program
    reads every one of them back."""
    s, e = session, session.e
    prog = (0xA2, 0x02, 0x8A, 0x49, 0x57, 0x95, 0x00,   # LDX #2; TXA; EOR #$57; STA $00,X
            0xE8, 0x10, 0xF8, 0x00, 0x42,               # INX; BPL; BRK $42
            0xA2, 0x02, 0xB5, 0x00, 0x9D, 0x00, 0x31,   # LDX #2; LDA $00,X; STA $3100,X
            0xE8, 0x10, 0xF8, 0x60)                     # INX; BPL; RTS
    for i, b in enumerate(prog):
        e.memory[0x3000 + i] = b
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK, "taken for CSE's own fault"
    assert (s.v("state"), s.v("cur_device")) == (1, 8)
    s.type("@ $50")
    s.type("m")
    assert "0050:m 07 06 05 04 03 02 01 00" in s.screen()
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS
    got = {a: e.memory[0x3100 + a] for a in range(0x02, 0x80) if e.memory[0x3100 + a] != a ^ 0x57}
    assert not got, f"the program's ZP changed: {got}"


class TestBasicRomBankedIn:
    """userland_contract.md § 5.3: a program may set $01 = $37 (BASIC ROM
    in); the border's code lies below $A000 (build_system.md § Main
    build), so a break, a clean exit and a resume work under it."""

    def _prog(self, s, tail):
        for i, b in enumerate((0xA9, 0x37, 0x85, 0x01) + tail):     # LDA #$37; STA $01; ...
            s.e.memory[0x3000 + i] = b

    def test_the_top_level_rts_is_a_clean_exit(self, session):
        s = session
        self._prog(s, (0x60,))
        s.type("j $3000")
        assert s.v("dbg_reason") == DBG_RTS and s.e.memory[1] == 0x36

    def test_a_brk_breaks_and_c_resumes(self, session):
        s = session
        self._prog(s, (0x00, 0x42, 0xA5, 0x01, 0x8D, 0x00, 0x31, 0x60))   # BRK $42; LDA $01; STA $3100; RTS
        s.type("j $3000")
        assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3004
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS and s.e.memory[0x3100] == 0x37

    def test_stop_restore_breaks_in(self, session):
        s, e = session, session.e
        self._prog(s, (0x4C, 0x04, 0x30))                           # JMP *
        s.start("j $3000")
        e.run_steps(20_000)
        e.press_stop()
        e.press_restore()
        e.run_steps(200)
        e.release_stop()
        s.idle()
        assert s.v("dbg_reason") == DBG_NMI and s.w("brk_pc") == 0x3004


def test_an_irq_during_a_resume_waits_for_the_program(session):
    """userland_contract.md § 1, debugger.md § restore_userland_state
    step 1: a resume runs with interrupts off.  The program's IRQ
    handler carries a breakpoint; an IRQ raised right after the zero-page
    swap reaches it only once the program runs, as a DBG_BRK at the
    handler — not as a kernel fault on the user's zero page."""
    s, e = session, session.e
    #   SEI; $0314 := $3100; LDA #$55; STA $0F (the user's warm_guard byte); CLI; BRK $42; JMP *
    prog = (0x78, 0xA9, 0x00, 0x8D, 0x14, 0x03, 0xA9, 0x31, 0x8D, 0x15, 0x03,
            0xA9, 0x55, 0x85, 0x0F, 0x58, 0x00, 0x42, 0x4C, 0x12, 0x30)
    for i, b in enumerate(prog):
        e.memory[0x3000 + i] = b
    for i, b in enumerate((0xEA, 0x4C, 0x31, 0xEA)):             # NOP; JMP $EA31
        e.memory[0x3100 + i] = b
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3010
    s.type("b $3100")
    s.start("c")
    e.run_until(e.sym("zp_exchange"), max_cycles=300_000)
    lo, hi = e.sym("_rtu_body"), e.sym("brk_stub")
    while not lo <= e._cpu.pc < hi:                     # the swap done, back in _rtu_body
        e.run_steps(1)
    e.schedule_irq(0)
    hits = e.run_steps(3000, watch=[e.sym("cse_recover")])
    assert hits == [], "the IRQ's breakpoint was taken for a kernel fault"
    s.idle()
    assert (s.v("dbg_reason"), s.w("brk_pc")) == (DBG_BRK, 0x3100)
    assert s.v("warm_guard") == 0 and s.w("buf_base") != 0


class TestNmiDuringATransition:
    """userland_contract.md § 1, main.md § NMI dispatch (c64):
    RUN/STOP+RESTORE at an instruction of a transition — the break's,
    from the program's BRK to handler_finalize, and the resume's, from
    run_user to the program's next instruction — is
    ignored (the transition ends with the zero pages and the break of a
    run without it) or, before the transition starts and at its last
    instruction, breaks — or refreshes the prompt — resumably.  Strided (testing.md § The suite's
    budget): each instruction's first and last visit, inside the
    zero-page swaps every 16th step."""

    # LDX #$7D; TXA; STA $02,X; DEX; BPL; BRK $42; RTS — the user's ZP
    # differs from CSE's in every cell, so a half swap shows
    PROG = (0xA2, 0x7D, 0x8A, 0x95, 0x02, 0xCA, 0x10, 0xFA, 0x00, 0x42, 0x60)
    BRK, NEXT = 0x3008, 0x300A

    def _state(self, e):
        buf = e.sym("userland_zp_buf")
        return (bytes(e.memory[a] for a in range(0x02, 0x80)),
                bytes(e.memory[buf + i] for i in range(0x80)),
                e.memory[e.sym("dbg_reason")], e.read_word(e.sym("brk_pc")))

    def _steps(self, e, end):
        c, pcs = copy.deepcopy(e), []
        while c._cpu.pc != end:
            pcs.append(c._cpu.pc)
            c.run_steps(1)
        first, last = {}, {}
        for k, pc in enumerate(pcs):
            first.setdefault(pc, k)
            last[pc] = k
        return sorted(set(first.values()) | set(last.values())
                      | set(range(0, len(pcs), 16))), c

    def _nmi(self, e, k):
        c = copy.deepcopy(e)
        c.press_stop()
        c._latch_restore()
        c.schedule_nmi(k)
        return c

    def _resume_to_rts(self, s, c):
        """The NMI broke in, or (before the resume's transition) took
        the kernel's refresh with the session kept: `c` resumes the
        session to `; rts`."""
        s.e = c
        c.release_stop()
        s.idle()
        assert s.v("dbg_reason") in (DBG_BRK, DBG_NMI)
        for _ in range(2):                  # a break at the BRK's entry
            s.type("c")                     #   meets the BRK again
            if s.v("dbg_reason") == DBG_RTS:
                return
        raise AssertionError(f"dbg_reason {s.v('dbg_reason')} after c")

    def _check_breaks(self, s, broke, want):
        """The runs whose NMI was not ignored: each captured the user's
        whole zero page and kept the session; the first and the last of
        them (straight-line code between: one mechanism) resume to
        `; rts`."""
        for i, c in enumerate(broke):
            assert c.memory[c.sym("dbg_reason")] in (DBG_BRK, DBG_NMI)
            assert self._state(c)[1][0x80:] == want[1][0x80:]
            if i in (0, len(broke) - 1):
                self._resume_to_rts(copy.copy(s), c)

    def _broke(self, s):
        e = s.e
        for i, b in enumerate(self.PROG):
            e.memory[0x3000 + i] = b
        s.start("j $3000")
        e.run_until(self.BRK, max_cycles=200_000)

    def test_on_the_break_path(self, session):
        s, e = session, session.e
        self._broke(s)
        end = e.sym("handler_finalize")
        ks, ref = self._steps(e, end)
        want = self._state(ref)
        assert want[2] == DBG_BRK
        broke = []
        for k in ks:
            c = self._nmi(e, k)
            c.run_until(end, max_cycles=20_000)
            if self._state(c) != want:
                broke.append(c)
        self._check_breaks(s, broke, want)

    def test_on_the_breaks_tail(self, session):
        """main.md § BRK dispatch: the transition ends at handler_finalize's
        `txs`, after unpatch_all and the hygiene; an NMI at any step of
        that tail is ignored, so a breakpoint's byte is the program's at
        the prompt and after `c` (breakpoints.md § unpatch_all: the byte
        is written before the slot's flag is cleared).  unpatch_all's
        steps whole, the hygiene strided."""
        s, e = session, session.e
        for i, b in enumerate((0xEA, 0xEA, 0x60)):
            e.memory[0x3000 + i] = b
        s.type("b $3001")
        s.start("j $3000")
        e.run_until(e.sym("handler_finalize"), max_cycles=200_000)
        ks, _ = self._steps(e, e.sym("main_loop_top"))
        last = ks[-1]
        for k in sorted(set(range(1, 25)) | set(range(1, last, 12)) | set(range(last - 24, last + 1))):
            c = self._nmi(e, k)                         # unpatch_all whole, the rest strided
            c.run_until(e.sym("main_loop_top"), max_cycles=20_000)
            assert c.memory[0x3001] == 0xEA, f"NMI at step {k}: the byte is ${c.memory[0x3001]:02X}"
            assert c.memory[c.sym("dbg_reason")] == DBG_BRK, f"NMI at step {k}"
        c = self._nmi(e, ks[-1] // 2)
        c.run_until(e.sym("main_loop_top"), max_cycles=20_000)
        s.e = c
        c.release_stop()
        s.idle()
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS and c.memory[0x3001] == 0xEA

    def test_on_the_resume_path(self, session):
        s, e = session, session.e
        self._broke(s)
        s.idle()
        s.start("c")
        e.run_until(e.sym("run_user"), max_cycles=200_000)
        ks, ref = self._steps(e, self.NEXT)
        want = self._state(ref)
        broke = []
        for k in ks:
            c = self._nmi(e, k)
            try:
                c.run_until(self.NEXT, max_cycles=5_000)
            except TimeoutError:
                broke.append(c)
                continue
            assert self._state(c) == want, f"NMI at step {k}"
        self._check_breaks(s, broke, want)


class TestDecimalFlag:
    """main.md § cse_brk_handler / cse_nmi_handler: every kernel entry
    clears D before its first arithmetic; the user's D survives in
    reg_p (userland_contract.md § 2)."""

    def test_sed_rts_is_clean_exit(self, session):
        s = session
        s.e.memory[0x3000] = 0xF8          # SED
        s.e.memory[0x3001] = 0x60          # RTS
        s.type("j $3000")
        assert s.v("warm_guard") == 0 and s.v("dbg_reason") == DBG_RTS, \
            "decimal-mode user exit must classify as a clean rts"
        assert s.v("reg_p") & 0x08, "user's D flag kept in reg_p"
        assert not s.e._cpu.p & 0x08, "kernel runs with D clear"
        s.type("+ $0a")
        assert s.w("cur_addr") == 0x300A

    def test_nmi_with_d_set_captures_sp(self, session):
        s = session
        for i, b in enumerate((0xF8, 0x4C, 0x01, 0x30)):   # SED; JMP *
            s.e.memory[0x3000 + i] = b
        s.start("j $3000")
        s.e.run_steps(20_000)
        s.e.press_stop()                    # RUN/STOP+RESTORE
        s.e.press_restore()
        s.e.run_steps(200)
        s.e.release_stop()
        s.idle()
        assert s.v("warm_guard") == 0
        assert s.v("dbg_reason") == DBG_NMI
        assert s.v("reg_sp") == 0xFD, f"reg_sp=${s.v('reg_sp'):02X}"
        assert s.v("reg_p") & 0x08
        assert not s.e._cpu.p & 0x08


class TestIrqKeepsBanking:
    """userland_contract.md § 5.3: an IRQ during kernal-out user code
    returns with $01 exactly as the user had it (all RAM: the harder
    case for bank_out_stub)."""

    def test_irq_restores_cpu_port(self, session):
        s, e = session, session.e
        port = 0x34
        loop = [0xA9, port, 0x85, 0x01,             # LDA #port; STA $01
                0xEE, 0x00, 0x30,                   # INC $3000
                0x4C, 0x14, 0x30]                   # JMP $3014
        for i, b in enumerate(loop):
            e.memory[0x3010 + i] = b
        e.enable_jiffy_clock()
        s.start("j $3010")
        stub = e.sym("bank_out_stub")
        hits = e.run_steps(60_000, watch=[stub])
        assert hits, "no IRQ went through bank_out_stub"
        assert e.memory.ram[1] == port, f"$01 = ${e.memory.ram[1]:02X}"


# ── The debugger (debugger.md) ───────────────────────────────────

def test_step_landing_on_rts_shows_brk(emu):
    """debugger.md § dbg_reason: a step that lands AT an RTS shows
    "; brk" (trapped, not yet run); "; rts" is DBG_RTS's alone (the
    clean exit through brk_stub)."""
    _minimal_init(emu)
    emu.memory[0x3000] = 0x60                       # RTS
    emu.write_word(emu.sym("brk_pc"), 0x3000)
    emu.write_word(emu.sym("cur_addr"), 0x3000)
    emu.memory[emu.sym("dbg_reason")] = DBG_BRK
    emu.memory[emu.sym("dbg_bp_hit")] = 0xFF
    for i in range(0x0400, 0x0800):
        emu.memory[i] = 0x20
    emu.jsr(emu.sym("show_break_result"))
    screen = bytes(emu.memory[0x0400 + i] for i in range(1000))
    assert bytes([0x3B, 0x20, 0x02, 0x12, 0x0B]) in screen     # "; brk"
    assert bytes([0x3B, 0x20, 0x12, 0x14, 0x13]) not in screen  # "; rts"


def test_trailing_garbage_changes_nothing(session):
    """repl.md: trailing garbage after a command is `;?syntax` and the
    command changes nothing (`+ $10` would move cur_addr)."""
    s = session
    before = s.w("cur_addr")
    s.type("+ $10 xyz")
    assert ";?syntax" in s.screen()
    assert s.w("cur_addr") == before


class TestRecoverKeepsBreakpoints:
    """memory_design.md § Breakpoint invariant: bp_table survives every
    warmstart, cse_recover included, and the $00 bytes patched in at
    the fault are restored."""

    def test_recover_with_patched_breakpoint(self, session):
        s, e = session, session.e
        e.memory[0x3000] = 0xA9
        s.type("b $3000")
        e.jsr(e.sym("patch_all"))          # as while user code runs
        assert e.memory[0x3000] == 0x00
        e.run_until(e.sym("main_loop_top"), start_at=e.sym("cse_recover"),
                    max_cycles=500_000)
        assert e.memory[0x3000] == 0xA9, "patched $00 left in user code"
        assert _bp_count(e) == 1, "breakpoint table wiped by cse_recover"


def test_c_after_cold_preview_is_clean_exit(session):
    """debugger.md § dbg_reason × command matrix: after a cold preview
    the first run into userland is a fresh start (sentinel pushed)."""
    s = session
    s.e.memory[0x3000] = 0xE8          # INX
    s.e.memory[0x3001] = 0x60          # RTS
    s.type("@ $3000")
    s.type("t")                         # cold preview
    assert s.v("dbg_reason") == DBG_BRK
    s.type("c")
    assert s.v("warm_guard") == 0
    assert s.v("dbg_reason") == DBG_RTS, "user RTS must hit brk_stub"
    assert s.v("reg_x") == 1
    assert s.v("cold_preview_done") == 0


def test_refused_step_restores_state(session):
    """debugger.md § Single-step 5: a step refused with `;!range` leaves
    the session as it was (the hit breakpoint enabled again)."""
    s, e = session, session.e
    e.memory[0x3000] = 0xEA                                 # NOP
    for i, b in enumerate((0x4C, 0x00, 0xC0)):             # JMP $C000
        e.memory[0x3001 + i] = b
    s.type("b $3001")
    s.type("j $3000")
    assert s.w("brk_pc") == 0x3001 and s.v("dbg_bp_hit") == 0
    s.type("t")
    assert ";!range" in s.screen()
    assert s.v("step_state") == 0
    assert s.v("rp_dis_bp") == 0xFF
    assert e.memory[e.sym("bp_table") + 3] == 1, "bp left disabled"


def test_chain_stops_before_out_of_range_target(session):
    """debugger.md § `t`: every step of `t N` / `o N` takes the `;!range`
    gate, not only the first: a chained step whose target is outside
    the workspace stops the chain at the instruction that would have
    run, patches nothing there, and keeps the session."""
    s, e = session, session.e
    for i, b in enumerate((0xEA, 0xEA, 0x4C, 0x00, 0xC0)):  # NOP; NOP; JMP $C000
        e.memory[0x3000 + i] = b
    s.type("b $3000")
    s.type("j $3000")
    target = e.memory[0xC000]
    s.type("t 3", max_steps=5_000_000)
    assert ";!range" in s.screen()
    assert (s.w("brk_pc"), s.v("dbg_reason"), s.v("step_state")) == (0x3002, DBG_BRK, 0)
    assert e.memory[0xC000] == target, "step BRK patched outside the workspace"
    s.type("t")
    assert (s.w("brk_pc"), s.v("dbg_reason")) == (0x3002, DBG_BRK)


def test_jmp_zp_vector_from_user_zp(session):
    """debugger.md § Next-PC: JMP ($00xx) reads its vector from the
    user's ZP image, not CSE's live zero page."""
    s, e = session, session.e
    for i, b in enumerate([0xA9, 0x00, 0x85, 0x50,          # LDA #0; STA $50
                           0xA9, 0x30, 0x85, 0x51,          # LDA #$30; STA $51
                           0xEA, 0x6C, 0x50, 0x00]):        # NOP; JMP ($0050)
        e.memory[0x1000 + i] = b
    e.memory[0x3000], e.memory[0x3001] = 0xEA, 0x60
    s.type("b $1009")
    s.type("j $1000")
    s.type("t")
    assert s.v("dbg_reason") == DBG_BRK
    assert s.w("brk_pc") == 0x3000


class TestNmosStep:
    """debugger.md § Next-PC (D-P4b-3): the C64 step is the NMOS one
    whatever asm_cpu holds — here 1, the 65C02 selected.  The opcodes the
    65C02 gives other meanings step by the 6510 view's lengths
    (oplen_tbl): $0F (SLO abs) 3, $80 (SKB #) 2, $7C 1; JMP ($xxFF)
    takes its high byte from $xx00."""

    def _next(self, e, code, cpu=1, state=1, at=0x1000):
        for i, b in enumerate(code):
            e.memory[at + i] = b
        e.memory[e.sym("asm_cpu")] = cpu
        e.memory[e.sym("step_state")] = state
        e.write_word(e.sym("brk_pc"), at)
        e.write_word(e.sym("step_next_hi"), 0)
        e.jsr(e.sym("step_next_pc"))
        return e.read_word(e.sym("step_next_lo")), e.read_word(e.sym("step_next_hi"))

    def test_every_linear_opcode_steps_by_its_6510_length(self, emu_per_cpu):
        """Both builds (the 6502 build from oplen_tbl, the 6510 build from
        the disassembler's 6510 view): every linear opcode by the 6510
        view's length (dev/instruction_set.py; 1 for an opcode no row
        names)."""
        import sys
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "dev"))
        import instruction_set as I
        want = [1] * 256
        for r in I.instructions("6510"):
            want[r.opcode] = 1 + I.MODE_OPERAND_BYTES[r.mode]
        flow = {0x00, 0x20, 0x40, 0x60, 0x4C, 0x6C}
        for op in range(256):
            if op in flow or op & 0x1F == 0x10:
                continue
            got = self._next(emu_per_cpu, [op, 0x34, 0x12])
            assert got == (0x1000 + want[op], 0), f"${op:02X}: {got[0] - 0x1000}"

    def test_jmp_ind_wraps_the_page(self, emu):
        emu.memory[0x20FF] = 0x00
        emu.memory[0x2000] = 0x30                    # NMOS high byte → $3000
        emu.memory[0x2100] = 0x40
        assert self._next(emu, [0x6C, 0xFF, 0x20]) == (0x3000, 0)


def test_t_n_steps_n(session):
    """debugger.md § `t`: N is a 16-bit count (257 breaks both an 8-bit
    N and an 8-bit step_remaining), and the chain runs inside the
    handler: `t N` leaves the user's SP where `t 1` would."""
    s, e = session, session.e
    for i in range(300):
        e.memory[0x3000 + i] = 0xEA         # NOP × 300
    e.memory[0x3000 + 300] = 0x60
    s.type("b $3000")
    s.type("j $3000")
    sp = s.v("reg_sp")
    s.type("t 257", max_steps=30_000_000)
    assert s.w("brk_pc") == 0x3000 + 257
    assert s.v("reg_sp") == sp, "the step chain moved the user's SP"


class TestContinueCommand:
    """debugger.md § `c`: rejected without a resumable session; after a
    breakpoint hit it deletes that breakpoint and resumes; after a user
    BRK it skips the BRK and its signature byte; after an NMI it resumes
    at the interrupted PC."""

    def test_c_without_session(self, session):
        s = session
        s.type("c")
        assert ";?no ctx" in s.screen()
        assert s.v("run_user_pending") == 0

    def test_c_after_clean_exit(self, session):
        """Also the kernel-stack clobber guard: `j` from a fresh session
        (reg_sp = $FF) through main_loop, the chain a helper writing
        `$0100,reg_sp` on the kernel's stack would break into
        cse_recover."""
        s = session
        s.e.memory[0x3000] = 0x60
        s.type("j $3000")
        assert s.v("dbg_reason") == DBG_RTS
        assert s.v("warm_guard") == 0, "j went through cse_recover"
        s.type("c")
        assert ";?no ctx" in s.screen()

    def test_c_after_bp_deletes_it_and_resumes(self, session):
        s, e = session, session.e
        for i, b in enumerate((0xEA, 0xE8, 0x60)):      # NOP; INX; RTS
            e.memory[0x3000 + i] = b
        s.type("b $3001")
        s.type("j $3000")
        assert s.w("brk_pc") == 0x3001
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1
        assert _bp_count(e) == 0, "the hit breakpoint was not deleted"
        assert e.memory[0x3001] == 0xE8

    def test_c_skips_user_brk(self, session):
        s, e = session, session.e
        for i, b in enumerate((0xEA, 0x00, 0x42, 0xE8, 0x60)):  # NOP; BRK $42; INX; RTS
            e.memory[0x3000 + i] = b
        s.type("j $3000")
        assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 1

    def test_c_after_nmi_resumes(self, session):
        s, e = session, session.e
        # $3000: INC $3100; LDA $3100; CMP #$F0; BNE $3000; RTS
        prog = (0xEE, 0x00, 0x31, 0xAD, 0x00, 0x31, 0xC9, 0xF0,
                0xD0, 0xF6, 0x60)
        for i, b in enumerate(prog):
            e.memory[0x3000 + i] = b
        e.memory[0x3100] = 0
        s.start("j $3000")
        while e.memory[0x3100] < 0x10:
            e.run_steps(200)
        e.press_stop()                      # RUN/STOP+RESTORE
        e.press_restore()
        e.run_steps(200)
        e.release_stop()
        s.idle()
        assert s.v("dbg_reason") == DBG_NMI
        count = e.memory[0x3100]
        assert count < 0xF0
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS
        assert e.memory[0x3100] == 0xF0


def lowest_sp(cpu, fn):
    """Run `fn` with every step of `cpu` watched; return the lowest SP
    (its low byte) seen after a step."""
    low = [cpu.sp & 0xFF]
    step = cpu.step

    def watched():
        step()
        low[0] = min(low[0], cpu.sp & 0xFF)
    cpu.step = watched
    try:
        fn()
    finally:
        del cpu.step
    return low[0]


# REPL commands typed at a break (userland_contract.md § Kernel stack budget)
AT_A_BREAK = ["r", "@ $3100", "m a9 01 ea", "m", "d", ". lda ($fb),y",
              ". sta $1234,x", "? ($1234+5)*3", "t", "t", "b", "b -1"]
LOW_SP = 0xA0


class TestKernelStackBudget:
    """userland_contract.md § Kernel stack budget: the break and the
    REPL commands typed at it (`.`, `m`, `d`, `r`, `t`, `b`, `?`) stay
    within the 64 bytes below the user's SP — measured, from `reg_sp`,
    the BRK frame included."""

    def test_break_path_stays_within_64_bytes(self, session):
        s = session
        prog = [0xA2, LOW_SP, 0x9A] + [0xEA] * 8     # LDX #$A0 · TXS · NOPs
        for i, b in enumerate(prog):
            s.e.memory[0x3000 + i] = b
        s.type("b $3003")

        def at_a_break():
            s.type("j $3000")
            assert s.v("reg_sp") == LOW_SP
            for cmd in AT_A_BREAK:
                s.type(cmd)
        depth = LOW_SP - lowest_sp(s.e._cpu, at_a_break)
        print(f"c64 break-path depth: {depth} B")
        assert s.v("reg_sp") == LOW_SP
        assert ";?" not in s.screen()
        assert depth <= 64


# ── The warm starts (main.md § Layer 3, § Warm-start reset table) ─

class TestWarmStartResetTable:
    """main.md § Warm-start reset table: each warm start entered with
    every cell of its column dirty — the reset ones back to their reset
    values, the kept ones as they were — and with SP low (each entry
    point resets SP itself).  (The channels' row is
    TestRestoreDuringDiskIO's; Q's column TestExitToBasic's.)"""

    # reset by refresh_body (cse_recover, cse_refresh, R)
    REFRESH = {"kernal_out": (1, 0), "ed_prompt": (1, 0), "fk_chain": (1, 0),
               "run_user_pending": (1, 0),     # a pre-empted dispatch dropped
               "asm_cpu": (1, 0)}       # the REPL's CPU: the 6510 build's 0
    # reset by end_debug_body (cse_recover, cse_end_debug, R)
    SESSION = {"dbg_reason": (2, 0), "in_userland": (1, 0), "stop_cooldown": (1, 0),
               "last_cmd": (3, 0), "cold_preview_done": (1, 0), "reg_sp": (0x80, 0xFF),
               "dbg_bp_hit": (3, 0xFF)}
    # reset by hw_reinit_body (cse_recover only); words
    GLOBALS = {"cur_addr": (0x1234, 0x0800), "block_size": (0x0020, 0x0010)}
    # R is typed on the prompt row, whose `AAAA:` prefix sets cur_addr by
    # design (repl.md): its kept globals are block_size alone.
    R_GLOBALS = {"block_size": (0x0020, 0x0010)}

    COLUMNS = {                         # entry → (reset groups, kept groups)
        "cse_recover":   (("REFRESH", "SESSION", "GLOBALS"), ()),
        "cse_refresh":   (("REFRESH",), ("GLOBALS",)),
        "cse_end_debug": (("SESSION",), ("GLOBALS",)),
        # R is typed at the prompt, where the REFRESH cells are clean and
        # the session is a real break's (_brk_session): those are dirty,
        # and every row it resets is checked.
        "R":             (("REFRESH", "SESSION"), ("R_GLOBALS",)),
    }

    def _dirty(self, s, groups):
        e = s.e
        for g in groups:
            for name, (dirty, _) in getattr(self, g).items():
                if g.endswith("GLOBALS"):
                    e.write_word(e.sym(name), dirty)
                else:
                    e.memory[e.sym(name)] = dirty

    def _check(self, s, groups, reset):
        for g in groups:
            for name, (dirty, clean) in getattr(self, g).items():
                got = s.w(name) if g.endswith("GLOBALS") else s.v(name)
                want = clean if reset else dirty
                assert got == want, f"{g} {name}: {got:#x}, want {want:#x}"

    @pytest.mark.parametrize("entry", list(COLUMNS))
    def test_column(self, session, entry):
        s, e = session, session.e
        idle_sp = e._cpu.sp
        if entry == "R":
            _brk_session(s)                             # breakpoint at $3001: kept
        else:
            s.type("b 3000")                            # a breakpoint: kept
        _insert_source(s, b"\xa0NOP\r")                 # the source: kept
        kept_bytes = (bytes(e.memory[e.sym("bp_table") + k] for k in range(8)),
                      s.w("gap_lo"), s.w("gap_hi"))
        resets, keeps = self.COLUMNS[entry]
        if entry == "R":
            assert s.v("dbg_reason") != 0 and s.v("reg_sp") != 0xFF
            self._dirty(s, keeps)
            s.start("R")
            s.keys(b"Y")
        else:
            self._dirty(s, resets + keeps)
            e._cpu.pc, e._cpu.sp = e.sym(entry), 0x20   # a deep kernel chain
            s.idle()
            assert e._cpu.sp == idle_sp, f"{entry} kept SP ${e._cpu.sp:02X}"
        self._check(s, resets, reset=True)
        self._check(s, keeps, reset=False)
        assert s.v("state") == 1                        # ST_REPL
        assert (bytes(e.memory[e.sym("bp_table") + k] for k in range(8)),
                s.w("gap_lo"), s.w("gap_hi")) == kept_bytes


def test_the_redraw_keeps_the_session(session):
    """main.md § Layer 3: cse_refresh keeps the debug session — SP goes
    to reg_sp, so the user's stack (the brk_stub sentinel) survives
    RUN/STOP+RESTORE at the prompt and `c` finishes the program."""
    s, e = session, session.e
    for i, b in enumerate((0xA9, 0x05, 0xA2, 0x07, 0xE8, 0x60)):
        e.memory[0x1000 + i] = b        # LDA #5; LDX #7; INX; RTS
    s.type("b $1004")
    s.type("j $1000")
    assert s.v("dbg_reason") == DBG_BRK
    e.press_stop()
    e.press_restore()
    e.run_steps(200)
    e.release_stop()
    s.idle()
    assert not re.search(r"^; brk", s.screen(), re.M), \
        "the redraw printed the break panel again (main.md § main_loop_top)"
    s.type("c")
    assert s.v("warm_guard") == 0
    assert s.v("dbg_reason") == DBG_RTS
    assert s.v("reg_x") == 8


def test_a_refresh_drops_a_pre_empted_dispatch(session):
    """main.md § refresh_body: a kernel-mode NMI in the cycles between a
    command setting run_user_pending and run_line's dispatch reaches
    cse_refresh with the flag set — the redraw drops it, so the next
    main_loop_top pass shows the prompt alone, not a phantom break panel
    (the flag's micro-race, closed 2026-11-29)."""
    s, e = session, session.e
    e.memory[e.sym("run_user_pending")] = 1                  # MODE_JUMP, undispatched
    e.press_stop()                                           # RUN/STOP+RESTORE at the prompt
    e.press_restore()
    e.run_steps(200)
    e.release_stop()
    s.idle()
    assert s.v("run_user_pending") == 0
    assert not re.search(r"^(r pc:|; (brk|nmi|rts))", s.screen(), re.M), \
        "the redraw printed a phantom break panel:\n" + s.screen()
    assert s.v("dbg_reason") == 0 and s.v("state") == 1


class TestRefreshInEditor:
    """main.md § Global keys: RUN/STOP+RESTORE in the editor lands in
    the REPL (state = ST_REPL); the next key is a REPL key, the source
    is kept.  RESTORE alone does nothing (§ NMI dispatch)."""

    def _stop(self, e, held):
        (e.press_stop if held else e.release_stop)()
        e.memory[0x91] = 0x7F if held else 0xFF

    def test_stop_restore_in_editor_returns_to_repl(self, session):
        s, e = session, session.e
        s.keys(b"\x03")                     # RUN/STOP → editor
        assert s.v("state") == 2
        self._stop(e, True)
        dirty = s.v("ed_dirty")
        e.press_restore()
        e.run_steps(200)
        self._stop(e, False)
        s.idle()
        assert s.v("state") == 1
        s.keys(b"X")
        assert s.v("ed_dirty") == dirty, "key went into the source"

    def test_restore_alone_in_editor_does_nothing(self, session):
        s, e = session, session.e
        s.keys(b"\x03")
        assert s.v("state") == 2
        self._stop(e, False)
        e.press_restore()
        e.run_steps(10)
        s.idle()
        assert s.v("state") == 2, "RESTORE alone left the editor"
        s.keys(b"X")
        assert s.v("ed_dirty") == 1, "the editor no longer takes keys"


class TestRestoreInUserlandIrqOff:
    """main.md § NMI dispatch: RESTORE alone does nothing while a program
    runs, RUN/STOP+RESTORE breaks in — also with interrupts off, where
    the STOP key is read from the keyboard at the NMI (not from $91)."""

    def _loop(self, s):
        s.e.memory[0x3100] = 0
        for i, b in enumerate((0x78, 0xEE, 0x00, 0x31, 0x4C, 0x01, 0x30)):
            s.e.memory[0x3000 + i] = b          # SEI; INC $3100; JMP $3001
        s.start("j $3000")
        s.e.run_steps(20_000)

    def test_restore_alone_keeps_the_program_running(self, session):
        s, e = session, session.e
        self._loop(s)
        e.release_stop()
        e.press_restore()
        e.run_steps(20_000)
        assert s.v("in_userland") & 0x80, "RESTORE alone broke into the program"
        count = e.memory[0x3100]
        e.run_steps(20_000)
        assert e.memory[0x3100] != count, "the program stopped running"

    def test_stop_restore_breaks_in(self, session):
        s, e = session, session.e
        self._loop(s)
        e.press_stop()
        e.press_restore()
        e.run_steps(200)
        e.release_stop()
        s.idle()
        assert s.v("dbg_reason") == DBG_NMI


def test_restore_mid_assembly(session):
    """main.md § Layer 3 refresh_body: RUN/STOP+RESTORE inside a bank-out
    window (here `a`, past a `.cpu` line) banks the KERNAL in, puts the
    REPL's CPU back (asm_src.md § asm_abort: `u`'s choice, not the
    source's) and lands at a working prompt — no fault recovery."""
    s, e = session, session.e
    s.type("u 6510")
    assert s.v("asm_cpu") == 1
    _insert_source(s, b"\xa0.CPU 6502\r" + b"\xa0NOP\r" * 100)
    s.start("a")
    for _ in range(20_000):
        e.run_steps(20)
        if s.v("asm_cpu") == 0 and s.v("kernal_out"):
            break
    assert (s.v("asm_cpu"), s.v("kernal_out")) == (0, 1), \
        "the .cpu line should have run, the KERNAL banked out"
    e.press_stop()                          # RUN/STOP+RESTORE
    e.press_restore()
    hits = e.run_until_with_watch(s.WAIT, [e.sym("cse_recover")], max_cycles=3_000_000)
    assert hits == [], "RESTORE during `a` went through cse_recover"
    e.release_stop()
    s.idle()
    assert s.v("kernal_out") == 0 and e.memory.ram[1] & 0x02
    assert s.v("asm_cpu") == 1
    s.type("? $10")
    assert "$10" in s.screen()


class TestRestoreDuringDiskIO:
    """RUN/STOP+RESTORE during a SEQ `l` or `s` reaches cse_refresh, whose
    refresh_body runs disk_abort (disk.md § disk_abort, main.md §
    refresh_body): the KERNAL's default channels back, no file open —
    no rest of the file typed into the REPL, the next `s` works."""

    BODY = b"".join(b"\xa0LDA #$%02X\r" % i for i in range(150))
    DFLTN, DFLTO, LDTND = 0x99, 0x9A, 0x98

    def _restore_mid_transfer(self, s, cmd):
        e = s.e
        s.start(cmd)
        cnt = e.sym("disk_seq_bytes")
        for _ in range(10_000):
            e.run_steps(500)
            if e.read_word(cnt) > 300:
                break
        assert e.memory[self.LDTND] == 1, "the transfer should be under way"
        e.press_stop(); e.press_restore(); e.run_steps(400); e.release_stop()
        s.idle()

    def test_restore_during_load_closes_the_file(self, session):
        s, e = session, session.e
        e.attach_drive(8).put("BIG", self.BODY, type="SEQ")
        self._restore_mid_transfer(s, 'l "big"')
        assert (e.memory[self.DFLTN], e.memory[self.LDTND]) == (0, 0)
        s.type("? 1+1")
        assert "+2" in s.screen()

    def test_restore_during_save_closes_the_file(self, session):
        s, e = session, session.e
        d = e.attach_drive(8)
        _insert_source(s, self.BODY)
        self._restore_mid_transfer(s, 's "big"')
        assert (e.memory[self.DFLTO], e.memory[self.LDTND]) == (3, 0)
        s.type('s "big2"', max_steps=30_000_000)
        assert d.get("BIG2") == self.BODY
        assert ";?fail" not in s.screen()


# ── The REPL's keys and y/n gates (main.md § REPL mode keys; repl.md) ─

class TestReplInsKey:
    """main.md § REPL mode keys: INS right-shifts the row from the
    cursor, at any column, keeps column 39 blank, and touches nothing
    but that row."""

    @pytest.mark.parametrize("col", [0, 39])
    def test_ins_shifts_row(self, session, col):
        s, e = session, session.e
        row = e.memory[0xD6]
        base = 0x0400 + row * 40
        text = [0x01 + (i % 26) for i in range(40)]
        for i, c in enumerate(text):
            e.memory[base + i] = c
        work = [e.memory[0x0800 + i] for i in range(256)]
        e.memory[0xD3] = col
        s.keys(b"\x94", max_steps=200_000)             # INS
        got = [e.memory[base + i] & 0x7F for i in range(40)]
        want = (text[:col] + [0x20] + text[col:])[:39] + [0x20]  # col 39 blank
        assert got == want
        assert [e.memory[0x0800 + i] for i in range(256)] == work


class TestReplDelKey:
    """main.md § REPL mode keys: DEL deletes left of the cursor, shifting
    the rest of the row left and blanking column 39; refused (the row
    unchanged) at column 0, and below column 6 on an `AAAA:cmd` row."""

    def _row(self, s, col, colon):
        e = s.e
        row = e.memory[0xD6]
        base = 0x0400 + row * 40
        text = [0x01 + (i % 26) for i in range(40)]
        if colon:
            text[4] = 0x3A
        for i, c in enumerate(text):
            e.memory[base + i] = c
        e.memory[0xD3] = col
        s.keys(b"\x14", max_steps=200_000)             # DEL
        return text, [e.memory[base + i] & 0x7F for i in range(40)], e.memory[0xD3]

    @pytest.mark.parametrize("col,colon", [(1, False), (39, False), (6, True)])
    def test_del_shifts_row(self, session, col, colon):
        text, got, cx = self._row(session, col, colon)
        assert got == text[:col - 1] + text[col:] + [0x20]
        assert cx == col - 1

    @pytest.mark.parametrize("col,colon", [(0, False), (5, True)])
    def test_del_refused(self, session, col, colon):
        text, got, cx = self._row(session, col, colon)
        assert got == text and cx == col


class TestReplHomeClrKeys:
    """main.md § REPL mode keys: HOME goes after an `AAAA:` prompt's
    colon (col 5), to col 0 on a row without one; CLR makes the cursor's
    row an empty prompt of the current address, the rest blank, the
    cursor after the colon — that row alone, no redraw."""

    def _row(self, s, colon):
        e = s.e
        row = e.memory[0xD6]
        base = 0x0400 + row * 40
        text = [0x01 + (i % 26) for i in range(40)]
        if colon:
            text[4] = 0x3A
        for i, c in enumerate(text):
            e.memory[base + i] = c
        e.memory[0xD3] = 20
        return row, text

    @pytest.mark.parametrize("colon,want", [(True, 5), (False, 0)])
    def test_home_goes_after_the_prompt(self, session, colon, want):
        s, e = session, session.e
        row, text = self._row(s, colon)
        s.keys(b"\x13", max_steps=200_000)             # HOME
        assert e.memory[0xD3] == want
        assert [e.memory[0x0400 + row * 40 + i] & 0x7F for i in range(40)] == text

    def test_clr_makes_the_row_an_empty_prompt(self, session):
        s, e = session, session.e
        row, _ = self._row(s, True)
        above = 0x0400 + (row - 1) * 40
        for i in range(40):
            e.memory[above + i] = 0x01 + (i % 26)
        before = [e.screen_text(r) for r in range(25)]
        s.keys(b"\x93", max_steps=200_000)             # CLR
        after = [e.screen_text(r) for r in range(25)]
        assert after[row].rstrip() == f"{s.w('cur_addr'):04x}:"
        assert e.memory[0xD3] == 5
        assert after[:row] == before[:row] and after[row + 1:] == before[row + 1:]

    def test_clr_keeps_the_session(self, session):
        s, e = session, session.e
        for i, b in enumerate((0xA9, 0x05, 0xA2, 0x07, 0xE8, 0x60)):
            e.memory[0x1000 + i] = b    # LDA #5; LDX #7; INX; RTS
        s.type("b $1004")
        s.type("j $1000")
        panel = s.screen()
        s.keys(b"\x93", max_steps=200_000)             # CLR
        assert s.v("dbg_reason") == DBG_BRK
        assert s.screen().count("; brk") == panel.count("; brk") == 1
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 8


class TestQueryUserOutcomes:
    """repl.md § Gating pattern: a warning (`;!debug`, `;!unsaved`) when
    it applies, then `;!<stem>? y/n` on a row of its own (older text
    after it cleared); only `y` confirms, any other key cancels and
    changes nothing."""

    @pytest.mark.parametrize("key,yes", [(b"Y", True), (b"X", False)])
    def test_k_delete_source(self, session, key, yes):
        s = session
        _insert_source(s, "MAIN RTS\r")
        before = s.v("ed_dirty"), s.e.read_word(s.e.sym("ed_total_lines"))
        s.e.memory[0xD6] = 10                       # a row recalled mid-screen,
        for a in range(0x0400 + 11 * 40, 0x07E8):   #   older text below it: 'z'
            s.e.memory[a] = 0x1A
        s.start("k")
        s.keys(key)
        assert ";!unsaved" in s.screen()
        q = next(r for r in s.screen().split("\n") if "del src? y/n" in r)
        assert q.rstrip().endswith("y/n"), "the question clears its row"
        lines = s.e.read_word(s.e.sym("ed_total_lines"))
        if yes:
            assert lines == 1 and s.v("ed_dirty") == 0
        else:
            assert (s.v("ed_dirty"), lines) == before

    def test_Q_cancel_stays(self, session):
        s = session
        s.start("Q")
        s.keys(b"N")
        assert "quit? y/n" in s.screen()
        assert ";!debug" not in s.screen(), "a warning without a session"
        assert s.v("state") == 1

    def test_R_cancel_keeps_the_session(self, session):
        s = session
        _brk_session(s)
        s.start("R")
        s.keys(b"N")
        assert "init? y/n" in s.screen()
        assert s.v("dbg_reason") == DBG_BRK

    @pytest.mark.parametrize("key,yes", [(b"Y", True), (b"N", False)])
    def test_j_gate(self, session, key, yes):
        s = session
        _brk_session(s)
        s.start("j $3000")
        s.keys(key)
        if yes:     # session ended, j replayed (warm_cont): stops at the bp again
            assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
            assert s.v("warm_cont") == 0
        else:
            assert ";!debug" in s.screen() and "go? y/n" in s.screen()
            assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
            assert s.v("run_user_pending") == 0

    def test_a_gate_yes_ends_the_session(self, session):
        s = session
        _insert_source(s, "MAIN RTS\r")
        _brk_session(s)
        s.start("a")
        s.keys(b"Y")
        assert s.v("dbg_reason") == DBG_NONE and "; asm..." in s.screen()

    def test_l_gate_cancel_keeps_source(self, session):
        s = session
        _insert_source(s, "MAIN RTS\r")
        lines = s.e.read_word(s.e.sym("ed_total_lines"))
        s.start('l "other"')
        s.keys(b"N")
        assert "load? y/n" in s.screen()
        assert s.e.read_word(s.e.sym("ed_total_lines")) == lines
        assert s.v("ed_dirty") == 1


class TestExitToBasic:
    """main.md § Exit path: `Q`/y leaves through cse_exit_to_basic —
    KERNAL vectors restored, $01-$7F back from the cold-init snapshot,
    the keyboard bytes $028A/$0291 the KERNAL's 0 again (CSE's $028A =
    $80 repeats every key), the byte before TXTTAB zeroed, BASIC warm
    start entered."""

    def test_q_yes_restores_and_enters_basic(self, session):
        s, e = session, session.e
        # A real SYS from BASIC snapshots $01 = $37 (BASIC in); C64Emu
        # starts _main at $36, which would send `jmp ($A002)` into the
        # RAM under BASIC (CSE's own CODE: layout-dependent garbage).
        e.memory.ram[COLD_ZP] = 0x37
        cold = [e.memory.ram[COLD_ZP + i] for i in range(0x7F)]
        warm = e.memory.rom_basic[2] | (e.memory.rom_basic[3] << 8)
        e.memory[0x0800] = 0x55
        assert e.memory[0x028A] == 0x80
        s.start("Q")
        e.inject_keys(b"Y")
        cpu = e._cpu
        for _ in range(3_000_000):
            if cpu.pc == warm:
                break
            if cpu.pc == 0xFF5E:            # CINT waits for raster line 0;
                e.memory[0xD012] = 0        # C64Emu's VIC is flat RAM
            cpu.step()
            e._steps += 1
            if e._pending:
                e._dispatch_pending()
        assert cpu.pc == warm, f"BASIC warm start not reached (${cpu.pc:04X})"
        # $02-$7F come back from the snapshot ($01 too, but the KERNAL
        # init that follows sets its own default $01 afterwards).
        assert [e.memory.ram[0x01 + i] for i in range(1, 0x7F)] == cold[1:]
        assert (e.memory[0x028A], e.memory[0x0291]) == (0, 0)
        assert e.read_word(0x0316) == 0xFE66            # KERNAL BRK
        assert e.read_word(0x0318) == 0xFE47            # KERNAL NMI
        assert e.memory[0x0800] == 0


# ── the function keys (main.md § Keyboard, § Layer 4: the key chain) ──

F1, F2, F3 = b"\x85", b"\x89", b"\x86"
PROG = b"\xa0.ORG $3000\rMAIN:\xa0LDX #$42\r\xa0RTS\r"    # main: x = $42


def put_source(s, text):
    """Lines into the editor's buffer as a load inserts them."""
    s.call("ed_ensure_init")
    for ch in text:
        s.call("gb_insert", a=ch)


class TestFunctionKeys:
    """main.md § Global keys F1–F3 and § Layer 4 (the key chain: an
    error row ends it, a warning does not); editor.md § Keystroke
    dispatch (the key combinations off)."""

    def ran(self, s):
        return s.v("dbg_reason") == DBG_RTS and s.v("reg_x") == 0x42

    def typed(self, s, cmd):
        return re.search(r"^[0-9a-f]{4}:" + re.escape(cmd) + r"\s*$",
                         s.screen(), re.M) is not None

    def test_f1_assembles_and_runs_main(self, session):
        s = session
        put_source(s, PROG)
        s.keys(F1, max_steps=8_000_000)
        assert s.w("asm_errors") == 0 and self.ran(s)
        assert self.typed(s, "a") and self.typed(s, "g"), s.screen()
        assert s.v("fk_chain") == 0

    def test_f1_stops_at_an_assembly_error(self, session):
        s = session
        put_source(s, PROG + b"\xa0LDX #\r")
        s.keys(F1, max_steps=8_000_000)
        assert s.w("asm_errors") == 1
        assert s.v("dbg_reason") == DBG_NONE and not self.typed(s, "g")
        assert s.v("fk_chain") == 0

    def test_f1_from_the_editor_leaves_it(self, session):
        s = session
        put_source(s, PROG)
        s.keys(b"\x03")
        assert s.v("state") == 2
        s.keys(F1, max_steps=8_000_000)
        assert s.v("state") == 1 and self.ran(s)

    def test_f2_saves_the_binary_and_the_source_then_runs(self, session):
        s = session
        d = s.e.attach_drive(8)
        put_source(s, PROG)
        s.keys(F2, max_steps=40_000_000)
        assert d.get("OUT.") == bytes((0x00, 0x30, 0xA2, 0x42, 0x60))
        assert d.get("OUT") == PROG
        assert self.ran(s)
        assert self.typed(s, "s") and self.typed(s, "g"), s.screen()

    def test_f2_stops_when_the_save_fails(self, session):
        s = session                         # no drive: ;?fail
        put_source(s, PROG)
        s.keys(F2, max_steps=40_000_000)
        assert "?fail" in s.screen()
        assert not self.typed(s, "s") and not self.typed(s, "g")
        assert s.v("dbg_reason") == DBG_NONE and s.v("fk_chain") == 0

    def _session(self, s):
        s.e.memory[0x4000] = 0x00           # BRK: a resumable session
        s.type("j $4000")
        assert s.v("dbg_reason") == DBG_BRK

    def test_no_to_the_debug_question_ends_the_chain(self, session):
        s = session
        put_source(s, PROG)
        self._session(s)
        s.keys(F1 + b"N", max_steps=8_000_000)
        assert s.v("dbg_reason") == DBG_BRK, "g ran after the no"
        assert s.v("fk_chain") == 0 and not self.typed(s, "g")

    def test_yes_to_the_debug_question_goes_on(self, session):
        s = session
        put_source(s, PROG)
        self._session(s)
        s.keys(F1 + b"Y", max_steps=8_000_000)
        assert s.w("asm_errors") == 0 and self.ran(s)

    def test_the_f_keys_are_a_prompts_keys(self, session):
        s = session
        put_source(s, PROG)
        s.keys(b"\x03\xbb")                 # the editor, C=+F
        s.keys(F1 + F3)
        assert (s.v("state"), s.v("ed_prompt")) == (2, 1)
        assert s.v("fk_chain") == 0 and s.v("ed_quote") == 0

    def test_f3_turns_quote_mode_on_and_off(self, session):
        s, e = session, session.e
        status = 0x0400 + 40 * 22
        s.keys(b"\x03")
        assert e.memory[status + 18] == 0xA0
        s.keys(F3)
        assert s.v("ed_quote") != 0
        assert e.memory[status + 18] == 0x91, "no inverted q marker"
        s.keys(b"\xa1\xb0")                 # C=+K (a command), C=+A
        row = 0x0400 + 40 * e.memory[0xD6]
        col = e.memory[0xD3]
        assert list(e.memory[row + col - 2:row + col]) == [0x61, 0x70]
        s.keys(F3)
        assert s.v("ed_quote") == 0 and e.memory[status + 18] == 0xA0
        before = bytes(e.memory[row:row + 40])
        s.keys(b"\xb0")                     # C=+A: ignored again
        assert bytes(e.memory[row:row + 40]) == before

    def test_f3_in_the_repl_is_silent(self, session):
        s = session
        before = s.screen()
        s.keys(F3)
        assert s.v("ed_quote") != 0 and s.screen() == before
        s.keys(F3)
        assert s.v("ed_quote") == 0


class TestMemoryCommandsTyped:
    """repl.md § Commands — Memory: h / f / T typed, through main_loop and
    the cold-code entry with the IRQs running (the KCODE guard watching)."""

    def test_f_t_h_typed(self, session):
        s, e = session, session.e
        e.enable_jiffy_clock()
        s.type("f $3000 $30ff 00")
        s.type('f $3010 $3013 a9 "x"')
        assert [e.memory[0x3010 + k] for k in range(5)] == [0xA9, 0x58, 0xA9, 0x58, 0]
        s.type("T $3010 $3013 $3080")
        assert [e.memory[0x3080 + k] for k in range(4)] == [0xA9, 0x58, 0xA9, 0x58]
        s.type("h $3000 $30ff a9 58")
        hits = re.findall(r"^(30[0-9a-f]{2}):m ", s.screen(), re.M)
        assert hits == ["3010", "3012", "3080", "3082"], s.screen()
        assert e.memory[0x01] == 0x36 and s.v("kernal_out") == 0
        assert re.search(r"^[0-9a-f]{4}:T \$3010", s.screen(), re.M), "the command row stays"


# ── No self-modifying code (main.md § K5/K1 guard) ───────────────

def test_no_self_modifying_code(session, cse_prg):
    """memory_design.md § Design Principles: no self-modifying code.  A
    session that types REPL commands, assembles, edits the source in the
    editor and saves a PRG to a drive writes no byte of BORDER, CODE,
    RODATA or KCODE (the segments' run ranges from the map)."""
    s, e = session, session.e
    segs = re.findall(r"^(BORDER|CODE|RODATA|KCODE)\s+([0-9A-F]{6})\s+([0-9A-F]{6})",
                      pathlib.Path(cse_prg[1]).read_text(), re.M)
    assert {n for n, _, _ in segs} == {"BORDER", "CODE", "RODATA", "KCODE"}
    spans = [(n, int(a, 16), int(b, 16) + 1) for n, a, b in segs]

    def image():
        return [bytes(e.memory.ram[a:b]) for _, a, b in spans]

    before = image()
    d = e.attach_drive(8)
    s.type("? ($1234+5)*3")
    s.type("m $3000")
    s.type(". lda #$01")
    put_source(s, PROG)
    s.type("a", max_steps=8_000_000)
    assert s.w("asm_errors") == 0
    s.keys(b"\x03")                         # the editor
    s.keys(b"\x11\x11X\x14\xa0NOP\r", max_steps=500_000)
    s.keys(b"\x91\x1d")
    s.keys(b"\x03")                         # back to the REPL
    assert s.v("state") == 1
    s.type('s "demo" $3000 $3004', max_steps=30_000_000)
    assert d.get("DEMO.") is not None, s.screen()
    for (name, a, b), old, new in zip(spans, before, image()):
        diff = [f"${a + i:04X}" for i in range(b - a) if old[i] != new[i]]
        assert diff == [], f"{name} written at {diff[:8]}"
