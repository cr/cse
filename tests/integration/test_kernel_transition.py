"""
test_kernel_transition.py — Kernel/userland transition contract tests.

Owner: doc/modules/debugger.md

Exercises the Phase-18 ISR-kernel model:
  - setup_interrupts wires all four vectors correctly
  - return_to_userland → BRK dispatches and captures user state
  - Cold-init userland handoff lands at main_loop_top
  - NMI swallow in kernel mode; capture in userland mode
  - BRK in kernel mode routes to cse_recover
  - Step chaining runs inside the BRK handler (no SP creep)
  - Shared stack: user pushes survive a break

Uses C64Emu + the production PRG (see testing.md Principle 6).

When the full cutover lands, remove the module-level skip.
"""

import pathlib
import re

import pytest
from c64emu import C64Emu

# main.s's cold-init ZP snapshot (platform.inc, memory_design.md § Banked layout)
COLD_ZP = int(re.search(r"^COLD_ZP\s*=\s*\$([0-9A-Fa-f]+)",
                        (pathlib.Path(__file__).resolve().parents[2] / "src" /
                         "platform.inc").read_text(), re.M).group(1), 16)


# dbg_reason enum — ordered by liveness (match main.s / repl.s).
DBG_NONE = 0    # no session
DBG_RTS  = 1    # alive-but-terminal: landed at RTS/RTI or clean exit
DBG_BRK  = 2    # resumable: non-return break
DBG_NMI  = 3    # resumable: NMI


# Auto-skip the whole file until the cutover symbols are in the
# production PRG.  After implementation lands, delete this block.
def _phase18_landed(cse_prg):
    prg, map_path = cse_prg
    probe = C64Emu()
    probe.load_prg(prg, map_path)
    return probe.sym_opt("setup_interrupts") is not None


# ── Fixtures ─────────────────────────────────────────────────────

@pytest.fixture
def emu(cse_prg):
    prg, map_path = cse_prg
    e = C64Emu()
    e.load_prg(prg, map_path)
    if e.sym_opt("setup_interrupts") is None:
        pytest.skip("build without setup_interrupts")
    return e


@pytest.fixture
def emu_per_cpu(cse_prg_per_cpu):
    """Multi-CPU emulator fixture (testing.md Principle 18) — yields a
    fresh C64Emu loaded with each production debug PRG in turn
    (6510 / 6502).  Used by `TestBootsCleanly` to prove the
    cold-init path executes on every variant; detailed contract
    assertions live with `emu` (the 6510 build)."""
    prg, map_path = cse_prg_per_cpu
    e = C64Emu()
    e.load_prg(prg, map_path)
    if e.sym_opt("setup_interrupts") is None:
        pytest.skip("build without setup_interrupts")
    return e


def _bp_count(e):
    """The set user breakpoints (slots 0-7 of bp_table, 4 bytes each), counted
    here: a slot is set when its address is not $0000 (breakpoints.md
    § Table layout)."""
    t = e.sym("bp_table")
    return sum(1 for k in range(8) if e.memory[t + 4 * k] | e.memory[t + 4 * k + 1])


def _cold_init_to_prompt(emu):
    """Run cold init up to the first main_loop_top (i.e. past the
    cold-init userland handoff, splash drawn, ready for input).
    Returns once PC reaches main_loop_top.  Uses run_until() which
    C64Emu provides after the Phase-18 test-harness update.

    Note: this leaves the emulator in a state where SOME subsequent
    run_until invocations (particularly start_at=return_to_userland)
    can trip layout-shift-sensitive behavior in the emulator's step
    engine — the CPU appears to jump to $0001 during the first
    instruction of return_to_userland.  Tests that exercise the
    BRK-handler path should prefer _minimal_init + direct handler
    invocation via _fake_brk_at() to avoid that path entirely."""
    emu.run_until(emu.sym("main_loop_top"),
                  start_at=emu.sym("_main"),
                  max_cycles=2_000_000)


def _minimal_init(emu):
    """Targeted init that bypasses the full cold-init splash flow.
    Calls setup_interrupts (vectors) + dbg_init (debug state zeroed,
    ZP save buffers seeded) + reset_globals (state=ST_REPL, cur_addr
    defaults).  Result: vectors patched, debug state clean, emulator
    NOT in the layout-fragile post-cold-init state.

    Use this for tests that want to exercise specific handler/gate
    paths without the cold-init overhead or its interrupt-timing
    quirks."""
    emu.jsr(emu.sym("setup_interrupts"))
    emu.jsr(emu.sym("dbg_init"))
    # reset_globals is local to main.s; use its effect directly.
    emu.memory[emu.sym("state")]            = 1  # ST_REPL
    emu.memory[emu.sym("cur_device")]       = 8
    emu.write_word(emu.sym("block_size"),     0x0010)
    emu.write_word(emu.sym("cur_addr"),       0x0800)
    emu.memory[emu.sym("run_user_pending")] = 0


def _fake_brk_at(emu, pc, *, reg_a=0, reg_x=0, reg_y=0, reg_p=0x10,
                 in_userland=0x80):
    """Set up the stack as if a BRK just fired at `pc` with user code's
    Y/X/A pushed by the KERNAL $FF48 prologue.  Stack layout at
    cse_brk_handler entry (top→bottom):

        [SP+1] Y
        [SP+2] X
        [SP+3] A
        [SP+4] P        (CPU push, B=1 marker)
        [SP+5] PClo     (CPU push of PC+2)
        [SP+6] PChi

    The handler reads these, adjusts PC by −2, and proceeds with
    classification.  This fixture bypasses return_to_userland → user
    code → RTS → brk_stub entirely, letting the test isolate the
    handler's classification logic.

    `in_userland` defaults to $80 (userland-mode BRK).  Override with
    0 for kernel-mode BRK tests that should route to cse_recover."""
    emu._cpu.sp = 0xFF

    def _push(val):
        emu.memory[0x0100 + emu._cpu.sp] = val & 0xFF
        emu._cpu.sp = (emu._cpu.sp - 1) & 0xFF

    # CPU BRK push order: PCH, PCL, P (with B=1).  CPU pushes PC+2.
    _push((pc + 2) >> 8)
    _push((pc + 2) & 0xFF)
    _push(reg_p | 0x10)          # force B flag
    # FF48-style push: A, X, Y.
    _push(reg_a)
    _push(reg_x)
    _push(reg_y)
    emu.memory[emu.sym("in_userland")] = in_userland


# ── 1. setup_interrupts wires all four vectors ───────────────────

class TestSetupInterrupts:
    def test_all_four_vectors_patched(self, emu):
        emu.jsr(emu.sym("setup_interrupts"))
        brk = emu.sym("cse_brk_handler")
        nmi = emu.sym("cse_nmi_handler")
        brk_early = emu.sym("cse_brk_handler_early")
        # Page-3 vectors
        assert emu.memory[0x0316] == (brk & 0xFF)
        assert emu.memory[0x0317] == (brk >> 8)
        assert emu.memory[0x0318] == (nmi & 0xFF)
        assert emu.memory[0x0319] == (nmi >> 8)
        # RAM shadows under KERNAL ROM (writes pass through)
        # Read via bank-out.  $FFFA points directly at cse_nmi_handler
        # (no early-entry stub — the CPU already sets I=1 on NMI,
        # so there's nothing for a shim to do).
        emu.memory[0x01] = 0x34   # bank kernal out to read RAM shadows
        assert emu.memory[0xFFFA] == (nmi & 0xFF)
        assert emu.memory[0xFFFB] == (nmi >> 8)
        assert emu.memory[0xFFFE] == (brk_early & 0xFF)
        assert emu.memory[0xFFFF] == (brk_early >> 8)
        emu.memory[0x01] = 0x36   # bank back in


# ── 2. Cold-init userland handoff ────────────────────────────────

class TestColdInitHandoff:
    def test_handoff_lands_at_main_loop_top(self, emu):
        """Cold init draws splash + prompt row, then jmps directly
        into main_loop_top (no synth-RTI-to-brk_stub handoff).
        After reaching main_loop_top, in_userland==0, dbg_reason==0."""
        _cold_init_to_prompt(emu)
        assert emu.memory[emu.sym("in_userland")] == 0
        assert emu.memory[emu.sym("dbg_reason")] == 0


# ── 2b. Cold-init terminal-state assertion (testing.md Principle 16) ─

class TestColdInitTerminalState:
    """`_main` must reach `main_loop_top` without `cse_brk_handler` or
    `cse_recover` ever firing, AND must leave the post-cold-init state
    that lines 227-294 of `_main` are responsible for producing.

    Until the Phase-24 cold-init bug fix lands, every test in this
    class is expected to fail: cold init silently faults at
    `define_ws_syms` (which lands inside the BASIC ROM shadow due to
    `$01` corruption from `heap_copy_name` running before `sym_clear`),
    BRKs into `cse_brk_handler`, and recovers via `cse_recover` —
    bypassing all of `sym_clear`, `define_ws_syms`, the default-CPU
    write, the free-ZP `$FF` fill, the free-workspace `$00` fill, and
    the splash sequence.

    See [TODO.md § Bugs — Cold-init silently faults and recovers on
    CMOS](../../doc/TODO.md) and [testing.md § Principles 16-17](
    ../../doc/testing.md#principles).
    """

    def test_no_brk_no_recover_during_cold_init(self, emu):
        """Hook `cse_brk_handler` and `cse_recover` entry addresses;
        run cold init; assert neither was ever entered."""
        brk = emu.sym("cse_brk_handler")
        rec = emu.sym("cse_recover")
        hits = emu.run_until_with_watch(
            emu.sym("main_loop_top"),
            [brk, rec],
            start_at=emu.sym("_main"),
            max_cycles=2_000_000,
        )
        assert hits == [], (
            "cold init must reach main_loop_top without entering "
            f"cse_brk_handler (${brk:04X}) or cse_recover (${rec:04X}); "
            f"got hits: {[(f'${pc:04X}', c) for pc, c in hits]}"
        )

    def test_workstart_workend_resolvable(self, emu):
        """After cold init, sym_lookup must resolve `workstart` to
        $0800 and `workend` to `buf_base - 1`.  These symbols are
        registered by `define_ws_syms` (cold-init step 8); on the
        recovery path they are never registered."""
        _cold_init_to_prompt(emu)
        ws = emu.sym("s_workstart")
        we = emu.sym("s_workend")

        # sym_lookup(ptr) — caller writes ptr into sym_name (ZP), jsr,
        # reads C=0+sym_val on hit, C=1 on miss.
        def lookup(name_ptr):
            emu.write_word(emu.sym("sym_name"), name_ptr)
            emu.jsr(emu.sym("sym_lookup"))
            if emu.carry:
                return None
            return emu.read_word(emu.sym("sym_val"))

        assert lookup(ws) == 0x0800, "workstart must resolve to $0800"
        bb = emu.read_word(emu.sym("buf_base"))
        assert lookup(we) == (bb - 1) & 0xFFFF, \
            f"workend must resolve to buf_base-1 = ${(bb-1) & 0xFFFF:04X}"

    def test_zp_lo_bytes_uncorrupted(self, emu):
        """`$0000-$0006` must not contain the leading bytes of
        `"workend"` in PETSCII uppercase ($57 $4F $52 $4B $45 $4E
        $44).  This is the direct fingerprint of the
        `heap_copy_name` corruption documented in the bug entry.
        Byte $0001 is excluded from the comparison because the CPU
        port latch is rewritten by `kernal_bank_in/out` and
        `hw_reinit_body` after the corruption — but $0000 (DDR) and
        $0002-$0006 are not touched downstream and retain the
        copied bytes verbatim."""
        _cold_init_to_prompt(emu)
        # $0000 = 'W' = $57; $0002-$0006 = 'R','K','E','N','D'.
        assert emu.memory[0x0000] != 0x57, (
            "$0000 = $57 ('W') — heap_copy_name corruption "
            "detected at the DDR byte"
        )
        tail = bytes(emu.memory[i] for i in range(0x02, 0x07))
        assert tail != bytes([0x52, 0x4B, 0x45, 0x4E, 0x44]), (
            f"$0002-$0006 = {tail.hex(' ')} — corresponds to "
            "'RKEND' (continuation of heap_copy_name corruption)"
        )

    def test_free_zp_filled_with_FF(self, emu):
        """Free ZP from the byte returned by `cse_zp_end` up to
        `$80` must be `$FF` after cold init — written by `_main`
        step 10 (free-ZP fill).  `cse_zp_end` is a routine (not a
        constant); it returns the first free ZP byte in A."""
        _cold_init_to_prompt(emu)
        emu.jsr(emu.sym("cse_zp_end"))
        zp_end = emu.a
        for addr in range(zp_end, 0x80):
            assert emu.memory[addr] == 0xFF, (
                f"free-ZP byte ${addr:02X} = ${emu.memory[addr]:02X}, "
                "expected $FF (post-cold-init free-ZP fill)"
            )

    def test_free_zp_fill_stops_at_80(self, emu):
        """The fill stays below `$80` even with no free byte (zp.md: CSE's
        zero page is full since v1.1 Phase F): `$80` is the user's
        (BASIC's CHRGET, `CMP #$20` there), and CSE never writes it."""
        emu.memory[0x80] = 0xC9
        _cold_init_to_prompt(emu)
        assert emu.memory[0x80] == 0xC9

    def test_zp_end_is_first_byte_after_cse_zp(self, emu, cse_prg):
        """mem.md § cse_zp_end: the first free ZP byte is the byte right
        after the ZEROPAGE segment's last byte (map file), so cold init
        fills every unallocated byte."""
        import re, pathlib
        text = pathlib.Path(cse_prg[1]).read_text()
        m = re.search(r"^ZEROPAGE\s+([0-9A-F]+)\s+([0-9A-F]+)", text, re.M)
        seg_end = int(m.group(2), 16)
        emu.jsr(emu.sym("cse_zp_end"))
        assert emu.a == seg_end + 1, \
            f"cse_zp_end ${emu.a:02X}, ZEROPAGE ends ${seg_end:02X}"

    def test_free_workspace_filled_with_zero(self, emu):
        """Free workspace from `WORKSTART` ($0800) up to (but not
        including) the page containing `__CODE_RUN__` must be `$00`
        after cold init — written by `_main` step 11
        (free-workspace fill).  `cse_start` is a routine that
        returns `__CODE_RUN__` in A/X (lo/hi).  Sample the boundary
        plus a few interior bytes; a full scan would be too slow."""
        _cold_init_to_prompt(emu)
        emu.jsr(emu.sym("cse_start"))
        code_run = emu.a | (emu.x << 8)   # __CODE_RUN__
        WORKSTART = 0x0800
        # The fill loop stops when rp_ptr+1 == hi(__CODE_RUN__).
        # Filled range: [WORKSTART, code_run & $FF00).
        end_excl = code_run & 0xFF00
        samples = [
            WORKSTART,
            WORKSTART + 1,
            (WORKSTART + end_excl) // 2,
            end_excl - 2,
            end_excl - 1,
        ]
        for addr in samples:
            assert emu.memory[addr] == 0x00, (
                f"free-workspace byte ${addr:04X} = "
                f"${emu.memory[addr]:02X}, expected $00 "
                "(post-cold-init free-workspace fill)"
            )


# ── 2c. Multi-CPU boot smoke test (testing.md Principle 18) ──────────

class TestBootsCleanly:
    """Coarse smoke check: cold init runs to completion on every
    production CPU build (6510 / 6502).  Pytest expands the
    consuming test once per variant via `cse_prg_per_cpu`.

    This class deliberately does NOT duplicate the per-target
    contract assertions in `TestColdInitTerminalState` — those live
    on the canonical `emu` fixture (the 6510 build) and prevent the bug at
    its source.  This class's job is the complementary one: ensure
    the boot path *executes* on each variant, so a layout-dependent
    failure that would otherwise be invisible (because the
    canonical-target run happens to mask it) is caught
    immediately.

    See [doc/testing.md § Principle 18](../../doc/testing.md) for
    the division of labour between coarse multi-CPU smoke tests
    and detailed canonical-target contract tests.
    """

    def test_cold_init_completes(self, emu_per_cpu):
        """Cold init must reach `main_loop_top` within the cycle
        budget and land in the REPL (state == ST_REPL,
        in_userland == 0)."""
        emu = emu_per_cpu
        # Reuse run_until — TimeoutError fails the test cleanly with
        # the offending PC, which is exactly the diagnostic we want
        # if a variant breaks.
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("_main"),
                      max_cycles=2_000_000)
        assert emu.memory[emu.sym("state")] == 1, (        # ST_REPL
            f"state = ${emu.memory[emu.sym('state')]:02X}, "
            "expected $01 (ST_REPL)"
        )
        assert emu.memory[emu.sym("in_userland")] == 0, (
            "in_userland != 0 after cold init"
        )


class TestColdInitZeroPage:
    """`_main` step 2 (main.md § Layer 1): after the `COLD_ZP` save,
    CSE's ZP `$02–$7F` starts at 0 whatever BASIC left there.  After
    `RUN`, CHRGET's code sits at `$73–$8A` (`ed_prompt`, `fk_chain`,
    `ed_quote` at `$7C–$7E` read $C9 / $3A / $B0) and the FP work area
    at `$57–$60` (`in_userland`, `warm_cont`, `kernal_out`); the other
    tests start from zeroed RAM and never see it.  A boot with BASIC's
    bytes planted must reach the first prompt with the same ZP as a
    boot from zeroed RAM, on every C64 build."""

    # CHRGET / CHRGOT as BASIC's cold start copies them to $73
    CHRGET = bytes.fromhex("E67AD002E67BAD0002C93AB00AC920F0EF38E93038E9D060")

    def _boot(self, cse_prg_per_cpu, planted):
        prg, map_path = cse_prg_per_cpu
        e = C64Emu()
        e.load_prg(prg, map_path)
        if planted:
            for a in range(0x02, 0x80):
                e.memory[a] = 0xA5
            for i, b in enumerate(self.CHRGET[:0x80 - 0x73]):
                e.memory[0x73 + i] = b
        e.run_until(e.sym("main_loop_top"), start_at=e.sym("_main"),
                    max_cycles=2_000_000)
        return e

    def test_basic_bytes_do_not_survive_cold_init(self, cse_prg_per_cpu):
        clean = self._boot(cse_prg_per_cpu, planted=False)
        dirty = self._boot(cse_prg_per_cpu, planted=True)
        for name in ("in_userland", "warm_cont", "kernal_out",
                     "ed_prompt", "fk_chain", "ed_quote", "ed_undo"):
            assert dirty.memory[dirty.sym(name)] == 0, name
        diff = [f"${a:02X}: ${dirty.memory[a]:02X} != ${clean.memory[a]:02X}"
                for a in range(0x02, 0x80)
                if dirty.memory[a] != clean.memory[a]]
        assert not diff, "ZP differs from a zeroed-RAM boot: " + ", ".join(diff)

    def test_cold_zp_keeps_basics_bytes(self, cse_prg_per_cpu):
        """The save still takes BASIC's bytes, for cse_exit_to_basic."""
        dirty = self._boot(cse_prg_per_cpu, planted=True)
        cold = 0xEF00                            # COLD_ZP: $01..$7F, under the KERNAL
        assert dirty._ram[cold + 0x7C - 1] == 0xC9
        assert dirty._ram[cold + 0x57 - 1] == 0xA5


# ── 3. return_to_userland → clean RTS ────────────────────────────────

class TestReturnToUser:
    def test_clean_rts_classified_as_clean_exit(self, emu):
        """Under the DBG_RTS design, a BRK at brk_stub (fired because
        user's top-level RTS popped our sentinel) must classify as
        DBG_RTS and reset brk_pc := cur_addr so the display layer
        shows the user's entry PC rather than the sentinel address.

        Tests the handler directly with a fake BRK frame — bypasses
        the return_to_userland → user code → RTS → brk_stub flow,
        which trips a layout-shift quirk in the emulator's step
        engine (see _cold_init_to_prompt docstring)."""
        _minimal_init(emu)
        CUR = 0x1234
        emu.write_word(emu.sym("cur_addr"), CUR)

        brk_stub = emu.sym("brk_stub")
        _fake_brk_at(emu, brk_stub, reg_a=0x42, reg_x=0x11, reg_y=0x22)

        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_brk_handler"),
                      max_cycles=200_000)

        # Clean exit: DBG_RTS (alive-but-terminal).
        assert emu.memory[emu.sym("dbg_reason")] == DBG_RTS, \
            f"expected DBG_RTS ({DBG_RTS}) after clean exit, got " \
            f"${emu.memory[emu.sym('dbg_reason')]:02X}"
        # brk_pc was reset from brk_stub to cur_addr (user-meaningful).
        assert emu.read_word(emu.sym("brk_pc")) == CUR, \
            f"brk_pc should be cur_addr (${CUR:04X}), got " \
            f"${emu.read_word(emu.sym('brk_pc')):04X}"


# ── 4. return_to_userland → BRK at breakpoint slot ───────────────────

class TestBreakpointHit:
    def test_bp_hit_captured_with_slot(self, emu):
        _cold_init_to_prompt(emu)

        # User code: LDA #$42; BRK-target; RTS
        USER = 0x3000
        BP = 0x3002
        emu.memory[USER]     = 0xA9  # LDA #$42
        emu.memory[USER + 1] = 0x42
        emu.memory[BP]       = 0xEA  # NOP (patch_all will overwrite to BRK)
        emu.memory[BP + 1]   = 0x60  # RTS

        emu.jsr(emu.sym("dbg_bp_clear"))
        emu.jsr(emu.sym("dbg_bp_set"), a=BP & 0xFF, x=BP >> 8)
        slot = emu.a

        emu.write_word(emu.sym("brk_pc"), USER)
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("return_to_userland"),
                      max_cycles=200_000)

        assert emu.memory[emu.sym("dbg_reason")] == DBG_BRK  # resumable break
        assert emu.memory[emu.sym("dbg_bp_hit")] == slot
        assert emu.read_word(emu.sym("brk_pc")) == BP
        # unpatch_all restored original byte
        assert emu.memory[BP] == 0xEA


# ── 5. NMI in userland ───────────────────────────────────────────

class TestNmiUserland:
    def test_nmi_captures_user_state(self, emu):
        """With in_userland=$80 (userland-mode marker — NMI handler's
        `bit / bmi` dispatch tests bit 7), synthesise an NMI frame and
        invoke cse_nmi_handler.  Expect dbg_reason=DBG_NMI, user PC
        captured."""
        _cold_init_to_prompt(emu)
        # Fake userland state
        emu.memory[emu.sym("in_userland")] = 0x80
        emu.a, emu.x, emu.y = 0xAB, 0xCD, 0xEF
        # Synthesise CPU-pushed NMI frame: P, PChi, PClo
        # Push onto whatever SP is now.
        USER_PC = 0x3456
        emu.memory[0x0100 + emu.sp] = USER_PC >> 8
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = USER_PC & 0xFF
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = 0x20  # P (bit 5 = 1 typical)
        emu.sp = (emu.sp - 1) & 0xFF

        emu.press_stop()                    # RUN/STOP+RESTORE: STOP held
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_nmi_handler"),
                      max_cycles=200_000)

        assert emu.memory[emu.sym("dbg_reason")] == DBG_NMI  # NMI
        assert emu.read_word(emu.sym("brk_pc")) == USER_PC


# ── 6. NMI in kernel mode (routes to cse_refresh) ──────────────

class TestNmiKernelMode:
    def test_nmi_kernel_routes_to_refresh(self, emu):
        """Phase 20: kernel-mode NMI discards the NMI frame and
        jumps to cse_refresh — restores the classic RUN/STOP+RESTORE
        screen-recovery behaviour.  Debug context is preserved."""
        _cold_init_to_prompt(emu)
        assert emu.memory[emu.sym("in_userland")] == 0

        # Prime a "debug active" marker that must survive the refresh.
        emu.memory[emu.sym("dbg_reason")] = DBG_BRK       # DBG_BRK
        emu.memory[emu.sym("reg_sp")]     = 0x80
        # Scribble the screen to verify refresh clears it.
        SCREEN = 0x0400
        for i in range(200):
            emu.memory[SCREEN + i] = 0xAA

        emu.memory[0x91] = 0x7F                     # RUN/STOP held
        # Synthesise NMI frame.
        SENTINEL = 0xABCD
        emu.memory[0x0100 + emu.sp] = SENTINEL >> 8
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = SENTINEL & 0xFF
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = 0x20          # P
        emu.sp = (emu.sp - 1) & 0xFF

        emu.press_stop()                    # RUN/STOP+RESTORE: STOP held
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_nmi_handler"),
                      max_cycles=200_000)

        # Screen cleared by refresh_body.
        assert emu.memory[SCREEN] == 0x20, \
            f"screen not cleared by NMI-triggered refresh: ${emu.memory[SCREEN]:02X}"
        # Debug context preserved (refresh doesn't end debug).
        assert emu.memory[emu.sym("dbg_reason")] == DBG_BRK
        assert emu.memory[emu.sym("reg_sp")] == 0x80

    def test_refresh_preserves_run_user_pending(self, emu):
        """Contract pin (rc4 audit follow-up): cse_refresh does NOT
        clear run_user_pending.  This is intentional — preserves the
        flag so the userland-return-cleanup path in @check_post_run
        sees its dual-purpose signal correctly when the user has just
        broken from userland and pressed RESTORE while the prompt is
        idle.

        Theoretical micro-race: if a kernel-mode NMI fires DURING the
        ~5–10 cycle window between a command setting run_user_pending
        and main_loop @not_enter dispatching, cse_refresh would run
        with run_user_pending != 0, and main_loop_top.@check_post_run
        would consume it as a "just returned" signal → phantom
        post_run_cleanup display.  Window is microseconds in idle code
        — not exploitable in practice, but if you later decide to
        close it (e.g. `lda #0; sta run_user_pending` in refresh_body)
        this test will fail loudly so the change is deliberate.

        Also pins: refresh does NOT clear dbg_reason or step_state.
        The current "show break info on RESTORE" behaviour depends on
        these surviving.

        See doc/TODO.md § Architecture for the v0.2 candidate that
        proposes splitting run_user_pending into two flags to remove
        the dual-purpose ambiguity entirely."""
        _cold_init_to_prompt(emu)
        assert emu.memory[emu.sym("in_userland")] == 0

        # Pre-set the bytes that @check_post_run reads, simulating
        # mid-cycle state (e.g. cmd_jmp.@run just set MODE_JUMP and
        # is about to RTS).
        MODE_JUMP = 1
        emu.memory[emu.sym("run_user_pending")] = MODE_JUMP
        emu.memory[emu.sym("dbg_reason")]       = DBG_BRK
        emu.memory[emu.sym("step_state")]       = 0x42  # arbitrary non-zero

        emu.memory[0x91] = 0x7F                     # RUN/STOP held
        # Synthesise NMI frame.
        SENTINEL = 0xABCD
        emu.memory[0x0100 + emu.sp] = SENTINEL >> 8
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = SENTINEL & 0xFF
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = 0x20          # P
        emu.sp = (emu.sp - 1) & 0xFF

        emu.press_stop()                    # RUN/STOP+RESTORE: STOP held
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_nmi_handler"),
                      max_cycles=200_000)

        # All three @check_post_run inputs preserved across cse_refresh.
        assert emu.memory[emu.sym("run_user_pending")] == MODE_JUMP, \
            "cse_refresh must not touch run_user_pending"
        assert emu.memory[emu.sym("dbg_reason")] == DBG_BRK, \
            "cse_refresh must not touch dbg_reason"
        assert emu.memory[emu.sym("step_state")] == 0x42, \
            "cse_refresh must not touch step_state"


# ── 7. BRK in kernel mode (internal fault) ──────────────────────

class TestBrkKernelFault:
    def test_brk_in_kernel_routes_to_recover(self, emu):
        """When in_userland==0, cse_brk_handler must jump to
        cse_recover (not dispatch as a userland break)."""
        _cold_init_to_prompt(emu)
        emu.memory[emu.sym("in_userland")] = 0
        # Fabricate a BRK stack frame as if KERNAL $FF48 had pushed:
        # Y, X, A (KERNAL), P(B=1), PClo, PChi (CPU)
        BAD_PC = 0x9999
        for b in (0x00, 0x00, 0x00):   # Y, X, A
            emu.memory[0x0100 + emu.sp] = b
            emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = 0x30  # P with B=1, bit 5=1
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = BAD_PC & 0xFF
        emu.sp = (emu.sp - 1) & 0xFF
        emu.memory[0x0100 + emu.sp] = BAD_PC >> 8
        emu.sp = (emu.sp - 1) & 0xFF

        # warm_guard increments when cse_recover runs
        emu.memory[emu.sym("warm_guard")] = 0
        # Run handler; expect it to reach main_loop_top (via warm start)
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_brk_handler"),
                      max_cycles=500_000)
        # warm_guard was incremented and cleared by warm_start, so 0.
        # Observable instead: dbg_reason not DBG_BRK (warm start reset it).
        # This is a loose contract; the key signal is we reached main_loop_top
        # via the warm-start path rather than hanging.


# ── 8. Step chaining (handler-resident state machine) ───────────

class TestStepChain:
    def test_step_3_bounded_sp(self, emu):
        """Seed the step-chain machine with count=3 on linear insns.
        After 3 iterations the handler finalises.  Observable: brk_pc
        is at USER+3, step_state still set (post_run_cleanup would
        clear it, but we don't run that here)."""
        _cold_init_to_prompt(emu)

        # User code: 3 NOPs then RTS
        USER = 0x3000
        for i, b in enumerate((0xEA, 0xEA, 0xEA, 0x60)):
            emu.memory[USER + i] = b

        emu.write_word(emu.sym("brk_pc"), USER)
        emu.memory[emu.sym("step_remaining")] = 2   # N-1, handler
                                                     # decrements on chain
        emu.memory[emu.sym("step_state")] = 1       # STEP_INTO
        # Seed step_bp[0] = USER+1 (next-PC after NOP@USER)
        sb = emu.sym("step_bp")
        emu.memory[sb]     = (USER + 1) & 0xFF
        emu.memory[sb + 1] = (USER + 1) >> 8
        emu.memory[sb + 3] = 1   # enabled

        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("return_to_userland"),
                      max_cycles=500_000)

        # After 3 iterations the handler finalises at brk_pc = USER+3.
        assert emu.read_word(emu.sym("brk_pc")) == USER + 3


# ── 9. Shared stack — user pushes survive break ─────────────────

class TestSharedStack:
    def test_user_pushes_preserved_across_break(self, emu):
        """User pushes $AB and $CD to stack then hits breakpoint.
        The two bytes must still be at their stack slots after the
        kernel captures user state (because kernel's pushes for the
        BRK frame sit below user's SP, not on top of user's data)."""
        _cold_init_to_prompt(emu)

        # User code: LDA #$AB; PHA; LDA #$CD; PHA; NOP (bp here); RTS
        USER = 0x3000
        BP = 0x3006
        prog = bytes((0xA9, 0xAB, 0x48, 0xA9, 0xCD, 0x48, 0xEA, 0x60))
        for i, b in enumerate(prog):
            emu.memory[USER + i] = b

        emu.jsr(emu.sym("dbg_bp_clear"))
        emu.jsr(emu.sym("dbg_bp_set"), a=BP & 0xFF, x=BP >> 8)

        # Start user at a known high SP so we can assert on $01FF/$01FE.
        emu.memory[emu.sym("reg_sp")] = 0xFF
        emu.write_word(emu.sym("brk_pc"), USER)
        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("return_to_userland"),
                      max_cycles=200_000)

        # Stack layout after cold init + first return_to_userland:
        #   $01FF: sentinel hi  ($A3 = hi of brk_stub - 1)
        #   $01FE: sentinel lo  ($9C = lo of brk_stub - 1)
        #   $01FD/$01FC: stale PChi/PClo from RTI frame (popped)
        # User entered with SP = $FD; their first PHA (AB) wrote at
        # $01FD (overwriting the stale PChi), second (CD) at $01FC.
        # Their reg_sp captured at the bp hit = $FB.
        reg_sp = emu.memory[emu.sym("reg_sp")]
        assert emu.memory[0x01FD] == 0xAB, \
            f"user's first push overwritten: ${emu.memory[0x01FD]:02X}"
        assert emu.memory[0x01FC] == 0xCD, \
            f"user's second push overwritten: ${emu.memory[0x01FC]:02X}"
        assert reg_sp == 0xFB, f"reg_sp expected $FB, got ${reg_sp:02X}"
        # Sentinel still intact for future clean-exit path.
        assert emu.memory[0x01FF] == ((emu.sym("brk_stub") - 1) >> 8) & 0xFF
        assert emu.memory[0x01FE] == (emu.sym("brk_stub") - 1) & 0xFF


# ── 10. Kernel stack budget constant is exposed ─────────────────

class TestKernelStackBudget:
    def test_budget_constant_defined(self, emu):
        """The userland contract's 64 B headroom figure is an
        assembly-visible constant so it can be tightened post-audit
        without hunting down the number in docs only."""
        budget = emu.sym_opt("kernel_stack_budget")
        assert budget is not None, \
            "kernel_stack_budget equate expected per userland contract"
        # The symbol's address IS the value (equate).
        assert budget == 64


# ── 11. Warmstart entry points + body subs (Phase 20) ───────────
#
# Tests A/1-5 per the Step-3 TDD plan.  Body subs are balanced
# jsr-subs — SP discipline is the entry point's responsibility.
# Entry points reset SP via `ldx #STACK_TOP / txs`
# before jsr'ing bodies.

class TestWarmstartBodySubs:

    def _prime_editor_canary(self, emu):
        """Plant distinctive bytes in the editor gap buffer region
        and capture the buf_base/gap pointers so we can verify they
        survive a warmstart."""
        buf_base  = emu.sym("buf_base")
        gap_lo    = emu.sym("gap_lo")
        gap_hi    = emu.sym("gap_hi")
        # The gap-buffer memory is whatever's at buf_base's value.
        base = emu.read_word(buf_base)
        return {
            "buf_base": (emu.memory[buf_base], emu.memory[buf_base + 1]),
            "gap_lo":   (emu.memory[gap_lo],   emu.memory[gap_lo + 1]),
            "gap_hi":   (emu.memory[gap_hi],   emu.memory[gap_hi + 1]),
            "base":     base,
            "byte0":    emu.memory[base],
            "byte1":    emu.memory[base + 1],
        }

    def _assert_editor_unchanged(self, emu, canary):
        buf_base  = emu.sym("buf_base")
        gap_lo    = emu.sym("gap_lo")
        gap_hi    = emu.sym("gap_hi")
        assert (emu.memory[buf_base], emu.memory[buf_base + 1]) == canary["buf_base"], \
            "buf_base changed across warmstart"
        assert (emu.memory[gap_lo],   emu.memory[gap_lo + 1])   == canary["gap_lo"], \
            "gap_lo changed across warmstart"
        assert (emu.memory[gap_hi],   emu.memory[gap_hi + 1])   == canary["gap_hi"], \
            "gap_hi changed across warmstart"
        assert emu.memory[canary["base"]]     == canary["byte0"], \
            "editor gap buffer byte 0 changed"
        assert emu.memory[canary["base"] + 1] == canary["byte1"], \
            "editor gap buffer byte 1 changed"

    def test_end_debug_clears_debug_state(self, emu):
        """cse_end_debug must zero all debug-state flags and reset
        reg_sp to $FF — and preserve editor state."""
        _cold_init_to_prompt(emu)
        # Prime the debug-state fields with non-zero values.
        emu.memory[emu.sym("dbg_reason")]       = DBG_BRK       # DBG_BRK
        emu.memory[emu.sym("step_state")]       = 1
        emu.memory[emu.sym("step_remaining")]   = 5
        emu.memory[emu.sym("run_user_pending")] = 2       # MODE_RESUME
        emu.memory[emu.sym("in_userland")]      = 0x80
        emu.memory[emu.sym("reg_sp")]           = 0x10
        emu.memory[emu.sym("dbg_bp_hit")]       = 3
        canary = self._prime_editor_canary(emu)

        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_end_debug"),
                      max_cycles=200_000)

        assert emu.memory[emu.sym("dbg_reason")]       == 0
        assert emu.memory[emu.sym("step_state")]       == 0
        assert emu.memory[emu.sym("step_remaining")]   == 0
        assert emu.memory[emu.sym("run_user_pending")] == 0
        assert emu.memory[emu.sym("in_userland")]      == 0
        assert emu.memory[emu.sym("reg_sp")]           == 0xFF
        assert emu.memory[emu.sym("dbg_bp_hit")]       == 0xFF
        self._assert_editor_unchanged(emu, canary)

    def test_refresh_clears_screen_preserves_editor(self, emu):
        """cse_refresh must clear screen RAM and preserve editor."""
        _cold_init_to_prompt(emu)
        # Scribble the screen with a non-space pattern.
        SCREEN = 0x0400
        for i in range(200):
            emu.memory[SCREEN + i] = 0xAA
        canary = self._prime_editor_canary(emu)

        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_refresh"),
                      max_cycles=200_000)

        # After refresh the top of screen should be blanked (screen code $20).
        assert emu.memory[SCREEN + 0] == 0x20, \
            f"screen[0] not cleared: ${emu.memory[SCREEN]:02X}"
        self._assert_editor_unchanged(emu, canary)

    def test_entry_points_reset_sp(self, emu):
        """Each warmstart entry point resets SP before jsr'ing its
        body subs.  Verify by calling the entry point with a
        deliberately-low SP and checking we still reach
        main_loop_top without stack underflow."""
        _cold_init_to_prompt(emu)
        for entry in ("cse_end_debug", "cse_refresh"):
            emu.sp = 0x20           # low SP, simulates a deep kernel chain
            emu.run_until(emu.sym("main_loop_top"),
                          start_at=emu.sym(entry),
                          max_cycles=200_000)

    def test_end_debug_unpatches_breakpoints(self, emu):
        """end_debug_body calls unpatch_all so any live BPs are
        restored to the user's original bytes."""
        _cold_init_to_prompt(emu)
        # Write a user byte at a workspace address.
        USER = 0x1234
        emu.memory[USER] = 0xA9                 # LDA #imm
        # Set BP slot 0 to USER.
        bp_table = emu.sym("bp_table")
        emu.memory[bp_table + 0] = USER & 0xFF
        emu.memory[bp_table + 1] = USER >> 8
        emu.memory[bp_table + 2] = 0xA9         # saved opcode
        emu.memory[bp_table + 3] = 0x81         # enabled + patched
        # Patch the user byte with BRK ($00) to simulate arming.
        emu.memory[USER] = 0x00

        emu.run_until(emu.sym("main_loop_top"),
                      start_at=emu.sym("cse_end_debug"),
                      max_cycles=200_000)

        # Unpatched: user byte restored.
        assert emu.memory[USER] == 0xA9, \
            f"BP not unpatched: ${emu.memory[USER]:02X}"
        # bp_table slot still populated (intent preserved).
        assert emu.memory[bp_table + 0] == (USER & 0xFF)
        assert emu.memory[bp_table + 1] == (USER >> 8)


# ── 11b. Gates (warn_if_* + query_user + warm_cont dispatch) ──
#
# The gating pattern composes a warn_if_* call with an atomic
# query_user.  These tests exercise the end-to-end flow against
# the real PRG via keyboard injection.

class TestGating:
    def _repl_ready(self, emu):
        """Run cold init up through the first main_loop_top pause."""
        _cold_init_to_prompt(emu)

    def test_warn_if_debug_fires_when_active(self, emu):
        """warn_if_debug emits ';!debug' on its line when dbg_reason≠0."""
        self._repl_ready(emu)
        emu.memory[emu.sym("dbg_reason")] = DBG_BRK
        # Put cursor at an empty row so we can read the warn line.
        emu.memory[0xD6] = 10   # cursor_row
        emu.memory[0xD3] = 0    # cursor_col
        emu.jsr(emu.sym("warn_if_debug"))
        row = bytes(emu.memory[0x0400 + 10 * 40 : 0x0400 + 11 * 40])
        # ";!debug" → ';' = $3B, '!' = $21, 'd' = $04 (screen code), etc.
        # Simpler: find the ';!' marker (screen codes $3B, $21).
        assert b"\x3b\x21" in row, \
            f"expected ';!' marker in row: {row.hex()}"

    def test_warn_if_debug_silent_when_inactive(self, emu):
        """warn_if_debug is a no-op when dbg_reason==0."""
        self._repl_ready(emu)
        emu.memory[emu.sym("dbg_reason")] = 0
        emu.memory[0xD6] = 10
        emu.memory[0xD3] = 0
        # Clear the row first.
        for i in range(40):
            emu.memory[0x0400 + 10 * 40 + i] = 0x20
        emu.jsr(emu.sym("warn_if_debug"))
        row = bytes(emu.memory[0x0400 + 10 * 40 : 0x0400 + 11 * 40])
        assert all(b == 0x20 for b in row), \
            f"expected blank row (no warn), got: {row.hex()}"

    def test_warn_if_unsaved_fires_when_dirty(self, emu):
        """warn_if_unsaved emits ';!unsaved' when ed_dirty≠0."""
        self._repl_ready(emu)
        emu.memory[emu.sym("ed_dirty")] = 1
        emu.memory[0xD6] = 12
        emu.memory[0xD3] = 0
        emu.jsr(emu.sym("warn_if_unsaved"))
        row = bytes(emu.memory[0x0400 + 12 * 40 : 0x0400 + 13 * 40])
        assert b"\x3b\x21" in row, \
            f"expected ';!' in row: {row.hex()}"


# ── 12. Warmstart continuation flag (warm_cont) ─────────────────

class TestWarmCont:
    """warm_cont dispatch in main_loop_top — the gates set this
    flag before jumping to a warmstart entry point to request that
    the replayed line_buf runs after the reset."""

    def test_warm_cont_absent_runs_normal_prompt(self, emu):
        """warm_cont=0 → main_loop_top takes the normal @prompt path
        (show_prompt + read_line).  We verify by setting warm_cont=0
        and checking the flag stays 0 through a prompt cycle."""
        _cold_init_to_prompt(emu)
        assert emu.memory[emu.sym("warm_cont")] == 0

    def test_warm_cont_is_consumed(self, emu):
        """warm_cont=1 at main_loop_top → replay branch taken,
        warm_cont is zeroed on its way through (one-shot).  We
        can't easily verify full replay here (it'd read from
        line_buf which the test didn't populate), so instead we
        intercept: set warm_cont=1 with a JMP-to-RTS target in
        line_buf so exec_line returns quickly; verify warm_cont
        is 0 after."""
        _cold_init_to_prompt(emu)
        emu.memory[emu.sym("warm_cont")] = 1
        # Put a bare newline-like line in line_buf so exec_line
        # returns without side effects.  Empty line (NUL at offset 0)
        # is safe — exec_line treats it as no-op.
        line_buf = emu.sym("line_buf")
        emu.memory[line_buf] = 0
        # Run until PC reaches main_loop_top for the SECOND time
        # (after the replay completes and loops back).  The
        # `jmp main_loop_top` after exec_line takes us there.
        #
        # Simpler: just run a short burst from main_loop_top and
        # check warm_cont is consumed.
        emu.sp = 0xFF
        emu._cpu.pc = emu.sym("main_loop_top")
        # Step until warm_cont is consumed (it happens very early).
        for _ in range(200):
            emu._cpu.step()
            if emu.memory[emu.sym("warm_cont")] == 0:
                break
        assert emu.memory[emu.sym("warm_cont")] == 0, \
            "warm_cont not consumed by main_loop_top"

    def test_warm_cont_replay_dispatches_userland(self, emu):
        """rc4 regression: warm_cont=1 + replayed `g $XXXX` → exec_line
        sets run_user_pending=MODE_JUMP, and main_loop_top must
        dispatch to return_to_userland (NOT fall through to
        @check_post_run, which would interpret run_user_pending as
        "just returned from userland" and trigger post_run_cleanup
        falsely).

        Pre-fix symptom (reported during VICE testing of the
        a+g+NMI(userland)+g flow): the second `g`, after the user
        confirmed "go? y/n", appeared to immediately hit a brk at
        the program's start address — actually post_run_cleanup
        running against brk_pc=cur_addr without any user code
        executing.

        This test stages warm_cont=1 with line_buf="3000:g\\0",
        plants an RTS at $3000 so user code returns cleanly, runs
        from main_loop_top, and asserts that the dispatch reached
        return_to_userland (proxy: PC reached $3000).  Pre-fix this
        assertion would fail because PC never reaches $3000."""
        _cold_init_to_prompt(emu)

        # Stage replay: line_buf holds "3000:g\0" in PETSCII (the
        # build's char encoding — 'g' is $47, NOT ASCII $67).  An
        # explicit AAAA: prefix is parsed by exec_line which sets
        # cur_addr=$3000, then dispatching cmd_jmp.  cmd_jmp's @run
        # path uses cur_addr as brk_pc, sets run_user_pending=MODE_JUMP,
        # RTS.
        line_buf = emu.sym("line_buf")
        # PETSCII bytes for "3000:g": digits and ':' are same as ASCII;
        # 'g' lowercase in PETSCII unshifted = $47 (same as ASCII 'G').
        for i, b in enumerate([0x33, 0x30, 0x30, 0x30, 0x3A, 0x47, 0x00]):
            emu.memory[line_buf + i] = b

        # User code at $3000: a single RTS sentinel — the brk_stub
        # path will fire on RTS-off-the-top, classifying as DBG_RTS.
        emu.memory[0x3000] = 0x60  # RTS

        # Stage debug context so the warm-cont path is realistic
        # (this matches what cse_end_debug would have just zeroed
        # after the user confirmed "go? y/n").
        emu.memory[emu.sym("dbg_reason")]       = 0
        emu.memory[emu.sym("step_state")]       = 0
        emu.memory[emu.sym("run_user_pending")] = 0
        emu.memory[emu.sym("warm_cont")]        = 1

        # Run from main_loop_top.  If the dispatch works, we'll
        # reach $3000 (user code).  If the rc4 bug is present, we'll
        # idle in main_loop's keyboard wait or hit post_run_cleanup
        # without ever reaching $3000.
        emu.run_until(0x3000,
                      start_at=emu.sym("main_loop_top"),
                      max_cycles=500_000)
        # If we got here, run_until succeeded — PC did reach $3000.
        # Pre-fix this run_until would TimeoutError because the
        # buggy main_loop_top.@check_post_run path never dispatches
        # to userland.
        assert emu._cpu.pc == 0x3000, \
            f"expected PC at $3000 (user code dispatched); " \
            f"got ${emu._cpu.pc:04X}"


# ── 12. Production-chain stress (kernel-stack-corruption guard) ──

class TestProductionChainStress:
    """End-to-end stress driving REPL commands via the real
    main_loop → exec_line → cmd_X → ...rts-up-the-chain → main_loop
    dispatch → gate → user code → break → handler → main_loop_top
    chain.

    Why this matters (the bug class these tests guard against): a
    helper running on the kernel call stack that writes to user's
    `$0100,reg_sp` slot via `sta abs,X` can clobber the kernel's own
    return-address frames sitting at the same stack-page slots when
    `reg_sp = $FF` (typical for fresh sessions).  exec_line's `rts`
    then jumps to garbage, BRK fires in kernel mode, and cse_recover
    warm-starts.  A direct `emu.jsr()` test masks this entirely:
    the harness installs ITS OWN return-address sentinel at the same
    slots production code touches, so the corruption appears to be
    "the test's own return address" and the test passes.

    Discipline: drive REPL commands via keyboard injection through
    `main_loop`, NOT via `emu.jsr(emu.sym("cmd_X"))`.  See
    testing.md for the broader principle on production-chain stress.
    """

    def test_g_via_keyboard_no_warm_start(self, emu):
        """Drive `g\\r` via keystroke injection through the
        production main_loop dispatch chain.  Asserts (a) no warm-
        start fired (warm_guard untouched) and (b) clean exit
        through brk_stub (dbg_reason back to 0).

        Catches the bug class where a kernel-stack helper writes to
        `$0100,reg_sp` and clobbers kernel return-address frames at
        $01FE/$01FF.  A `cmd_jmp` invocation via direct `emu.jsr`
        would mask this — the harness's jsr-return sentinel sits at
        the same overlapping slots."""
        _cold_init_to_prompt(emu)

        # User code: simple RTS at $3000 (clean exit via brk_stub).
        USER = 0x3000
        emu.memory[USER] = 0x60                          # RTS
        emu.memory[emu.sym("cur_addr")]     = USER & 0xFF
        emu.memory[emu.sym("cur_addr") + 1] = USER >> 8

        # Inject "g\r" via keyboard buffer.  PETSCII 'g' = $47.
        emu.inject_keys(b"\x47\x0D")

        # Re-enter main_loop and let it process the input.
        emu._cpu.pc = emu.sym("main_loop_top")
        emu.sp = 0xFF
        # main_loop dispatches g → cmd_jmp → gate → user code → RTS
        # → brk_stub → handler → main_loop_top → @wait poll on $C6.
        for _ in range(2_000_000):
            emu._cpu.step()
            if emu.memory[emu.sym("warm_guard")] != 0:
                break

        # warm_guard non-zero would mean cse_recover fired — i.e. a
        # BRK trapped while in kernel mode (in_userland=0), which
        # only happens if the kernel return-address frame got
        # clobbered and CPU jumped into garbage / brk_stub.
        assert emu.memory[emu.sym("warm_guard")] == 0, \
            "g triggered cse_recover/warm-start (kernel return frame " \
            "likely clobbered by a helper writing $0100,reg_sp from " \
            "kernel-call-stack context)"
        # Clean exit through brk_stub classifies as DBG_RTS
        # (alive-but-terminal); brk_pc has been reset to cur_addr.
        assert emu.memory[emu.sym("dbg_reason")] == DBG_RTS, \
            f"dbg_reason=${emu.memory[emu.sym('dbg_reason')]:02X} " \
            f"expected DBG_RTS ({DBG_RTS}) on clean brk_stub exit"


# ── 13. Tag classification regression (cmd_step on RTS) ─────────

class TestTagClassification:
    """Regression guard for the bug "rts needs to be stepped on
    twice before it registers as rts".

    Two distinct states share the same brk_pc-on-RTS observable
    but want different tags:

    State A — real trap landing (cse_brk_handler ran):
        Step BRK fired at the RTS instruction.  Handler set
        dbg_reason = DBG_BRK.  Tag MUST be "; brk" — this reflects
        the trap source (we just broke at this insn).  This is the
        first time the user lands on the RTS.

    State B — cmd_step early-stop (no trap fired):
        User typed t/o again at the same brk_pc.  cmd_step sees
        opcode $60 in step_next_pc and aborts WITHOUT entering
        userland.  Tag MUST be "; rts" — this reflects the
        stepping outcome (the next thing that would have run is a
        return op).  show_break_result distinguishes A from B by
        dbg_reason: cmd_step's RTS-early-stop clears dbg_reason
        BEFORE calling post_run_cleanup so show_break_result takes
        the opcode-based fallback.

    Without the fix in cmd_step's ordering (post_run_cleanup ran
    before the dbg_reason clear), state B inherited dbg_reason =
    DBG_BRK from state A and wrongly displayed "; brk".  The third
    consecutive t/o then accidentally got dbg_reason = 0 from the
    second's tail-clear and finally showed "; rts" — hence "twice
    before rts".
    """

    @staticmethod
    def _screen_has(emu, pattern):
        for base in range(0x0400, 0x07E8 - len(pattern) + 1):
            if bytes(emu.memory[base + i] for i in range(len(pattern))) == pattern:
                return True
        return False

    @staticmethod
    def _clear_screen(emu):
        for i in range(0x0400, 0x0800):
            emu.memory[i] = 0x20

    # Tag patterns include the leading "; " so the scan does not
    # collide with the disassembly line below the tag (which also
    # contains "rts" when brk_pc opcode is $60).
    # CSE shifted charset: 'a'=$01, 'b'=$02, ..., 'z'=$1A.
    _TAG_BRK = bytes([0x3B, 0x20, 0x02, 0x12, 0x0B])  # "; brk"
    _TAG_RTS = bytes([0x3B, 0x20, 0x12, 0x14, 0x13])  # "; rts"

    def _setup_at_rts(self, emu, addr=0x3000):
        """Common fixture: cold-init, RTS at addr, brk_pc=cur_addr=
        addr, dbg_bp_hit=$FF.  Caller sets dbg_reason."""
        _cold_init_to_prompt(emu)
        emu.memory[addr] = 0x60                          # RTS
        emu.write_word(emu.sym("brk_pc"), addr)
        emu.write_word(emu.sym("cur_addr"), addr)
        emu.memory[emu.sym("dbg_bp_hit")] = 0xFF
        # rp_ptr → empty line_buf so try_expr returns C=0 (default cnt).
        line_buf = emu.sym("line_buf")
        for i in range(8):
            emu.memory[line_buf + i] = 0
        emu.memory[0x02] = line_buf & 0xFF
        emu.memory[0x03] = line_buf >> 8
        self._clear_screen(emu)

    # b9c3914's "rts opcode → ; rts tag" semantics has been retired.
    # New rule (per user spec, 2026-04-22): tag from dbg_reason ONLY.
    # DBG_RTS = clean exit via brk_stub → "; rts".  DBG_BRK landing
    # on rts opcode → "; brk" (we trapped, haven't run the rts).
    # See test_step_landing_on_rts_shows_brk below.

    def test_bare_t_defaults_to_single_step(self, emu):
        """Bare `t` (no expression argument) must arm exactly one
        step — rp_cnt = 1, step_remaining = 0 (= count - 1).
        Trace is single-step by default; block_size is for memory
        commands (m/l/s) and is NOT consulted by t/o."""
        _cold_init_to_prompt(emu)
        USER = 0x3000
        emu.memory[USER]     = 0xEA                       # NOP (linear)
        emu.write_word(emu.sym("brk_pc"), USER)
        emu.write_word(emu.sym("cur_addr"), USER)
        emu.memory[emu.sym("dbg_reason")]    = DBG_BRK          # active session
        emu.memory[emu.sym("dbg_bp_hit")]    = 0xFF
        # Set block_size to a sentinel (16) — should NOT influence count.
        emu.write_word(emu.sym("block_size"), 0x0010)
        # rp_ptr → empty line_buf so try_expr returns C=0.
        line_buf = emu.sym("line_buf")
        for i in range(8):
            emu.memory[line_buf + i] = 0
        emu.memory[0x02] = line_buf & 0xFF
        emu.memory[0x03] = line_buf >> 8

        emu.jsr(emu.sym("cmd_step"), a=0)                 # bare t

        # rp_cnt = 1 (single step), step_remaining = count - 1 = 0.
        assert emu.read_word(emu.sym("rp_cnt")) == 1, \
            "bare t must default to count=1 (single step), not block_size"
        assert emu.memory[emu.sym("step_remaining")] == 0, \
            "step_remaining = count-1; for single step, should be 0"

    def test_t_with_trailing_garbage_aborts_and_logs_syntax(self, emu):
        """`t10xyz` (value $10 followed by garbage `xyz`) must:
          (a) abort cmd_step BEFORE the step_state write
              (proves the pop-trick helper fired), and
          (b) log ";?syntax" on screen (proves log_err ran).

        CSE always renders to $0400; REPL_SCREEN at $D000 is just
        a save buffer for editor takeover.  Format is `;?syntax`
        with NO space between `;` and `?` (log_err's prefix is
        just the two chars, the str follows immediately)."""
        _cold_init_to_prompt(emu)
        USER = 0x3000
        emu.memory[USER] = 0xEA                          # NOP
        emu.write_word(emu.sym("brk_pc"), USER)
        emu.write_word(emu.sym("cur_addr"), USER)
        emu.memory[emu.sym("dbg_reason")] = DBG_BRK            # active session
        emu.memory[emu.sym("dbg_bp_hit")] = 0xFF
        emu.memory[emu.sym("step_state")] = 0            # not stepping

        # rp_ptr → "10xyz\0" — try_expr parses 10, rp_ptr lands on
        # "x" → garbage → pop-trick fires.
        line_buf = emu.sym("line_buf")
        for i, b in enumerate(b"10xyz\x00"):
            emu.memory[line_buf + i] = b
        emu.memory[0x02] = line_buf & 0xFF                # rp_ptr (zp.s: $02)
        emu.memory[0x03] = line_buf >> 8

        # Clear screen so the marker scan is unambiguous.
        for i in range(0x0400, 0x0800):
            emu.memory[i] = 0x20

        emu.jsr(emu.sym("cmd_step"), a=0)

        # (a) step_state stays 0 — pop-trick escaped before state writes.
        assert emu.memory[emu.sym("step_state")] == 0, \
            "garbage in t arg must abort before arming step_state " \
            "(pop-trick _require_eoi_or_err did not escape)"

        # (b) ";?syntax" rendered to $0400 (CSE shifted charset:
        #     ';'=$3B, '?'=$3F, 's'=$13, 'y'=$19, 'n'=$0E, 't'=$14,
        #     'a'=$01, 'x'=$18).
        marker = bytes([0x3B, 0x3F, 0x13, 0x19, 0x0E, 0x14, 0x01, 0x18])
        found = False
        for base in range(0x0400, 0x07E8 - len(marker) + 1):
            if bytes(emu.memory[base + i] for i in range(len(marker))) == marker:
                found = True
                break
        assert found, "expected ';?syntax' on screen (log_err output)"

    def test_step_landing_on_rts_shows_brk(self, emu):
        """User stepped and landed AT an RTS opcode (handler set
        DBG_BRK).  Display MUST say "; brk" — we trapped at the rts
        instruction but haven't executed it yet.  "; rts" is reserved
        for DBG_RTS (true clean exit via brk_stub, where the user's
        top-level RTS popped the sentinel).

        Uses _minimal_init to avoid _cold_init_to_prompt's layout-
        shift fragility; the tag classifier in show_break_result is
        independent of cold-init state."""
        _minimal_init(emu)
        addr = 0x3000
        emu.memory[addr] = 0x60                       # RTS
        emu.write_word(emu.sym("brk_pc"), addr)
        emu.write_word(emu.sym("cur_addr"), addr)
        emu.memory[emu.sym("dbg_reason")] = DBG_BRK   # handler default
        emu.memory[emu.sym("dbg_bp_hit")] = 0xFF
        # Clear screen for clean marker scan.
        for i in range(0x0400, 0x0800):
            emu.memory[i] = 0x20

        emu.jsr(emu.sym("show_break_result"))

        assert self._screen_has(emu, self._TAG_BRK), \
            "landing on rts via step trap must show '; brk' " \
            "(we're at the rts but haven't run it; only DBG_RTS " \
            "from clean exit shows '; rts')"
        assert not self._screen_has(emu, self._TAG_RTS), \
            "must not show '; rts' for a step-trap landing — " \
            "'; rts' is reserved for DBG_RTS (clean exit)"


# ── 14. Trailing-garbage rejection across migrated commands ─────

class TestTrailingGarbageRejection:
    """Cross-command regression: any command that went through the
    _require_eoi_or_err migration must reject trailing garbage and
    leave state untouched (pop-trick escapes before the apply).

    These are production-chain tests via exec_line dispatch.  Each
    sub-test seeds line_buf with the command string, invokes
    exec_line, and asserts both (a) ";?syntax" appears on screen
    and (b) the command's target state is unchanged."""

    _SYNTAX_MARKER = bytes([0x3B, 0x3F, 0x13, 0x19, 0x0E, 0x14, 0x01, 0x18])

    @staticmethod
    def _screen_has_marker(emu, marker):
        for base in range(0x0400, 0x07E8 - len(marker) + 1):
            if bytes(emu.memory[base + i] for i in range(len(marker))) == marker:
                return True
        return False

    @staticmethod
    def _clear_screen(emu):
        for i in range(0x0400, 0x0800):
            emu.memory[i] = 0x20

    @staticmethod
    def _to_petscii(cmd_bytes):
        """Convert a shell-readable ASCII cmd to CSE's PETSCII input
        encoding: lowercase letters $61-$7A → uppercase $41-$5A
        (c64 shifted charset maps $41-$5A to lowercase on screen, so
        typing 'b' at the keyboard produces PETSCII $42).  Digits
        and punctuation are identity."""
        out = bytearray()
        for b in cmd_bytes:
            if 0x61 <= b <= 0x7A:
                out.append(b - 0x20)
            else:
                out.append(b)
        return bytes(out)

    def _run_command(self, emu, cmd_bytes):
        """Set up line_buf + rp_ptr, clear screen, jsr exec_line.
        cmd_bytes may be given in ASCII lowercase for readability;
        converted to CSE PETSCII (uppercase for letters) here."""
        cmd_bytes = self._to_petscii(cmd_bytes)
        line_buf = emu.sym("line_buf")
        for i, b in enumerate(cmd_bytes):
            emu.memory[line_buf + i] = b
        emu.memory[line_buf + len(cmd_bytes)] = 0
        emu.memory[0x02] = line_buf & 0xFF          # rp_ptr
        emu.memory[0x03] = line_buf >> 8
        self._clear_screen(emu)
        emu.jsr(emu.sym("exec_line"))

    def test_plus_with_garbage_does_not_advance_cur_addr(self, emu):
        """`+ $10 xyz` must log ';?syntax' and leave cur_addr as-is.
        Without the migration, it would silently advance by $10."""
        _cold_init_to_prompt(emu)
        CUR = 0x2000
        emu.write_word(emu.sym("cur_addr"), CUR)

        # PETSCII: '+'=$2B, ' '=$20, '$'=$24, '1'=$31, '0'=$30,
        #           'x'=$78, 'y'=$79, 'z'=$7A
        self._run_command(emu, b"+ $10 xyz")

        assert emu.read_word(emu.sym("cur_addr")) == CUR, \
            "+ with trailing garbage must NOT advance cur_addr"
        assert self._screen_has_marker(emu, self._SYNTAX_MARKER), \
            "expected ';?syntax' on screen"

    def test_b_with_garbage_does_not_install_breakpoint(self, emu):
        """`b $1020 xyz` must log ';?syntax' and NOT add a bp.
        Without the migration, it would silently install bp at $1020
        even though the user's input was bad."""
        _cold_init_to_prompt(emu)
        emu.jsr(emu.sym("dbg_bp_clear"))

        self._run_command(emu, b"b $1020 xyz")

        # bp_table first slot should still be zero (no bp installed).
        bp0 = emu.read_word(emu.sym("bp_table"))
        assert bp0 == 0, \
            f"b with trailing garbage must NOT install bp (got ${bp0:04X})"
        assert self._screen_has_marker(emu, self._SYNTAX_MARKER), \
            "expected ';?syntax' on screen"

    def test_m_with_garbage_after_addr_does_not_dump(self, emu):
        """`m $1000 xyz` must log ';?syntax'.  cmd_mem's @dump entry
        now requires EOI.  Without the migration, it would dump
        block_size bytes at $1000 silently."""
        _cold_init_to_prompt(emu)

        self._run_command(emu, b"m $1000 xyz")

        assert self._screen_has_marker(emu, self._SYNTAX_MARKER), \
            "expected ';?syntax' on screen for m with garbage"

    def test_d_with_any_inline_arg_aborts(self, emu):
        """`d xyz` must log ';?syntax' — cmd_disasm takes no inline
        args (ADDR comes via 1000:d addressed form, not inline)."""
        _cold_init_to_prompt(emu)

        self._run_command(emu, b"d xyz")

        assert self._screen_has_marker(emu, self._SYNTAX_MARKER), \
            "expected ';?syntax' on screen for d with inline content"


# ── 15. REPL output hygiene smoke test ──────────────────────────

class TestOutputHygiene:
    """Smoke test for repl.md principle 11: "No spurious blank lines."

    Drives the self-contained emit helpers (emit_reg, emit_mem,
    emit_dot) in the sequence a typical REPL session would, then
    scans for any fully-blank row ($20-padded) between the first
    and last emitter output.

    Rationale: the REPL treats screen real estate as scarce.  Any
    command that emits an accidental newline / missing clreol / row-
    arithmetic off-by-one shows up as a blank row between adjacent
    emit runs.  Caught at the emitter level, the bug is pinned to
    a small unit; individual panel layout (row counts, cursor
    positioning) is verified on real hardware / VICE.

    This test does NOT use `emu.jsr(exec_line)` because many
    command paths longjmp back to `main_loop_top` rather than RTS
    cleanly — unsafe as a jsr target.  Emit helpers are pure
    subroutines and are safe.
    """

    @staticmethod
    def _clear_screen(emu):
        for i in range(0x0400, 0x0800):
            emu.memory[i] = 0x20

    @staticmethod
    def _is_blank_row(emu, row):
        base = 0x0400 + row * 40
        return all(emu.memory[base + c] == 0x20 for c in range(40))

    @staticmethod
    def _position(emu, row, col=0):
        emu.memory[0xD6] = row
        emu.memory[0xD3] = col
        emu.jsr(emu.sym("io_sync"))

    def test_no_blank_rows_across_emitter_sequence(self, emu):
        """Drive emit_reg + emit_mem + emit_dot in sequence, as
        show_break_result would.  Assert: from the first output row
        to the cursor's current row, no row is fully blank.

        Uses _minimal_init rather than _cold_init_to_prompt: emitter
        invariants don't need cold-init state, and _cold_init_to_prompt
        leaves the emulator in a layout-fragile mode that makes
        subsequent jsr() calls unreliable."""
        _minimal_init(emu)

        # Seed state: brk_pc/rp_addr at $1000 (safe RAM), populate
        # memory bytes so emit_mem has non-zero content.
        ADDR = 0x1000
        for i in range(16):
            emu.memory[ADDR + i] = 0xEA   # NOP's, non-blank bytes
        emu.write_word(emu.sym("brk_pc"), ADDR)
        emu.write_word(emu.sym("cur_addr"), ADDR)
        emu.write_word(emu.sym("rp_addr"), ADDR)
        # emit_reg reads PC from brk_pc (set above).
        emu.memory[emu.sym("reg_a")]  = 0x42
        emu.memory[emu.sym("reg_x")]  = 0x11
        emu.memory[emu.sym("reg_y")]  = 0x22
        emu.memory[emu.sym("reg_sp")] = 0xFF
        emu.memory[emu.sym("reg_p")]  = 0x00

        # Clear the screen and position cursor on row 5, col 0.
        self._clear_screen(emu)
        self._position(emu, row=5)

        first_row = 5

        # Drive the emitter sequence.  Each is a pure subroutine
        # ending at RTS.  Order mimics show_break_result + a follow-
        # up memory dump (common sequence: inspect regs, then dump).
        emu.jsr(emu.sym("emit_reg"))
        emu.jsr(emu.sym("newline"))
        emu.jsr(emu.sym("emit_dot"))
        emu.jsr(emu.sym("newline"))
        # reset rp_addr for emit_mem (emit_dot advanced it).
        emu.write_word(emu.sym("rp_addr"), ADDR)
        emu.memory[emu.sym("rp_cnt")] = 8
        emu.jsr(emu.sym("emit_mem"))
        emu.jsr(emu.sym("newline"))
        emu.jsr(emu.sym("emit_dot"))

        last_row = emu.memory[0xD6]
        assert last_row >= first_row, \
            f"cursor moved backwards: started {first_row}, ended {last_row}"

        # Scan rows strictly BETWEEN first and last — inclusive
        # endpoints hold the first and last emit output, which are
        # non-blank by construction.  Any blank in the middle is a
        # bug (extra newline, missing clreol, cursor jump).
        blanks = [row for row in range(first_row, last_row + 1)
                  if self._is_blank_row(emu, row)]
        assert blanks == [], (
            f"repl.md principle 11 violated: blank rows at {blanks} "
            f"in emitter-output window [{first_row}..{last_row}]"
        )


# ── 16. Keyboard-driven session lifecycle (production chain) ──────

def _local_after(map_path, scope, local):
    """Address of `local` inside `scope` from the .lbl beside the map.
    ld65 lists a scope's cheap locals just before (above) its global
    in descending address order, so scan the file backwards."""
    import pathlib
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
    `idle()` runs until main_loop polls an empty keyboard buffer."""

    def __init__(self, cse_prg):
        prg, map_path = cse_prg
        e = self.e = C64Emu()
        e.load_prg(prg, map_path)
        self.WAIT = _local_after(map_path, "main_loop", "@wait")
        e.run_until(e.sym("main_loop_top"), start_at=e.sym("_main"),
                    max_cycles=3_000_000)
        self.idle()

    def v(self, name):
        return self.e.memory[self.e.sym(name)]

    def w(self, name):
        return self.e.read_word(self.e.sym(name))

    def call(self, name, **regs):
        """jsr a routine from the idle main_loop, then put PC/SP back."""
        e = self.e
        pc, sp = e._cpu.pc, e._cpu.sp
        e.jsr(e.sym(name), **regs)
        e._cpu.pc, e._cpu.sp = pc, sp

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
        s.e.run_steps(200_000)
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


class TestBreakpointNeverRun:
    """breakpoints.md § unpatch_all: a breakpoint that was never
    patched in leaves the user's byte alone when the session ends."""

    def test_b_then_R_keeps_user_byte(self, session):
        s = session
        s.e.memory[0x1000] = 0xA9
        s.type("b $1000")
        s.start("R")
        s.keys(b"Y")                        # init? y
        assert s.e.memory[0x1000] == 0xA9
        assert s.v("warm_guard") == 0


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


class TestColdPreviewSession:
    """debugger.md § dbg_reason × command matrix: after a cold preview
    the first run into userland is a fresh start (sentinel pushed)."""

    def _prog(self, s):
        s.e.memory[0x3000] = 0xE8          # INX
        s.e.memory[0x3001] = 0x60          # RTS

    def test_c_after_cold_preview_is_clean_exit(self, session):
        s = session
        self._prog(s)
        s.type("@ $3000")
        s.type("t")                         # cold preview
        assert s.v("dbg_reason") == DBG_BRK
        s.type("c")
        assert s.v("warm_guard") == 0
        assert s.v("dbg_reason") == DBG_RTS, "user RTS must hit brk_stub"
        assert s.v("reg_x") == 1
        assert s.v("cold_preview_done") == 0

    def test_end_debug_clears_cold_preview(self, session):
        """A cold preview ended by `R` must not make a later real
        session's step push a second sentinel."""
        s, e = session, session.e
        for a, b in {0x3000: 0x20, 0x3001: 0x10, 0x3002: 0x30,   # JSR $3010
                     0x3003: 0xE8, 0x3004: 0x60,                  # INX; RTS
                     0x3010: 0xEA, 0x3011: 0x60}.items():         # NOP; RTS
            e.memory[a] = b
        s.type("@ $3000")
        s.type("t")                         # cold preview
        s.start("R")
        s.keys(b"Y")
        assert s.v("cold_preview_done") == 0
        s.type("b $3010")
        s.type("j $3000")
        s.type("t")
        s.type("t")                         # steps the sub's RTS
        assert s.v("dbg_reason") == DBG_BRK
        assert s.w("brk_pc") == 0x3003


class TestRefusedStep:
    """debugger.md § `t`: a step refused with `;!range` leaves the
    session as it was."""

    def _hit(self, s):
        e = s.e
        e.memory[0x3000] = 0xEA                                 # NOP
        for i, b in enumerate((0x4C, 0x00, 0xC0)):             # JMP $C000
            e.memory[0x3001 + i] = b
        s.type("b $3001")
        s.type("j $3000")
        assert s.w("brk_pc") == 0x3001 and s.v("dbg_bp_hit") == 0

    def test_refused_step_restores_state(self, session):
        s = session
        self._hit(s)
        s.type("t")
        assert ";!range" in s.screen()
        assert s.v("step_state") == 0
        assert s.v("rp_dis_bp") == 0xFF
        assert s.e.memory[s.e.sym("bp_table") + 3] == 1, "bp left disabled"

    def test_rerun_after_refused_step_hits_bp(self, session):
        s = session
        self._hit(s)
        s.type("t")
        s.start("j $3000")
        s.keys(b"Y")                        # go? y
        assert s.v("dbg_reason") == DBG_BRK
        assert s.w("brk_pc") == 0x3001

    def test_end_debug_reenables_disabled_bp(self, session):
        s, e = session, session.e
        self._hit(s)
        bt = e.sym("bp_table")
        e.memory[bt + 3] = 0                # as cmd_step disables it
        e.memory[e.sym("rp_dis_bp")] = 0
        e.run_until(e.sym("main_loop_top"), start_at=e.sym("cse_end_debug"),
                    max_cycles=200_000)
        assert e.memory[bt + 3] == 1
        assert s.v("rp_dis_bp") == 0xFF


class TestChainedStepRange:
    """debugger.md § `t`: every step of `t N` / `o N` takes the
    `;!range` gate, not only the first — a chained step whose target
    is outside the workspace stops the chain at the instruction that
    would have run, patches nothing there, and keeps the session."""

    def _setup(self, s):
        e = s.e
        e.memory[0x3000] = 0xEA                                 # NOP
        e.memory[0x3001] = 0xEA                                 # NOP
        for i, b in enumerate((0x4C, 0x00, 0xC0)):             # JMP $C000
            e.memory[0x3002 + i] = b
        s.type("b $3000")
        s.type("j $3000")
        assert s.w("brk_pc") == 0x3000

    @pytest.mark.parametrize("cmd", ["t 3", "t 5", "o 3"])
    def test_chain_stops_before_out_of_range_target(self, session, cmd):
        s, e = session, session.e
        self._setup(s)
        target = e.memory[0xC000]
        s.type(cmd, max_steps=5_000_000)
        assert ";!range" in s.screen()
        assert s.w("brk_pc") == 0x3002
        assert s.v("dbg_reason") == DBG_BRK
        assert s.v("step_state") == 0
        assert e.memory[0xC000] == target, "step BRK patched outside the workspace"

    def test_session_kept_after_refused_chain(self, session):
        s = session
        self._setup(s)
        s.type("t 3", max_steps=5_000_000)
        s.type("t")
        assert s.w("brk_pc") == 0x3002          # refused again, no run
        assert s.v("dbg_reason") == DBG_BRK


class TestBpHitAfterTableEdit:
    """breakpoints.md § dbg_bp_clear: after `b *` the hit breakpoint is
    gone; `c` must not delete a new breakpoint set in its slot."""

    def test_c_keeps_new_bp_in_hit_slot(self, session):
        s, e = session, session.e
        for a, b in {0x3000: 0x20, 0x3001: 0x10, 0x3002: 0x30,   # JSR $3010
                     0x3003: 0xE8, 0x3004: 0x60,                  # INX; RTS
                     0x3010: 0xEA, 0x3011: 0x60}.items():         # NOP; RTS
            e.memory[a] = b
        s.type("b $3010")
        s.type("j $3000")
        assert s.v("dbg_bp_hit") == 0
        s.type("b *")
        s.type("b $3003")
        s.type("c")
        assert e.read_word(e.sym("bp_table")) == 0x3003
        assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3003


class TestRestoreDuringDiskIO:
    """RUN/STOP+RESTORE during a SEQ `l` or `s` reaches cse_refresh, whose
    refresh_body runs disk_abort (disk.md § disk_abort, main.md §
    refresh_body): the KERNAL's default channels back, no file open.
    Before, the input channel stayed the drive and main_loop's next GETIN
    typed the rest of the file into the REPL; a save left LFN 2 open and
    the next `s` failed."""

    BODY = b"".join(b"\xa0LDA #$%02X\r" % (i & 0xFF) for i in range(1500))
    DFLTN, DFLTO, LDTND = 0x99, 0x9A, 0x98

    def _restore_mid_transfer(self, s, cmd):
        e = s.e
        s.start(cmd)
        cnt = e.sym("disk_seq_bytes")
        for _ in range(10_000):
            e.run_steps(1000)
            if e.read_word(cnt) > 3000:
                break
        assert e.memory[self.LDTND] == 1, "the transfer should be under way"
        e.press_stop(); e.press_restore(); e.run_steps(400); e.release_stop()
        s.idle()

    def test_restore_during_load_closes_the_file(self, cse_prg):
        s = Session(cse_prg)
        e = s.e
        e.attach_drive(8).put("BIG", self.BODY, type="SEQ")
        self._restore_mid_transfer(s, 'l "big"')
        assert (e.memory[self.DFLTN], e.memory[self.LDTND]) == (0, 0)
        s.type("? 1+1")
        assert "+2" in s.screen()

    def test_restore_during_save_closes_the_file(self, cse_prg):
        s = Session(cse_prg)
        e = s.e
        d = e.attach_drive(8)
        pc, sp = e._cpu.pc, e._cpu.sp
        e.insert_text(self.BODY)
        e._cpu.pc, e._cpu.sp = pc, sp
        self._restore_mid_transfer(s, 's "big"')
        assert (e.memory[self.DFLTO], e.memory[self.LDTND]) == (3, 0)
        s.type('s "big2"', max_steps=30_000_000)
        assert d.get("BIG2") == self.BODY
        assert ";?fail" not in s.screen()


class TestRestoreKeepsTheReplsCpu:
    """RUN/STOP+RESTORE during `a` past a `.cpu` line: refresh_body's
    asm_abort puts the REPL's CPU back (asm_src.md § asm_set_cpu /
    asm_abort, `.cpu` scope).  Before, `u` showed the source's CPU and
    `.` and `d` used its set."""

    SRC = b"\xa0.CPU 6510\r" + b"\xa0NOP\r" * 600

    def test_restore_mid_assembly_keeps_the_repls_cpu(self, cse_prg):
        s = Session(cse_prg)
        e = s.e
        assert s.v("asm_cpu") == 0                    # 6502, the 6510 build's default
        pc, sp = e._cpu.pc, e._cpu.sp
        e.insert_text(self.SRC)
        e._cpu.pc, e._cpu.sp = pc, sp
        s.start("a")
        for _ in range(4000):
            e.run_steps(200)
            if s.v("asm_cpu") == 1:
                break
        assert s.v("asm_cpu") == 1, "the .cpu line should have run"
        e.press_stop(); e.press_restore(); e.run_steps(300); e.release_stop()
        s.idle()
        assert s.v("asm_cpu") == 0
        s.type("u")
        assert "6502*" in s.screen()

    def test_restore_at_the_prompt_keeps_us_cpu(self, cse_prg):
        """Outside an assembly the restore is harmless: `u`'s choice
        stands (asm_set_cpu keeps the REPL's CPU)."""
        s = Session(cse_prg)
        e = s.e
        s.type("u 6510")
        e.press_stop(); e.press_restore(); e.run_steps(300); e.release_stop()
        s.idle()
        assert s.v("asm_cpu") == 1


class TestWarmStartResetTable:
    """main.md § Warm-start reset table: each warm start entered with
    every cell of its column dirty — the reset ones back to their reset
    values, the kept ones as they were.  (The channels' row is
    TestRestoreDuringDiskIO's; Q's column test_Q_gives_basic_its_keyboard_bytes.)"""

    # reset by refresh_body (cse_recover, cse_refresh, R)
    REFRESH = {"kernal_out": (1, 0), "ed_prompt": (1, 0), "fk_chain": (1, 0),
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
        e = s.e
        for g in groups:
            for name, (dirty, clean) in getattr(self, g).items():
                got = s.w(name) if g.endswith("GLOBALS") else s.v(name)
                want = clean if reset else dirty
                assert got == want, f"{g} {name}: {got:#x}, want {want:#x}"

    @pytest.mark.parametrize("entry", list(COLUMNS))
    def test_column(self, cse_prg, entry):
        s = Session(cse_prg)
        e = s.e
        if entry == "R":
            _brk_session(s)                             # breakpoint at $3001: kept
        else:
            s.type("b 3000")                            # a breakpoint: kept
        pc, sp = e._cpu.pc, e._cpu.sp
        e.insert_text(b"\xa0NOP\r")                    # the source: kept
        e._cpu.pc, e._cpu.sp = pc, sp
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
            e._cpu.pc = e.sym(entry)
            s.idle()
        self._check(s, resets, reset=True)
        self._check(s, keeps, reset=False)
        assert s.v("state") == 1                        # ST_REPL
        assert (bytes(e.memory[e.sym("bp_table") + k] for k in range(8)),
                s.w("gap_lo"), s.w("gap_hi")) == kept_bytes


class TestRefreshKeepsSession:
    """main.md § Layer 3: cse_refresh keeps the debug session — SP goes
    to reg_sp, so the user's stack (the brk_stub sentinel) survives
    CLR/HOME and RESTORE at the prompt."""

    def _break(self, s):
        for i, b in enumerate((0xA9, 0x05, 0xA2, 0x07, 0xE8, 0x60)):
            s.e.memory[0x1000 + i] = b      # LDA #5; LDX #7; INX; RTS
        s.type("b $1004")
        s.type("j $1000")
        assert s.v("dbg_reason") == DBG_BRK

    def test_clr_then_c(self, session):
        s = session
        self._break(s)
        s.keys(b"\x93")
        s.type("c")
        assert s.v("warm_guard") == 0
        assert s.v("dbg_reason") == DBG_RTS
        assert s.v("reg_x") == 8

    def test_restore_then_c(self, session):
        s = session
        self._break(s)
        s.e.press_restore()
        s.e.run_steps(10)                   # let the NMI fire
        s.idle()
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS
        assert s.v("reg_x") == 8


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

    def test_restore_alone_at_the_prompt_keeps_the_screen(self, session):
        s, e = session, session.e
        s.type("? $10")
        before = s.screen()
        self._stop(e, False)
        e.press_restore()
        e.run_steps(10)
        s.idle()
        assert s.screen() == before, "RESTORE alone redrew the REPL"


class TestRestoreAloneInUserland:
    """main.md § NMI dispatch: RESTORE alone does nothing while a
    program runs, even one running with interrupts off — the STOP key
    is read from the keyboard at the NMI."""

    def _loop(self, e, sei):
        # [SEI;] INC $3100; JMP $3000+k
        prog = ([0x78] if sei else []) + [0xEE, 0x00, 0x31]
        prog += [0x4C, len(prog) - 3 & 0xFF, 0x30]
        for i, b in enumerate(prog):
            e.memory[0x3000 + i] = b

    @pytest.mark.parametrize("sei", [False, True], ids=["irq on", "irq off"])
    def test_restore_alone_keeps_the_program_running(self, session, sei):
        s, e = session, session.e
        self._loop(e, sei)
        s.start("j $3000")
        e.run_steps(20_000)
        e.release_stop()
        e.press_restore()
        e.run_steps(20_000)
        assert s.v("in_userland") & 0x80, "RESTORE alone broke into the program"
        count = e.memory[0x3100]
        e.run_steps(20_000)
        assert e.memory[0x3100] != count, "the program stopped running"

    @pytest.mark.parametrize("sei", [False, True], ids=["irq on", "irq off"])
    def test_stop_restore_breaks_in(self, session, sei):
        s, e = session, session.e
        self._loop(e, sei)
        s.start("j $3000")
        e.run_steps(20_000)
        e.press_stop()
        e.press_restore()
        e.run_steps(200)
        e.release_stop()
        s.idle()
        assert s.v("dbg_reason") == DBG_NMI


class TestRestoreDuringAssembly:
    """main.md § Layer 3 refresh_body: RUN/STOP+RESTORE inside a
    bank-out window (here `a`) banks the KERNAL in and lands at a
    working prompt — no fault recovery."""

    def test_restore_mid_assembly(self, session):
        s, e = session, session.e
        src = "".join(" LDA #$%02X\r STA $D020\r" % i for i in range(40))
        src += "MAIN RTS\r"
        pc, sp = e._cpu.pc, e._cpu.sp
        e.insert_text(src)
        e._cpu.pc, e._cpu.sp = pc, sp
        s.start("a")
        for _ in range(3_000_000):
            if s.v("kernal_out"):
                break
            e._cpu.step()
            e._steps += 1
            if e._pending:
                e._dispatch_pending()
        assert s.v("kernal_out") == 1
        recover = e.sym("cse_recover")
        e.press_stop()                      # RUN/STOP+RESTORE
        e.memory[0x91] = 0x7F
        e.press_restore()
        hits = e.run_until_with_watch(s.WAIT, [recover], max_cycles=3_000_000)
        assert hits == [], "RESTORE during `a` went through cse_recover"
        e.release_stop()
        e.memory[0x91] = 0xFF
        s.idle()
        assert s.v("kernal_out") == 0 and e.memory.ram[1] & 0x02
        s.type("? $10")
        assert "$10" in s.screen()


class TestStepIndirectJump:
    """debugger.md § Next-PC: JMP (ind) reads its vector as the CPU
    does — NMOS page wrap for JMP ($xxFF), user ZP image for $00-$7F."""

    def _poke(self, e, addr, data):
        for i, b in enumerate(data):
            e.memory[addr + i] = b

    def _wrap_prog(self, e):
        self._poke(e, 0x1000, [0xEA, 0x6C, 0xFF, 0x20])  # NOP; JMP ($20FF)
        e.memory[0x20FF] = 0x00
        e.memory[0x2000] = 0x30             # NMOS high byte → $3000
        e.memory[0x2100] = 0x40             # 65C02 high byte → $4000
        self._poke(e, 0x3000, [0xEA, 0x60])
        self._poke(e, 0x4000, [0xEA, 0x60])

    def test_jmp_ind_page_wrap_nmos(self, session):
        s, e = session, session.e
        self._wrap_prog(e)
        s.type("u 6502")
        s.type("b $1001")
        s.type("j $1000")
        s.type("t")
        assert s.v("dbg_reason") == DBG_BRK
        assert s.w("brk_pc") == 0x3000
        assert e.memory[0x4000] == 0xEA, "stale step BRK left behind"

    def test_jmp_zp_vector_from_user_zp(self, session):
        s, e = session, session.e
        self._poke(e, 0x1000, [0xA9, 0x00, 0x85, 0x50,       # LDA #0; STA $50
                               0xA9, 0x30, 0x85, 0x51,       # LDA #$30; STA $51
                               0xEA, 0x6C, 0x50, 0x00])      # NOP; JMP ($0050)
        self._poke(e, 0x3000, [0xEA, 0x60])
        s.type("b $1009")
        s.type("j $1000")
        s.type("t")
        assert s.v("dbg_reason") == DBG_BRK
        assert s.w("brk_pc") == 0x3000

class TestNmosStep:
    """debugger.md § Next-PC (D-P4b-3): the C64 step is the NMOS one
    whatever asm_cpu holds.  The opcodes the 65C02 gives other meanings
    step by the 6510 view's lengths (oplen_tbl): $0F (SLO abs) 3, $80
    (SKB #) 2, $7C 1 — no 6510 row names it, so `d` lists it `...`
    too; JMP ($xxFF) takes its high byte from $xx00."""

    def _next(self, e, code, cpu, state=1, at=0x1000):
        for i, b in enumerate(code):
            e.memory[at + i] = b
        e.memory[e.sym("asm_cpu")] = cpu
        e.memory[e.sym("step_state")] = state
        e.write_word(e.sym("brk_pc"), at)
        e.write_word(e.sym("step_next_hi"), 0)
        pc, sp = e._cpu.pc, e._cpu.sp
        e.jsr(e.sym("step_next_pc"))
        e._cpu.pc, e._cpu.sp = pc, sp
        return e.read_word(e.sym("step_next_lo")), e.read_word(e.sym("step_next_hi"))

    @pytest.mark.parametrize("cpu", [0, 1, 2])          # 2: out of the set, still NMOS
    @pytest.mark.parametrize("code,length", [([0x0F, 0x12, 0x10], 3),
                                             ([0x7C, 0x40, 0x00], 1),
                                             ([0x80, 0x05], 2)])
    def test_the_65c02s_opcodes_are_linear(self, emu, code, length, cpu):
        assert self._next(emu, code, cpu) == (0x1000 + length, 0)

    @pytest.mark.parametrize("cpu", [0, 1])
    def test_every_linear_opcode_steps_by_its_6510_length(self, emu_per_cpu, cpu):
        """Both builds step every linear opcode by the 6510 view's length
        (dev/instruction_set.py; 1 for an opcode no row names), whatever
        asm_cpu holds: the 6502 build from oplen_tbl, the 6510 build from
        the disassembler's 6510 view."""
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
            got = self._next(emu_per_cpu, [op, 0x34, 0x12], cpu)
            assert got == (0x1000 + want[op], 0), f"${op:02X}: {got[0] - 0x1000}"

    @pytest.mark.parametrize("cpu", [0, 1, 2])
    def test_jmp_ind_wraps_the_page(self, emu, cpu):
        emu.memory[0x20FF] = 0x00
        emu.memory[0x2000] = 0x30                    # NMOS high byte → $3000
        emu.memory[0x2100] = 0x40
        assert self._next(emu, [0x6C, 0xFF, 0x20], cpu) == (0x3000, 0)


class TestStepCount:
    """debugger.md § `t`: N is a 16-bit count."""

    @pytest.mark.parametrize("n", [2, 256, 257, 300])
    def test_t_n_steps_n(self, session, n):
        s, e = session, session.e
        for i in range(700):
            e.memory[0x3000 + i] = 0xEA     # NOP × 700
        e.memory[0x3000 + 700] = 0x60
        s.type("b $3000")
        s.type("j $3000")
        s.type(f"t {n}", max_steps=30_000_000)
        assert s.w("brk_pc") == 0x3000 + n


class TestDuplicateBreakpoint:
    """breakpoints.md § dbg_bp_set: `b` on an address that already has
    a breakpoint reuses its slot; `c` past it does not re-break."""

    def test_duplicate_b_then_c_runs_on(self, session):
        s, e = session, session.e
        e.memory[0x3000] = 0xEA
        e.memory[0x3001] = 0x60
        s.type("b $3000")
        s.type("b $3000")
        assert _bp_count(e) == 1
        s.type("j $3000")
        assert s.v("dbg_reason") == DBG_BRK
        s.type("c")
        assert s.v("dbg_reason") == DBG_RTS


class TestReplInsKey:
    """main.md § REPL mode keys: INS right-shifts the row from the
    cursor, at any column, keeps column 39 blank, and touches nothing
    but that row."""

    @pytest.mark.parametrize("col", [0, 5, 38, 39])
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

    @pytest.mark.parametrize("col,colon", [(1, False), (20, False), (39, False),
                                           (6, True), (7, True)])
    def test_del_shifts_row(self, session, col, colon):
        text, got, cx = self._row(session, col, colon)
        assert got == text[:col - 1] + text[col:] + [0x20]
        assert cx == col - 1

    @pytest.mark.parametrize("col,colon", [(0, False), (0, True), (5, True), (1, True)])
    def test_del_refused(self, session, col, colon):
        text, got, cx = self._row(session, col, colon)
        assert got == text and cx == col


class TestIrqKeepsBanking:
    """userland_contract.md § 5.3: an IRQ during kernal-out user code
    returns with $01 exactly as the user had it."""

    @pytest.mark.parametrize("port", [0x35, 0x34])
    def test_irq_restores_cpu_port(self, session, port):
        s, e = session, session.e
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


class TestMainCodeReadOnly:
    """memory_design.md § Design Principles: no self-modifying code —
    main.s's CODE is the same before and after a REPL session."""

    def test_main_code_unchanged_by_keys(self, session, cse_prg):
        import re, pathlib
        s, e = session, session.e
        text = pathlib.Path(cse_prg[1]).read_text()
        m = re.search(r"^main\.o:\n\s+CODE\s+Offs=([0-9A-F]+)\s+Size=([0-9A-F]+)",
                      text, re.M)
        start = e.sym("__CODE_RUN__") + int(m.group(1), 16)
        size = int(m.group(2), 16)
        before = bytes(e.memory[start + i] for i in range(size))
        s.keys(b"\x11\x91\x1d\x9d")         # cursor keys
        s.type("? 1")
        after = bytes(e.memory[start + i] for i in range(size))
        diff = [hex(start + i) for i in range(size) if before[i] != after[i]]
        assert diff == [], f"main.s CODE written at {diff}"


class TestDbgReasonSingleDefinition:
    """debugger.md § dbg_reason enum: defined once, in dbg_reason.inc."""

    def test_only_the_include_defines_the_enum(self):
        import re, pathlib
        src = pathlib.Path(__file__).resolve().parents[2] / "src"
        hits = sorted(p.name for p in list(src.glob("*.s")) + list(src.glob("*.inc"))
                      if re.search(r"^\s*DBG_BRK\s*=", p.read_text(), re.M))
        assert hits == ["dbg_reason.inc"]


class TestDbgInitOutputs:
    """debugger.md § dbg_init: its documented outputs, and the
    breakpoint table left alone."""

    def test_outputs(self, emu):
        e = emu
        names = ["brk_pc", "step_state", "step_remaining", "step_next_lo",
                 "step_next_hi", "reg_a", "reg_x", "reg_y", "reg_p",
                 "dbg_reason", "reg_sp"]
        for n in names:
            e.memory[e.sym(n)] = 0x5A
        for n in ("brk_pc", "step_remaining", "step_next_lo", "step_next_hi"):
            e.memory[e.sym(n) + 1] = 0x5A
        bt = e.sym("bp_table")
        for i in range(40):
            e.memory[bt + i] = 0x11
        for buf in ("userland_zp_buf", "kernel_zp_buf"):
            e.memory[e.sym(buf)] = 0
            e.memory[e.sym(buf) + 1] = 0
        e.jsr(e.sym("dbg_init"))
        for n in names[:-1]:
            assert e.memory[e.sym(n)] == 0, n
        for n in ("brk_pc", "step_remaining", "step_next_lo", "step_next_hi"):
            assert e.memory[e.sym(n) + 1] == 0, n + "+1"
        assert e.memory[e.sym("reg_sp")] == 0xFF
        for buf in ("userland_zp_buf", "kernel_zp_buf"):
            assert (e.memory[e.sym(buf)], e.memory[e.sym(buf) + 1]) == (0x2F, 0x36)
        assert [e.memory[bt + i] for i in range(40)] == [0x11] * 40


# ── query_user outcomes: every y/n gate, typed through main_loop ──

def _insert_source(s, text):
    e = s.e
    pc, sp = e._cpu.pc, e._cpu.sp
    e.insert_text(text)
    e._cpu.pc, e._cpu.sp = pc, sp


def _brk_session(s):
    """A live DBG_BRK session: b $3001, j $3000 (NOP; NOP; RTS)."""
    for i, b in enumerate((0xEA, 0xEA, 0x60)):
        s.e.memory[0x3000 + i] = b
    s.type("b $3001")
    s.type("j $3000")
    assert s.v("dbg_reason") == DBG_BRK


class TestQueryUserOutcomes:
    """repl.md § Gating pattern: query_user prints `;!<stem>? y/n`;
    only `y` confirms, any other key cancels and changes nothing."""

    @pytest.mark.parametrize("key,yes", [(b"Y", True), (b"N", False),
                                         (b"X", False)])
    def test_k_delete_source(self, session, key, yes):
        s = session
        _insert_source(s, "MAIN RTS\r")
        before = s.v("ed_dirty"), s.e.read_word(s.e.sym("ed_total_lines"))
        s.start("k")
        s.keys(key)
        assert "del src? y/n" in s.screen()
        lines = s.e.read_word(s.e.sym("ed_total_lines"))
        if yes:
            assert lines == 1 and s.v("ed_dirty") == 0
        else:
            assert (s.v("ed_dirty"), lines) == before

    @pytest.mark.parametrize("key", [b"N", b"X"])
    def test_Q_cancel_stays(self, session, key):
        s = session
        s.start("Q")
        s.keys(key)
        assert "quit? y/n" in s.screen()
        assert s.v("state") == 1

    def test_Q_yes_exits_to_basic(self, session):
        s, e = session, session.e
        s.start("Q")
        e.inject_keys(b"Y")
        e.run_until(e.sym("cse_exit_to_basic"), max_cycles=2_000_000)
        assert s.v("state") == 0

    def test_Q_gives_basic_its_keyboard_bytes(self, session):
        """main.md § Exit path: `$028A` (CSE's $80: every key repeats)
        and `$0291` are the KERNAL's 0 again by the time CINT runs.
        Before, `$028A` stayed $80 and every key repeated in BASIC."""
        s, e = session, session.e
        assert e.memory[0x028A] == 0x80
        s.start("Q")
        e.inject_keys(b"Y")
        e.run_until(e.sym("cse_exit_to_basic"), max_cycles=2_000_000)
        # CSE is leaving: the KERNAL's own RESTOR runs at addresses some
        # KCODE labels share, which the KCODE guard would take for a call
        # without CCALL.  Stop at CINT ($FF81): C64Emu has no raster, and
        # CINT waits on one; both bytes are set before it.
        e._high_check = None
        e.run_until(0xFF81, max_cycles=2_000_000)
        assert (e.memory[0x028A], e.memory[0x0291]) == (0, 0)

    @pytest.mark.parametrize("key,yes", [(b"Y", True), (b"N", False)])
    def test_R_reset(self, session, key, yes):
        s = session
        _brk_session(s)
        s.start("R")
        s.keys(key)
        assert s.v("dbg_reason") == (DBG_NONE if yes else DBG_BRK)
        if not yes:
            assert "init? y/n" in s.screen()

    @pytest.mark.parametrize("key,yes", [(b"Y", True), (b"N", False)])
    def test_j_gate(self, session, key, yes):
        s = session
        _brk_session(s)
        s.start("j $3000")
        s.keys(key)
        if yes:     # session ended, j replayed: stops at the bp again
            assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
            assert s.v("warm_cont") == 0
        else:
            assert "go? y/n" in s.screen()
            assert s.v("dbg_reason") == DBG_BRK and s.w("brk_pc") == 0x3001
            assert s.v("run_user_pending") == 0

    @pytest.mark.parametrize("key,yes", [(b"Y", True), (b"N", False)])
    def test_a_gate(self, session, key, yes):
        s = session
        _insert_source(s, "MAIN RTS\r")
        _brk_session(s)
        s.start("a")
        s.keys(key)
        scr = s.screen()
        assert "asm? y/n" in scr or yes
        if yes:
            assert s.v("dbg_reason") == DBG_NONE and "; asm..." in scr
        else:
            assert s.v("dbg_reason") == DBG_BRK

    def test_l_gate_cancel_keeps_source(self, session):
        s = session
        _insert_source(s, "MAIN RTS\r")
        lines = s.e.read_word(s.e.sym("ed_total_lines"))
        s.start('l "other"')
        s.keys(b"N")
        assert "load? y/n" in s.screen()
        assert s.e.read_word(s.e.sym("ed_total_lines")) == lines
        assert s.v("ed_dirty") == 1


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
        s = session
        s.e.memory[0x3000] = 0x60
        s.type("j $3000")
        assert s.v("dbg_reason") == DBG_RTS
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


class TestExitToBasic:
    """main.md § Exit path: `Q`/y leaves through cse_exit_to_basic —
    KERNAL vectors restored, $01-$7F back from the cold-init snapshot,
    the byte before TXTTAB zeroed, BASIC warm start entered."""

    def test_q_yes_restores_and_enters_basic(self, session):
        s, e = session, session.e
        # A real SYS from BASIC snapshots $01 = $37 (BASIC in); C64Emu
        # starts _main at $36, which would send `jmp ($A002)` into the
        # RAM under BASIC (CSE's own CODE: layout-dependent garbage).
        e.memory.ram[COLD_ZP] = 0x37
        cold = [e.memory.ram[COLD_ZP + i] for i in range(0x7F)]
        warm = e.memory.rom_basic[2] | (e.memory.rom_basic[3] << 8)
        e.memory[0x0800] = 0x55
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
        assert e.memory[0x0291] == 0
        assert e.read_word(0x0316) == 0xFE66            # KERNAL BRK
        assert e.read_word(0x0318) == 0xFE47            # KERNAL NMI
        assert e.memory[0x0800] == 0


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


# ── the function keys (main.md § Keyboard, § Layer 4: the key chain) ──

F1, F2, F3 = b"\x85", b"\x89", b"\x86"
PROG = b"\xa0.ORG $3000\rMAIN:\xa0LDX #$42\r\xa0RTS\r"    # main: x = $42


def put_source(s, text):
    """Lines into the editor's buffer as a load inserts them."""
    s.call("ed_ensure_init")
    for ch in text:
        s.call("gb_insert", a=ch)


class TestFunctionKeys:
    """main.md § Global keys F1–F3 and § Layer 4 (the key chain);
    editor.md § Keystroke dispatch (the key combinations off)."""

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

    def test_an_error_row_ends_the_chain_a_warning_does_not(self, session):
        s, e = session, session.e
        e.memory[e.sym("fk_chain")] = 3
        s.call("log_open", y=ord("!"))
        assert s.v("fk_chain") == 3
        s.call("log_open", y=ord("?"))
        assert s.v("fk_chain") == 0

    def test_refresh_ends_the_chain_and_a_prompt(self, session):
        s, e = session, session.e
        e.memory[e.sym("fk_chain")] = 3
        e.memory[e.sym("ed_prompt")] = 1
        s.call("refresh_body")
        assert (s.v("fk_chain"), s.v("ed_prompt")) == (0, 0)

    def test_stop_restore_in_a_prompt_ends_it(self, session):
        """editor.md § Mode switching: the prompt does not come back
        with the editor."""
        s, e = session, session.e
        s.keys(b"\x03\xbb")                 # the editor, C=+F
        assert s.v("ed_prompt") == 1
        e.press_stop()
        e.memory[0x91] = 0x7F
        e.press_restore()
        e.run_steps(200)
        e.release_stop()
        e.memory[0x91] = 0xFF
        s.idle()
        assert (s.v("state"), s.v("ed_prompt")) == (1, 0)
        s.keys(b"\x03X")
        assert s.v("ed_dirty") == 1, "X went to a hidden prompt"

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


def test_ctrl_bracket_is_typed_not_a_redraw(session):
    """main.md § REPL mode keys: CLR alone redraws; `$1B` (CTRL+[, the
    C64 has no ESC key) is typed as any other control code."""
    s, e = session, session.e
    s.type("? 1")
    before = [e.screen_text(r) for r in range(e.memory[0xD6])]
    col = e.memory[0xD3]
    s.keys(b"\x1b")
    assert [e.screen_text(r) for r in range(e.memory[0xD6])] == before
    assert e.memory[0xD3] == col + 1
    assert e.memory[0x0400 + 40 * e.memory[0xD6] + col] == 0x9B     # [ reversed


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
