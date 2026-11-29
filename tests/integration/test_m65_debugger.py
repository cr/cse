"""test_m65_debugger.py — the debugger on the m65 PRG (Tier I).

Owner: doc/modules/debugger.md

Contract source: [doc/testing.md § The m65 PRG on M65Emu](../../doc/testing.md#the-m65-prg-on-m65emu),
[doc/platform_layer.md § Far memory](../../doc/platform_layer.md#far-memory).

Runs the debug m65 PRG, installed by M65Emu.install_prg(), on the
newest post-boot snapshot (the real KERNAL handles every BRK, NMI and
MAP); what goes through ROM-specific KERNAL code — its BRK entry, its
NMI entry, SYSFLAGS — on each snapshot (`emu_each`).
The REPL needs P2's display bodies, so the routines are driven
directly, as main_loop and the commands would drive them; what is
rendered is P2's (testing.md, D-P1-5).

- far_user (FAR_USER's m65 body): a user address becomes the far
  address the user map shows it at — the four rows and their edges;
  A, X, Y kept.
- The workspace bound (T5): b's gate, the step gate and the
  assembler's emit gate take $2000-$BFFF (and the step gate brk_stub),
  nothing else.
- The line parser reads line_buf in bank 3 (T6): exec_line's `r`
  applies the fields it parsed (stopped before emit_reg renders).
- The user-ZP view (T7): $00/$01 are the captured CPU port, every
  other base-page address base page 0 itself, live.
- The transitions (T8): user code in bank 0 entered through
  run_user / restore_userland_state; every break comes back
  through the KERNAL's interrupt entry and the resident stub, and the
  run stops at hygiene_after_userland (the first P2 body on the way
  back), or at cse_refresh / cse_recover.
- The bank state (T9): a program's MAP (megabytes too), CPU port and
  $D030 survive a break and a resume exactly; a fresh start gets the
  run premise's.  With P2 its SYSFLAGS, with P3 the KERNAL's map
  record (0.011C-011F): CSE's map in it whenever the kernel runs, an
  NMI in a resume's kernel part included.
- The 45GS02 step (P4 T9): every row of debugger.md's m65 Next-PC
  table through step_next_pc at asm_cpu 0 (the view furthest from the
  45GS02: whatever `u` selects, the step is the 45GS02's), and `t`
  / `o` run on M65Emu landing where the CPU goes.
"""

import copy

import pytest

from m65emu import M65Emu
from m65emu.harness import CSE_BP, CSE_MAP, KMAP_REC, MAP_CSE, MAP_USER, STACK_TOP, USER_MAP, flat

DBG_RTS, DBG_BRK, DBG_NMI = 1, 2, 3      # src/dbg_reason.inc
STEP_INTO, STEP_OVER = 1, 2              # src/debugger.s
ST_REPL = 1                              # src/main.s
USER = 0x3000                            # user code, bank 0 (flat)
PREMISE_PORT = (0xFF, 0x85)              # the run premise's DDR, port
PREMISE_D030 = 0x64


_INSTALLED = {}


def _installed(prg, snapshot):
    """The PRG installed on the snapshot's machine: once per (PRG,
    snapshot), copied (testing.md § The suite's budget)."""
    key = (str(prg[0]), id(snapshot))
    if key not in _INSTALLED:
        e = M65Emu(snapshot)
        e.install_prg(*prg)
        _INSTALLED[key] = e
    return copy.deepcopy(_INSTALLED[key])


@pytest.fixture
def emu(cse_m65_prg, m65_snapshot):
    return _installed(cse_m65_prg, m65_snapshot)


@pytest.fixture
def emu_each(cse_m65_prg, m65_snapshot_each):
    """Once per ROM: for the KERNAL's BRK and NMI entries and SYSFLAGS."""
    return _installed(cse_m65_prg, m65_snapshot_each)


def petscii(text):
    out = []
    for ch in text.encode("ascii"):
        if 0x61 <= ch <= 0x7A:
            ch -= 0x20
        out.append(ch)
    return out


def bp(emu, name):
    """The flat address of a CSE base-page symbol (B = CSE_BP)."""
    return flat(0, CSE_BP << 8 | emu.sym(name))


def far_bytes(emu, name):
    a = bp(emu, name)
    return [emu.memory.read_flat(a + k) for k in range(4)]


def set_far(emu, name, offset, bank=0x77, mb=0x77):
    a = bp(emu, name)
    for k, v in enumerate([offset & 0xFF, offset >> 8, bank, mb]):
        emu.memory.write_flat(a + k, v)


def user_view_flat(emu, addr):
    """Where the user map shows `addr`: (flat address, is I/O)."""
    cpu = emu.cpu
    saved = cpu.mapl, cpu.maph
    cpu.mapl, cpu.maph = USER_MAP
    try:
        return emu.memory.flat_of(addr)
    finally:
        cpu.mapl, cpu.maph = saved


# ── far_user: the four rows (platform_layer.md § Far memory) ───────

USER_ADDRS = [0x0001, 0x1F00, 0xBFFF,                     # the port, bank 0
              0xC000,                                     # the interface ROM
              0xD000, 0xDFFF,                             # I/O
              0xE000]                                     # the KERNAL


def far_of(b):
    return b[3] << 24 | b[2] << 16 | b[1] << 8 | b[0]


def seed_premise_bank_state(emu):
    """The bank state a fresh start installs (seed_bank_state): the user
    map, the run premise's port $FF/$85 and $D030 = $64 — far_user
    translates through it (mem.md § far_user, slice 3 F2)."""
    a, x, y, z = MAP_USER
    um = emu.cell("um_map")
    for k, v in enumerate([x, a, z, y, 0, 0]):
        emu.memory[um + k] = v
    buf = emu.cell("userland_zp_buf")
    emu.memory[buf], emu.memory[buf + 1] = 0xFF, 0x85
    emu.memory[emu.cell("um_d030")] = 0x64


@pytest.mark.parametrize("addr", USER_ADDRS, ids=[f"${a:04X}" for a in USER_ADDRS])
def test_far_user_reaches_where_the_user_map_shows_the_address(emu, addr):
    seed_premise_bank_state(emu)
    set_far(emu, "rp_ptr", addr)
    emu.jsr(emu.sym("far_user"), a=0x5A, x=emu.sym("rp_ptr"), y=0xA5, b=CSE_BP)
    assert (emu.a, emu.x, emu.y) == (0x5A, emu.sym("rp_ptr"), 0xA5)
    target = far_of(far_bytes(emu, "rp_ptr"))
    view = user_view_flat(emu, addr)
    if 0xD000 <= addr < 0xE000:                    # I/O: no flat RAM behind it
        assert view is None
        assert target == 0xFFD3000 | addr & 0xFFF
    elif addr < 2:                                 # the port: the RAM beneath
        assert view is None                        # (the user-ZP view shows
        assert target == addr                      #  the captured port)
    else:
        assert target == view


def test_far_user_io_row_reaches_the_register_the_user_sees(emu):
    """$D020 through the pointer is the border colour register."""
    set_far(emu, "rp_ptr", 0xD020)
    emu.jsr(emu.sym("far_user"), x=emu.sym("rp_ptr"), b=CSE_BP)
    emu.memory[0xD020] = 0x0B                      # the CSE map shows I/O too
    assert emu.memory.read_flat(far_of(far_bytes(emu, "rp_ptr"))) == 0x0B


# ── the write guard (memory_design.md § The write guard) ──────────

# (flat address, a command may write it, a breakpoint may patch it)
GUARD = [(0x0000002, True, True), (0x0001600, True, True), (0x0001EFF, True, True),
         (0x0001F00, False, False), (0x0001FFF, False, False),     # CSE's page
         (0x0002000, True, True), (0x000C000, True, True), (0x000FF00, True, True),
         (0x000FFFF, True, True),
         (0x0010000, False, False), (0x0011FFF, False, False),     # the DOS buffers
         (0x0012000, True, True), (0x001F700, True, True), (0x001FFFF, True, True),
         (0x0020000, False, False), (0x0024000, False, False),     # banks 2-3
         (0x002D000, False, False), (0x0030000, False, False),
         (0x003D000, False, False), (0x003FFFF, False, False),
         (0x0040000, True, True), (0x005FFFF, True, True),
         (0x0120000, True, True),                                  # megabyte 1's bank 2
         (0x8000000, True, True),                                  # the Attic RAM
         (0xFF80000, True, False), (0xFFD3020, True, False)]       # colour RAM, I/O


def test_far_write_ok_and_far_bp_ok_are_the_table(emu):
    """mem.md § far_write_ok: C=1 refuses — a command's write in CSE's
    page, the DOS buffers and banks 2-3; a breakpoint's also in
    megabyte $FF.  X, Y kept."""
    for a, write, patch in GUARD:
        for entry, ok in (("far_write_ok", write), ("far_bp_ok", patch)):
            set_far(emu, "rp_ptr", a & 0xFFFF, a >> 16 & 0xFF, a >> 24)
            emu.jsr(emu.sym(entry), x=bp(emu, "rp_ptr") & 0xFF, y=0x5C, b=CSE_BP)
            assert emu.carry is (not ok), f"{entry} {a:07x}"
            assert (emu.cpu.x, emu.cpu.y) == (bp(emu, "rp_ptr") & 0xFF, 0x5C), entry


# a CPU address under the premise map (seed_premise_bank_state): may b set it?
CPU_BP = [(0x0100, True), (0x1600, True), (0x1EFF, True), (0x1F00, False),
          (0x2000, True), (0xBFFF, True),
          (0xC000, False),                      # the interface ROM: 2.C000
          (0xD020, False),                      # the I/O: FFD.3020
          (0xE000, False)]                      # the KERNAL: 3.E000


@pytest.mark.parametrize("gate", ["bp_range_check", "bp_range_check_step"])
def test_breakpoint_gates_follow_the_write_guard(emu, gate):
    seed_premise_bank_state(emu)            # the gates translate through it (F4)
    for addr, ok in CPU_BP:
        emu.jsr(emu.sym(gate), a=addr & 0xFF, x=addr >> 8, b=CSE_BP)
        assert emu.carry is (not ok), f"{gate} ${addr:04x}"


def test_step_gate_also_takes_brk_stub(emu):
    seed_premise_bank_state(emu)
    stub = emu.sym("brk_stub")
    emu.jsr(emu.sym("bp_range_check_step"), a=stub & 0xFF, x=stub >> 8, b=CSE_BP)
    assert emu.carry is False
    emu.jsr(emu.sym("bp_range_check"), a=stub & 0xFF, x=stub >> 8, b=CSE_BP)
    assert emu.carry is True


def test_emit_gate_is_the_write_guard(emu):
    """asm_src.md § _emit_byte: a byte is written where a command may
    write, else dropped with _oor set; A and X kept."""
    mem = emu.memory
    pc = emu.cell("asm_pc")
    for a, write, _ in GUARD:
        if a >= 0xFF00000:
            continue                            # I/O: a write with side effects
        mem[emu.cell("asm_pass")] = 1
        mem[emu.cell("_pc_wrap")] = 0
        mem[emu.cell("_oor")] = 0
        for k, v in enumerate([a & 0xFF, a >> 8 & 0xFF, a >> 16 & 0xFF, a >> 24]):
            mem[pc + k] = v
        before = mem.read_flat(a)
        emu.jsr(emu.sym("_emit_byte"), a=before ^ 0xA5, x=0x3C, b=CSE_BP)
        assert (mem.read_flat(a) == before ^ 0xA5) is write, f"{a:07x}"
        assert (mem[emu.cell("_oor")] != 0) is (not write), f"{a:07x}"
        assert (emu.cpu.a, emu.cpu.x) == (before ^ 0xA5, 0x3C), f"{a:07x}"


# ── the line parser in bank 3 (T6) ─────────────────────────────────

# ── the debugger's setup, as _main leaves it ──────────────────────

def ready(emu):
    """setup_interrupts, dbg_init and the globals main_loop relies on."""
    emu.jsr(emu.sym("setup_interrupts"), b=CSE_BP)
    emu.jsr(emu.sym("dbg_init"), b=CSE_BP)
    mem = emu.memory
    mem[emu.cell("state")] = ST_REPL
    mem[emu.cell("run_user_pending")] = 0
    emu.write_word(emu.cell("cur_addr"), USER)


def user_code(emu, code, at=USER):
    emu.memory.load(at, bytes(code))          # flat bank 0: the user's


def word(emu, name):
    a = emu.cell(name)
    return emu.memory[a] | emu.memory[a + 1] << 8


MODE_JUMP = 1                            # src/run_state.inc: run_user's A


def run_user(emu, entry, *, start="run_user", stop="hygiene_after_userland",
             nmi_after=None, max_cycles=300_000):
    """Enter user code at `entry` the way main_loop does (a fresh start:
    run_user with A = MODE_JUMP); run to `stop`."""
    emu.write_word(emu.cell("brk_pc"), entry)
    emu.a = MODE_JUMP
    if nmi_after is not None:
        emu.schedule_nmi(nmi_after)
    emu.run_until(emu.sym(stop), start_at=emu.sym(start), max_cycles=max_cycles)


def resume(emu, **kw):
    """`c`: SP back at the user's, the session's sentinel in place."""
    emu.cpu.sp = 0x100 | emu.memory[emu.cell("reg_sp")]
    run_user(emu, word(emu, "brk_pc"), start="restore_userland_state", **kw)


def regs(emu):
    m = emu.memory
    return {r: m[emu.cell("reg_" + r)] for r in ("a", "x", "y", "z", "b", "p", "sp")}


def run_line(emu, text, stop):
    lb = emu.sym("line_buf")
    data = petscii(text) + [0]
    for k, b in enumerate(data):
        emu.memory[lb + k] = b
    emu.run_until(emu.sym(stop), start_at=emu.sym("exec_line"), max_cycles=200_000)


def test_r_sets_z_and_b(emu):
    """m65's `r` fields z: and b: (debugger.md § `r`), parsed through
    rp_ptr from line_buf in bank 3; stopped at emit_reg (the echo is
    rendered through P2's display)."""
    run_line(emu, "r z:12 b:16 x:05", "emit_reg")
    m = emu.memory
    assert (m[emu.sym("reg_z")], m[emu.sym("reg_b")], m[emu.sym("reg_x")]) == \
        (0x12, 0x16, 0x05)


def test_r_with_a_malformed_field_changes_nothing(emu):
    m = emu.memory
    m[emu.sym("reg_z")] = 0x77
    run_line(emu, "r z:12 b:1g", "_syntax_err")
    assert (m[emu.sym("reg_z")], m[emu.sym("reg_b")]) == (0x77, 0x00)


# ── T7: the user-ZP view ───────────────────────────────────────────

def test_user_zp_view_shows_the_captured_port_and_base_page_0(emu):
    ready(emu)
    mem = emu.memory
    buf = emu.cell("userland_zp_buf")
    mem[buf], mem[buf + 1] = 0x2F, 0x34
    for k in range(2, 8):
        mem.write_flat(k, 0x40 + k)                # base page 0 itself
    emu.write_word(emu.cell("rp_addr"), 0x0000)
    emu.jsr(emu.sym("zp_stage_prep_addr"), b=CSE_BP)
    stage = emu.cell("zp_stage_buf")
    assert [mem[stage + k] for k in range(8)] == [0x2F, 0x34] + [0x40 + k for k in range(2, 8)]


def test_zp_poke_lands_the_port_in_its_image_and_the_rest_live(emu):
    ready(emu)
    mem = emu.memory
    rp2 = emu.cell("rp_ptr2")
    mem[rp2], mem[rp2 + 1] = 0x00, 0x00
    emu.jsr(emu.sym("far_user"), x=emu.sym("rp_ptr2"), b=CSE_BP)
    emu.jsr(emu.sym("zp_poke"), a=0x37, y=1, b=CSE_BP)
    emu.jsr(emu.sym("zp_poke"), a=0x99, y=2, b=CSE_BP)
    assert mem[emu.cell("userland_zp_buf") + 1] == 0x37
    assert mem.read_flat(2) == 0x99
    assert mem.read_flat(1) != 0x37                # never the RAM beneath


def test_peek_user_reads_the_port_image(emu):
    ready(emu)
    mem = emu.memory
    mem[emu.cell("userland_zp_buf") + 1] = 0x34
    rp = emu.cell("rp_ptr")
    mem[rp], mem[rp + 1] = 0x01, 0x00
    emu.jsr(emu.sym("far_user"), x=emu.sym("rp_ptr"), b=CSE_BP)
    emu.jsr(emu.sym("peek_user"), b=CSE_BP)
    assert emu.a == 0x34


# ── T8: the transitions ────────────────────────────────────────────

def at_stop_in_cse(emu):
    assert (emu.cpu.mapl, emu.cpu.maph) == CSE_MAP
    assert emu.b == CSE_BP


def test_fresh_start_and_rts_is_a_clean_exit(emu):
    ready(emu)
    user_code(emu, [0x60])                         # RTS
    run_user(emu, USER)
    at_stop_in_cse(emu)
    assert emu.memory[emu.cell("dbg_reason")] == DBG_RTS
    assert word(emu, "brk_pc") == USER             # cur_addr
    assert emu.memory[emu.cell("reg_sp")] == STACK_TOP


def test_user_brk_captures_every_register(emu_each):
    emu = emu_each
    ready(emu)
    user_code(emu, [0xA9, 0x16, 0x5B,              # LDA #$16 · TAB
                    0xA3, 0x44, 0xA0, 0x33,        # LDZ #$44 · LDY #$33
                    0xA2, 0x22, 0xA9, 0x11,        # LDX #$22 · LDA #$11
                    0x00, 0x00])                   # BRK
    run_user(emu, USER)
    at_stop_in_cse(emu)
    m = emu.memory
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert word(emu, "brk_pc") == USER + 11
    r = regs(emu)
    assert (r["a"], r["x"], r["y"], r["z"], r["b"]) == (0x11, 0x22, 0x33, 0x44, 0x16)
    assert r["sp"] == STACK_TOP - 2                # below the sentinel


def test_breakpoint_hit_restores_the_byte_and_resumes(emu):
    ready(emu)
    user_code(emu, [0xA9, 0x42, 0xEA, 0x60])       # LDA #$42 · NOP · RTS
    emu.jsr(emu.sym("dbg_bp_set"), a=(USER + 2) & 0xFF, x=(USER + 2) >> 8, b=CSE_BP)
    slot = emu.a
    run_user(emu, USER)
    m = emu.memory
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert m[emu.cell("dbg_bp_hit")] == slot
    assert word(emu, "brk_pc") == USER + 2
    assert m.read_flat(USER + 2) == 0xEA           # unpatched
    assert regs(emu)["a"] == 0x42
    emu.jsr(emu.sym("dbg_bp_del"), a=slot, b=CSE_BP)
    resume(emu)
    assert m[emu.cell("dbg_reason")] == DBG_RTS


def test_nmi_in_user_code_breaks_at_its_pc(emu_each):
    emu = emu_each
    ready(emu)
    user_code(emu, [0x4C, USER & 0xFF, USER >> 8])  # JMP *
    emu.press_stop()                               # RUN/STOP+RESTORE (main.md § NMI dispatch)
    run_user(emu, USER, nmi_after=2000)            # well past the transition
    assert emu.memory[emu.cell("dbg_reason")] == DBG_NMI
    assert word(emu, "brk_pc") == USER
    at_stop_in_cse(emu)


@pytest.mark.parametrize("kind,stop", [("nmi", "cse_refresh"), ("brk", "cse_recover")])
def test_kernel_mode_break_keeps_a_sessions_bank_state(emu, kind, stop):
    ready(emu)
    m = emu.memory
    state = [emu.cell("um_map") + k for k in range(6)] + \
        [emu.cell("userland_zp_buf"), emu.cell("userland_zp_buf") + 1, emu.cell("um_d030")]
    for k, a in enumerate(state):
        m[a] = 0x50 + k
    park = 0x1E00                                  # bank 0: kernel code here
    if kind == "nmi":
        user_code(emu, [0x4C, park & 0xFF, park >> 8], at=park)
        emu.press_stop()                           # RUN/STOP+RESTORE
        emu.schedule_nmi(5)
    else:
        user_code(emu, [0x00, 0x00], at=park)
    m[emu.cell("in_userland")] = 0
    emu.run_until(emu.sym(stop), start_at=park, max_cycles=100_000)
    assert [m[a] for a in state] == [0x50 + k for k in range(len(state))]
    at_stop_in_cse(emu)


def test_step_into_chain_runs_inside_the_handler(emu):
    ready(emu)
    #   $3000 LDX #3 · $3002 JSR $3010 · $3005 RTS ; $3010 INX · $3011 RTS
    user_code(emu, [0xA2, 0x03, 0x20, 0x10, 0x30, 0x60])
    user_code(emu, [0xE8, 0x60], at=USER + 0x10)
    m = emu.memory
    emu.write_word(emu.cell("brk_pc"), USER)
    m[emu.cell("step_state")] = STEP_INTO
    emu.jsr(emu.sym("step_next_pc"), b=CSE_BP)
    emu.jsr(emu.sym("arm_step_bp"), b=CSE_BP)
    emu.write_word(emu.cell("step_remaining"), 3)  # `t 4`: count - 1
    run_user(emu, USER)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert word(emu, "brk_pc") == USER + 5          # LDX, JSR, INX, RTS: back after the JSR
    assert regs(emu)["x"] == 4
    assert all(m.read_flat(a) == b for a, b in
               [(USER, 0xA2), (USER + 2, 0x20), (USER + 0x10, 0xE8), (USER + 0x11, 0x60)])


def test_user_pushes_survive_a_break_and_a_resume(emu):
    ready(emu)
    #   LDA #$5A · PHA · LDA #$A5 · PHA · BRK · PLA · STA $3100 · PLA · STA $3101 · RTS
    user_code(emu, [0xA9, 0x5A, 0x48, 0xA9, 0xA5, 0x48, 0x00, 0x00,
                    0x68, 0x8D, 0x00, 0x31, 0x68, 0x8D, 0x01, 0x31, 0x60])
    run_user(emu, USER)
    assert regs(emu)["sp"] == STACK_TOP - 4         # sentinel, two pushes
    emu.write_word(emu.cell("brk_pc"), USER + 8)   # past BRK + signature
    resume(emu)
    m = emu.memory
    assert m[emu.cell("dbg_reason")] == DBG_RTS
    assert (m.read_flat(0x3100), m.read_flat(0x3101)) == (0xA5, 0x5A)


def test_base_page_0_is_untouched_by_a_break(emu):
    ready(emu)
    m = emu.memory
    m.load(0, bytes((k * 37 + 11) & 0xFF for k in range(0x100)))
    # a fresh start writes the premise's SYSFLAGS ($00) through the
    # KERNAL, into its own cell here: the program's state, not a
    # clobber — so the snapshot is taken with it already $00
    emu.jsr(0xFF47, b=0, a=0x00, carry=False)
    emu.cpu.b = CSE_BP                             # kernel code runs with its own
    pattern = bytes(m.read_flat(k) for k in range(0x100))
    user_code(emu, [0x00, 0x00])
    run_user(emu, USER)
    assert bytes(m.read_flat(k) for k in range(0x100)) == pattern


# ── T9: the bank state ─────────────────────────────────────────────

CODE = 0x1800        # the program's own code in block 0, never mapped


def program(*, mapl=None, mb_lo=0, port=None, d030=None):
    """Bank as asked, BRK, then store what it reads back at $1700-$1707:
    the port (DDR, value), $D030, and $4000 as its map shows it."""
    c = []
    if mapl is not None:
        c += [0xA9, mb_lo, 0xA2, 0x0F, 0xA0, 0x00, 0xA3, 0x0F, 0x5C,   # megabytes
              0xA9, mapl & 0xFF, 0xA2, mapl >> 8, 0xA0, 0x00, 0xA3, 0x83, 0x5C, 0xEA]
    if d030 is not None:
        c += [0xA9, d030, 0x8D, 0x30, 0xD0]
    if port is not None:
        c += [0xA9, port, 0x85, 0x01]
    c += [0x00, 0x00]                                                    # BRK
    c += [0xA5, 0x00, 0x8D, 0x00, 0x17, 0xA5, 0x01, 0x8D, 0x01, 0x17]
    if port is not None:
        c += [0xA9, 0x35, 0x85, 0x01]                                    # I/O back in
    c += [0xAD, 0x30, 0xD0, 0x8D, 0x02, 0x17,
          0xAD, 0x00, 0x40, 0x8D, 0x03, 0x17, 0x60]
    return c


BANKINGS = {                                            # the MB corner; map, port, $D030
    "attic megabyte": dict(mapl=0x4400, mb_lo=0x80),    # block 2 -> 804.4000
    "all three": dict(mapl=0x4400, port=0x34, d030=0x00),
}


@pytest.mark.parametrize("name", BANKINGS)
def test_a_programs_bank_state_survives_a_break(emu, name):
    ready(emu)
    m = emu.memory
    b = BANKINGS[name]
    user_code(emu, program(**b), at=CODE)
    window = (b.get("mb_lo", 0) << 20) + 0x44000 if "mapl" in b else 0x4000
    m.write_flat(window, 0xC7)
    m.write_flat(0x4000, 0x3B)
    run_user(emu, CODE)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    at_stop_in_cse(emu)
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)
    resume(emu)
    assert m[emu.cell("dbg_reason")] == DBG_RTS
    got = [m.read_flat(0x1700 + k) for k in range(4)]
    assert got[0:2] == [0xFF, b.get("port", PREMISE_PORT[1])]
    assert got[2] == b.get("d030", PREMISE_D030)
    assert got[3] == (0xC7 if "mapl" in b else 0x3B)


def test_a_fresh_start_takes_the_run_premises_bank_state(emu):
    ready(emu)
    m = emu.memory
    b = BANKINGS["all three"]
    user_code(emu, program(**b), at=CODE)
    run_user(emu, CODE)                            # breaks with the program's state
    user_code(emu, [0xA5, 0x01, 0x8D, 0x00, 0x17, 0xAD, 0x30, 0xD0, 0x8D, 0x01, 0x17,
                    0x00, 0x00])
    emu.cpu.sp = 0x100 | STACK_TOP
    run_user(emu, USER)                            # `j`: a fresh start
    assert (m.read_flat(0x1700), m.read_flat(0x1701)) == (PREMISE_PORT[1], PREMISE_D030)
    assert (emu.memory[emu.cell("um_map") + 0], emu.memory[emu.cell("um_map") + 2]) == \
        (USER_MAP[0] >> 8, USER_MAP[1] >> 8)


def _broken_program(cse_m65_prg, m65_snapshot):
    """A machine with the "all three" program stopped at its BRK, set up
    for `c` (SP at the user's, brk_pc past the BRK); the sweeps copy it
    for each step."""
    emu = _installed(cse_m65_prg, m65_snapshot)
    ready(emu)
    emu.memory.write_flat(0x44000, 0xC7)
    user_code(emu, program(**BANKINGS["all three"]), at=CODE)
    run_user(emu, CODE, stop="main_loop_top")          # the break complete: the
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)   # transition's flag cleared
    emu.cpu.sp = 0x100 | emu.memory[emu.cell("reg_sp")]
    return emu


def _transition_steps(emu):
    """The steps from restore_userland_state to the program's first
    instruction, and the first of them that runs with in_userland set
    (PLAT_TO_USER's first instruction)."""
    flag, target = emu.cell("in_userland"), word(emu, "brk_pc")
    emu.pc = emu.sym("restore_userland_state")
    first, k = None, 0
    while not (emu.pc == target and (emu.cpu.mapl, emu.cpu.maph) != CSE_MAP):
        if first is None and emu.memory[flag] & 0x80:
            first = k
        emu.cpu.step()
        k += 1
    return first, k


def test_an_nmi_anywhere_in_the_transition_is_resumable(cse_m65_prg, m65_snapshot):
    """Principle 7: an NMI at each instruction of the kernel -> user
    transition, from PLAT_TO_USER to stub_user's RTI, breaks; `c` then
    runs the program on as if nothing happened (platform_layer.md
    § User transitions)."""
    broken = _broken_program(cse_m65_prg, m65_snapshot)
    first, last = _transition_steps(copy.deepcopy(broken))
    assert first is not None and last - first > 20
    for k in range(first, last + 1):
        emu = copy.deepcopy(broken)
        m = emu.memory
        emu.schedule_nmi(k)
        emu.run_until(emu.sym("hygiene_after_userland"),
                      start_at=emu.sym("restore_userland_state"), max_cycles=300_000)
        if m[emu.cell("dbg_reason")] == DBG_NMI:
            resume(emu)                            # `c` after the NMI break
        assert m[emu.cell("dbg_reason")] == DBG_RTS, f"NMI at step {k}"
        got = [m.read_flat(0x1700 + i) for i in range(4)]
        assert got == [0xFF, 0x34, 0x00, 0xC7], f"NMI at step {k}: {got}"


def test_an_nmi_in_the_resumes_first_steps_is_ignored(cse_m65_prg, m65_snapshot):
    """userland_contract.md § 1: a resume is a transition from its first
    step — patch_all, the program's SYSFLAGS — to PLAT_TO_USER's hold;
    an NMI there is ignored as RESTORE alone is, and the run goes on.
    The escape (the Maintenance pass, 2026-11-29): in_userland was 0
    there on m65, the NMI took cse_refresh with the breakpoints patched,
    and `b -N` then lost the program's byte.  Strided: every 7th step,
    the first three and the last three."""
    broken = _broken_program(cse_m65_prg, m65_snapshot)
    first, _ = _transition_steps(copy.deepcopy(broken))
    flag = _steps_to_the_flag(copy.deepcopy(broken))
    assert first is not None and first - flag > 10
    steps = sorted(set(range(flag, first, 7)) | {flag, flag + 1, first - 2, first - 1})
    for k in steps:
        emu = copy.deepcopy(broken)
        m = emu.memory
        emu.press_stop()                           # RUN/STOP+RESTORE
        emu.schedule_nmi(k)
        try:
            seen = emu.run_until_with_watch(
                emu.sym("hygiene_after_userland"), [emu.sym("cse_refresh")],
                start_at=emu.sym("restore_userland_state"), max_cycles=60_000)
        except TimeoutError:
            seen = True                            # at the prompt, never back
        assert not seen, f"NMI at step {k}: the kernel path, the breakpoints patched"
        emu.release_stop()
        if m[emu.cell("dbg_reason")] == DBG_NMI:   # held off to the program's first
            resume(emu)                            #   instruction: a break, then `c`
        assert m[emu.cell("dbg_reason")] == DBG_RTS, f"NMI at step {k}"
        got = [m.read_flat(0x1700 + i) for i in range(4)]
        assert got == [0xFF, 0x34, 0x00, 0xC7], f"NMI at step {k}: {got}"


def _entry_steps(emu):
    """The steps from the program's BRK to handler_finalize's clear of
    in_userland, less the stub's capture before its first MAP (the
    documented limit, userland_contract.md § 5.4): the KERNAL's entry,
    the held stretch and the transition's tail.  Strided every 9th plus
    the hold's first and last 20 and the tail's last 12."""
    c = copy.deepcopy(emu)
    end, stub = c.sym("handler_finalize") + 8, c.sym("stub_nmi")   # to the flag's clear (its `sta`)
    k, held, steps = 0, [], []
    while c.pc != end:
        in_stub = stub <= c.pc < 0x2000
        if not (in_stub and not c.cpu.map_latch):
            steps.append(k + 1)
        if c.cpu.map_latch:
            held.append(k + 1)
        c.cpu.step()
        k += 1
    pick = set(steps[::9]) | set(held[:20]) | set(held[-20:]) | set(steps[-12:])
    return sorted(pick)


def test_an_nmi_anywhere_in_the_break_entry_is_resumable(cse_m65_prg, m65_snapshot):
    """platform_layer.md § User transitions, *The entry hold*: RUN/STOP+
    RESTORE at a step of the break entry is taken before the stub (a
    nested break, resumed into the program's BRK), held to the EOM and
    then ignored (the transition's $40), or ignored in the tail; after
    `c` the program finds its port, map and $D030 intact and runs to its
    end.  The stub's capture before its MAP is the documented limit."""
    base = _installed(cse_m65_prg, m65_snapshot)
    ready(base)
    base.memory.write_flat(0x44000, 0xC7)
    user_code(base, program(**BANKINGS["all three"]), at=CODE)
    base.write_word(base.cell("brk_pc"), CODE)
    base.pc, base.a = base.sym("run_user"), MODE_JUMP
    end = CODE + len(program(**BANKINGS["all three"]))
    while not (CODE <= base.pc < end and base.memory.read_flat(base.pc) == 0x00):
        base.cpu.step()                                 # at the program's BRK
    brk = base.pc
    for k in _entry_steps(base):
        emu = copy.deepcopy(base)
        m = emu.memory
        emu.press_stop()
        emu.schedule_nmi(k)
        try:
            emu.run_until(emu.sym("main_loop_top"), max_cycles=8_000)   # the break complete
            if m[emu.cell("dbg_reason")] == DBG_NMI:    # nested in the KERNAL's entry
                emu.release_stop()
                emu.cpu.sp = 0x100 | m[emu.cell("reg_sp")]
                run_user(emu, word(emu, "brk_pc"), start="restore_userland_state",
                         stop="main_loop_top", max_cycles=8_000)
            emu.release_stop()
            assert m[emu.cell("dbg_reason")] == DBG_BRK, f"NMI at step {k}: {emu.cpu}"
            emu.write_word(emu.cell("brk_pc"), brk + 2)
            emu.cpu.sp = 0x100 | m[emu.cell("reg_sp")]
            resume(emu, max_cycles=5_000)
        except TimeoutError:
            raise AssertionError(f"NMI at step {k}: CSE hung at {emu.cpu}") from None
        assert m[emu.cell("dbg_reason")] == DBG_RTS, f"NMI at step {k}: {emu.cpu}"
        got = [m.read_flat(0x1700 + i) for i in range(4)]
        assert got == [0xFF, 0x34, 0x00, 0xC7], f"NMI at step {k}: {got}"


def test_a_programs_nmi_handler_is_not_reached_during_a_break(emu):
    """userland_contract.md § 5.4: a program's own INMI handler is reached
    only while the program runs.  It chains to the stub; RESTORE alone at
    each step of the break entry runs it under the program's map (before
    the stub's MAP) or not at all (held to the swap)."""
    ready(emu)
    m = emu.memory
    old = m.read_flat(0x0318) | m.read_flat(0x0319) << 8
    user_code(emu, [0x6C, 0x00, 0x32], at=HANDLER)                 # JMP ($3200)
    user_code(emu, [old & 0xFF, old >> 8], at=0x3200)
    #   SEI · INMI := HANDLER · BRK · RTS
    user_code(emu, [0x78, 0xA9, HANDLER & 0xFF, 0x8D, 0x18, 0x03, 0xA9, HANDLER >> 8,
                    0x8D, 0x19, 0x03, 0x00, 0x42, 0x60], at=CODE)
    emu.write_word(emu.cell("brk_pc"), CODE)
    emu.pc, emu.a = emu.sym("run_user"), MODE_JUMP
    while emu.pc != CODE + 11:
        emu.cpu.step()
    ref, k = copy.deepcopy(emu), 0
    while m2 := True:
        ref.cpu.step()
        k += 1
        if ref.memory.read_flat(0x0318) | ref.memory.read_flat(0x0319) << 8 != HANDLER:
            break
    for s in range(1, k + 1, 3):
        c = copy.deepcopy(emu)
        c.schedule_nmi(s)
        try:
            c.run_until(c.sym("hygiene_after_userland"), max_cycles=5_000)
        except TimeoutError:
            raise AssertionError(f"RESTORE at step {s}: CSE lost at {c.cpu}") from None
        assert c.memory[c.cell("dbg_reason")] == DBG_BRK, f"RESTORE at step {s}: {c.cpu}"


# ── T6 (P2): the program's SYSFLAGS travel with its bank state ─────

SYSFLAGS = 0xFF47


def test_a_programs_sysflags_survive_a_break(emu_each):
    """The program sets SYSFLAGS $50 (No Scroll locked, GO64 locked),
    breaks, CSE runs with its own bits (raw F-keys, Mega+Shift
    locked), and after `c` the program reads its $50 back."""
    emu = emu_each
    ready(emu)
    m = emu.memory
    #   LDA #$50 · CLC · JSR SYSFLAGS · BRK · SEC · JSR SYSFLAGS · STA $1700 · RTS
    user_code(emu, [0xA9, 0x50, 0x18, 0x20, 0x47, 0xFF, 0x00, 0x00,
                    0x38, 0x20, 0x47, 0xFF, 0x8D, 0x00, 0x17, 0x60], at=CODE)
    run_user(emu, CODE)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert m[emu.cell("um_sysflags")] == 0x50
    emu.jsr(emu.sym("hygiene_after_userland"), b=CSE_BP)
    emu.jsr(SYSFLAGS, b=0, carry=True)
    assert emu.a & 0xA0 == 0xA0                    # CSE's, while it reads keys
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)
    resume(emu)
    assert m[emu.cell("dbg_reason")] == DBG_RTS
    assert m.read_flat(0x1700) == 0x50


def test_a_kernel_nmi_gives_cse_its_own_sysflags(session):
    """main.md § refresh_body: a kernel NMI after _rtu_body wrote the
    program's SYSFLAGS (before PLAT_TO_USER's hold) refreshes with
    CSE's: raw F-keys, Mega+Shift locked."""
    s, e = session, session.e
    pc, sp = e.cpu.pc, e.cpu.sp
    e.jsr(SYSFLAGS, b=0, a=0x00, carry=False)      # the program's, written
    e.cpu.b, e.cpu.pc, e.cpu.sp = CSE_BP, pc, sp
    e.press_stop()                                 # RUN/STOP+RESTORE
    e.press_restore()
    e.run_steps(2000)
    e.release_stop()
    s.idle()
    e.jsr(SYSFLAGS, b=0, carry=True)
    assert e.a & 0xA0 == 0xA0


def test_a_fresh_start_gets_the_premises_sysflags(emu):
    ready(emu)
    emu.jsr(SYSFLAGS, b=0, a=0xF0, carry=False)    # whatever CSE had
    emu.cpu.b = CSE_BP
    #   SEC · JSR SYSFLAGS · STA $1700 · RTS
    user_code(emu, [0x38, 0x20, 0x47, 0xFF, 0x8D, 0x00, 0x17, 0x60], at=CODE)
    run_user(emu, CODE)
    assert emu.memory.read_flat(0x1700) == 0x00


# ── D-P3-8: the KERNAL's map record travels with the bank state ───



def kmap(emu):
    return [emu.memory.read_flat(KMAP_REC + k) for k in range(4)]


def copy_kmap_to_1700():
    """User code: the record's four bytes to $1700-$1703."""
    code = []
    for k in range(4):
        code += [0xAD, (KMAP_REC + k) & 0xFF, (KMAP_REC + k) >> 8, 0x8D, k, 0x17]
    return code


def test_the_cold_start_records_the_cse_map(cse_m65_prg, m65_snapshot):
    """_main writes the CSE map into the KERNAL's record, so a KERNAL
    far call (CBDOS) returns to CSE's map."""
    from test_m65_repl import M65Session
    s = M65Session(cse_m65_prg, m65_snapshot)
    assert kmap(s.e) == list(MAP_CSE)


def test_a_programs_map_record_survives_a_break(emu):
    """The program writes its own record, breaks: CSE's map is in the
    record while CSE runs, and after `c` the program reads its own."""
    ready(emu)
    m = emu.memory
    store = []
    for k, v in enumerate((0x11, 0x22, 0x33, 0x44)):
        store += [0xA9, v, 0x8D, (KMAP_REC + k) & 0xFF, (KMAP_REC + k) >> 8]
    user_code(emu, store + [0x00, 0x00] + copy_kmap_to_1700() + [0x60], at=CODE)
    run_user(emu, CODE)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert [m[emu.cell("um_kmap") + k] for k in range(4)] == [0x11, 0x22, 0x33, 0x44]
    assert kmap(emu) == list(MAP_CSE)
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)
    resume(emu)
    assert m[emu.cell("dbg_reason")] == DBG_RTS
    assert [m.read_flat(0x1700 + k) for k in range(4)] == [0x11, 0x22, 0x33, 0x44]


def test_a_fresh_start_gets_the_user_map_record(emu):
    ready(emu)
    for k, v in enumerate(MAP_CSE):
        emu.memory.write_flat(KMAP_REC + k, v)      # as CSE leaves it
    user_code(emu, copy_kmap_to_1700() + [0x60], at=CODE)
    run_user(emu, CODE)
    assert [emu.memory.read_flat(0x1700 + k) for k in range(4)] == list(MAP_USER)


def _steps_to_the_flag(emu):
    """The steps from restore_userland_state to _rtu_body's transition
    flag (an NMI from there on is ignored, then held, then taken in
    userland: userland_contract.md § 1)."""
    emu.pc = emu.sym("restore_userland_state")
    flag, k = emu.cell("in_userland"), 0
    while emu.memory[flag] != 0x40:                  # IU_TRANSIT
        emu.cpu.step()
        k += 1
    return k


def test_the_kernel_keeps_the_cse_map_record_through_an_nmi(cse_m65_prg, m65_snapshot):
    """An NMI at each instruction of a resume before its transition flag
    — the resume has changed nothing yet — reaches cse_refresh with the
    CSE map in the KERNAL's map record (nothing on the refresh path
    writes it), so a CBDOS call from the REPL still returns to CSE.
    From the flag on the NMI is ignored (the next test)."""
    broken = _broken_program(cse_m65_prg, m65_snapshot)
    for k in range(_steps_to_the_flag(copy.deepcopy(broken))):
        emu = copy.deepcopy(broken)
        emu.press_stop()                           # RUN/STOP+RESTORE
        emu.schedule_nmi(k)
        emu.run_until(emu.sym("cse_refresh"),
                      start_at=emu.sym("restore_userland_state"), max_cycles=300_000)
        assert kmap(emu) == list(MAP_CSE), f"NMI at step {k}"


# ── P4 T9: the 45GS02 step (debugger.md § Next-PC, On m65; D-P4-3) ──
#
# step_next_pc follows the CPU that runs the program — always a 45GS02
# — whatever `u` selects: each row at asm_cpu 0 (6502), the view
# furthest from the 45GS02.

def next_pc(emu, code, *, state=STEP_INTO, cpu=0, x=0, sp=None):
    m = emu.memory
    user_code(emu, code)
    emu.write_word(emu.cell("brk_pc"), USER)
    m[emu.cell("step_state")] = state
    m[emu.cell("asm_cpu")] = cpu
    m[emu.cell("reg_x")] = x
    if sp is not None:
        m[emu.cell("reg_sp")] = sp
    emu.jsr(emu.sym("step_next_pc"), b=CSE_BP)
    return word(emu, "step_next_lo"), word(emu, "step_next_hi")


A = USER
ROWS = [  # (name, code, STEP_INTO result, STEP_OVER result)
    ("ldq ($12),z",    [0x42, 0x42, 0xB2, 0x12],       (A + 4, 0), (A + 4, 0)),
    ("lda [$12],z",    [0xEA, 0xB2, 0x12],             (A + 3, 0), (A + 3, 0)),
    ("ldq [$12],z",    [0x42, 0x42, 0xEA, 0xB2, 0x12], (A + 5, 0), (A + 5, 0)),
    ("neg; lda #1",    [0x42, 0xA9, 0x01],             (A + 1, 0), (A + 1, 0)),
    ("phw #$1234",     [0xF4, 0x34, 0x12],             (A + 3, 0), (A + 3, 0)),
    ("lda ($12,sp),y", [0xE2, 0x12],                   (A + 2, 0), (A + 2, 0)),
    ("bne16",          [0xD3, 0x00, 0x10],             (A + 3, A + 2 + 0x1000), (A + 3, 0)),
    ("bne",            [0xD0, 0x05],                   (A + 7, A + 2), (A + 2, 0)),
    ("bra",            [0x80, 0x05],                   (A + 7, 0), (A + 7, 0)),
    ("bra16",          [0x83, 0x00, 0x10],             (A + 2 + 0x1000, 0), (A + 2 + 0x1000, 0)),
    ("bsr",            [0x63, 0x00, 0x10],             (A + 2 + 0x1000, 0), (A + 3, 0)),
    ("bbr3",           [0x3F, 0x12, 0x05],             (A + 3, A + 8), (A + 3, 0)),
]


@pytest.mark.parametrize("name,code,into,over", ROWS, ids=[r[0] for r in ROWS])
def test_the_45gs02_step_rows(emu, name, code, into, over):
    ready(emu)
    assert next_pc(emu, code) == into
    assert next_pc(emu, code, state=STEP_OVER) == over


def test_jsr_indirect_follows_its_vector(emu):
    ready(emu)
    emu.memory.load(0x1234, bytes([0x00, 0x40]))
    assert next_pc(emu, [0x22, 0x34, 0x12]) == (0x4000, 0)           # jsr ($1234)
    assert next_pc(emu, [0x23, 0x30, 0x12], x=4) == (0x4000, 0)      # jsr ($1230,x)
    assert next_pc(emu, [0x22, 0x34, 0x12], state=STEP_OVER) == (A + 3, 0)


def test_jmp_indirect_does_not_wrap(emu):
    ready(emu)
    emu.memory.load(0x12FF, bytes([0x00, 0x40]))
    emu.memory.load(0x1200, bytes([0x50]))
    assert next_pc(emu, [0x6C, 0xFF, 0x12]) == (0x4000, 0)


@pytest.mark.parametrize("op", [0x60, 0x62])                                    # rts, rtn #n
def test_rtn_returns_as_rts(emu, op):
    ready(emu)
    emu.memory.load(0x0181, bytes([0x34, 0x12]))    # at SP + 1, + 2 (below jsr()'s frame)
    assert next_pc(emu, [op, 0x02], sp=0x80) == (0x1235, 0)


def test_jsr_indirect_into_rom_is_stepped_over(emu):
    """As JSR and BSR: a vector at or above the ROM boundary ($C000 on
    m65) is stepped over even under `t`."""
    ready(emu)
    emu.memory.load(0x1234, bytes([0x23, 0xC1]))
    assert next_pc(emu, [0x22, 0x34, 0x12]) == (A + 3, 0)           # jsr ($1234)
    assert next_pc(emu, [0x23, 0x30, 0x12], x=4) == (A + 3, 0)      # jsr ($1230,x)


def test_t_runs_a_q_instruction_and_a_far_branch(emu):
    """`t` on M65Emu lands where the CPU goes: past a 4-byte Q load, then
    a 16-bit branch taken."""
    ready(emu)
    #   $3000 LDQ ($12),Z (1 2 3 4: Z clear) · $3004 BNE16 $4000 — the
    #   offset counts from the last byte, $3006: $4000 - $3006 = $0FFA
    code = [0x42, 0x42, 0xB2, 0x12, 0xD3, 0xFA, 0x0F]
    user_code(emu, code)
    user_code(emu, [0x60], at=0x4000)
    m = emu.memory
    emu.memory.load(0x12, bytes([0x00, 0x50]))                 # pointer → $5000: four non-zero bytes
    emu.memory.load(0x5000, bytes([1, 2, 3, 4]))
    emu.write_word(emu.cell("brk_pc"), USER)
    m[emu.cell("step_state")] = STEP_INTO
    emu.jsr(emu.sym("step_next_pc"), b=CSE_BP)
    emu.jsr(emu.sym("arm_step_bp"), b=CSE_BP)
    emu.write_word(emu.cell("step_remaining"), 1)              # `t 2`
    run_user(emu, USER)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert word(emu, "brk_pc") == 0x4000                       # taken
    assert [m.read_flat(USER + k) for k in range(7)] == code   # no step BRK left


def test_o_runs_over_a_bsr(emu):
    """`o` on M65Emu: BSR's subroutine runs at full speed, the step stops
    after the 3-byte BSR."""
    ready(emu)
    m = emu.memory
    user_code(emu, [0x63, 0x0E, 0x00, 0xEA, 0x60])    # $3000 BSR $3010 · NOP · RTS
    user_code(emu, [0xC8, 0x60], at=0x3010)           # $3010 INY · RTS
    m[emu.cell("reg_y")] = 0
    emu.write_word(emu.cell("brk_pc"), USER)
    m[emu.cell("step_state")] = STEP_OVER
    emu.jsr(emu.sym("step_next_pc"), b=CSE_BP)
    emu.jsr(emu.sym("arm_step_bp"), b=CSE_BP)
    run_user(emu, USER)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert word(emu, "brk_pc") == USER + 3
    assert m[emu.cell("reg_y")] == 1


# ── Phase S: the machine state across a break ───────────────────────
# (userland_contract.md § 2 On m65; what M65Emu cannot show is Tier X:
# tests/emulator/test_m65_break.py, `machine`)

UM_FILL = [0xA2, 0x05, 0xA9, 0xEE, 0x9D, 0x00, 0x1F, 0xCA, 0x10, 0xFA]   # um_map := $EE


@pytest.mark.parametrize("keys", [(0x00,), (0xA5, 0x96)], ids=["vic-ii", "vic-iii"])
def test_a_program_in_the_vic_ii_personality_breaks_into_cse(emu, keys):
    """mem.md § stub_brk / stub_nmi: the stub knocks the I/O back to the
    VIC-IV personality before its Hypervisor trap, which only the MEGA65
    personality takes — um_map is the program's map, not what it held
    (the program fills it with $EE); the break reaches the prompt and
    `c` the program's end."""
    from m65emu.memory import VIC4
    ready(emu)
    m = emu.memory
    #   um_map := $EE · STA $D02F with each key (the VIC-II or VIC-III
    #   personality) · BRK · RTS
    code = UM_FILL + [b for k in keys for b in (0xA9, k, 0x8D, 0x2F, 0xD0)]
    user_code(emu, code + [0x00, 0x42, 0x60], at=CODE)
    run_user(emu, CODE, stop="main_loop_top")
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert m.io_mode == VIC4
    a, x, y, z = MAP_USER
    assert [m[emu.cell("um_map") + k] for k in range(6)] == [x, a, z, y, 0, 0]
    assert m[emu.cell("um_d030")] == PREMISE_D030
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)
    resume(emu, stop="main_loop_top")
    assert m[emu.cell("dbg_reason")] == DBG_RTS


HANDLER = 0x3100                     # a program's IRQ / NMI handler, in its region


def vec(emu, k):
    """The live vector at VEC_TABLE + k (0 IIRQ, 4 INMI)."""
    return emu.memory[0x0314 + k] | emu.memory[0x0315 + k] << 8


def test_a_programs_irq_and_nmi_vectors_are_swapped_out_while_cse_runs(emu):
    """userland_contract.md § 5.4: at a break IIRQ and INMI are the cold
    start's (the table it read, vec_buf: the KERNAL's IRQ handler, the
    stub's NMI entry), the program's are its copy (um_vec) and come back
    with `c`; a fresh start gives the cold start's."""
    ready(emu)
    m = emu.memory
    cse = [word(emu, "vec_buf"), m[emu.cell("vec_buf") + 4] | m[emu.cell("vec_buf") + 5] << 8]
    copy_out = [0xAD, 0x14, 0x03, 0x8D, 0x00, 0x17, 0xAD, 0x15, 0x03, 0x8D, 0x01, 0x17,
                0xAD, 0x18, 0x03, 0x8D, 0x02, 0x17, 0xAD, 0x19, 0x03, 0x8D, 0x03, 0x17, 0x60]
    #   SEI · IIRQ := INMI := HANDLER · BRK · copy IIRQ, INMI to $1700 · RTS
    user_code(emu, [0x78, 0xA9, HANDLER & 0xFF, 0x8D, 0x14, 0x03, 0x8D, 0x18, 0x03,
                    0xA9, HANDLER >> 8, 0x8D, 0x15, 0x03, 0x8D, 0x19, 0x03,
                    0x00, 0x42] + copy_out, at=CODE)
    run_user(emu, CODE)
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    assert [vec(emu, 0), vec(emu, 4)] == cse and HANDLER not in cse
    um = emu.cell("um_vec")
    assert m[um + 4] | m[um + 5] << 8 == HANDLER
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)
    resume(emu)
    assert m[emu.cell("dbg_reason")] == DBG_RTS
    got = [m.read_flat(0x1700 + k) | m.read_flat(0x1701 + k) << 8 for k in (0, 2)]
    assert got == [HANDLER, HANDLER]
    assert [vec(emu, 0), vec(emu, 4)] == cse       # the exit's break swapped them
    user_code(emu, copy_out, at=CODE)               # a fresh start
    emu.cpu.sp = 0x100 | STACK_TOP
    run_user(emu, CODE)
    got = [m.read_flat(0x1700 + k) | m.read_flat(0x1701 + k) << 8 for k in (0, 2)]
    assert got == cse


SELECTION = (0xD020, 0xD021, 0xD070)    # border, background, palette banks


def test_a_programs_display_selection_survives_a_break(emu):
    """userland_contract.md § 2 On m65: border, background and $D070 are
    captured with the bank state; CSE shows its theme and bank 3
    meanwhile; `c` gives the program its own back; a fresh start gets
    what the screen shows (the theme, $FF)."""
    ready(emu)
    m = emu.memory
    mine = (0x02, 0x05, 0x1B)
    code = []
    for reg, v in zip(SELECTION, mine):                 # LDA #v · STA reg
        code += [0xA9, v, 0x8D, reg & 0xFF, reg >> 8]
    code += [0x00, 0x42]                                # BRK
    readback = []
    for k, reg in enumerate(SELECTION):                 # LDA reg · STA $1700+k
        readback += [0xAD, reg & 0xFF, reg >> 8, 0x8D, k, 0x17]
    user_code(emu, code + readback + [0x60], at=CODE)
    run_user(emu, CODE, stop="main_loop_top")
    assert m[emu.cell("dbg_reason")] == DBG_BRK
    cses = (m[emu.cell("theme_border")], m[emu.cell("theme_bg")], 0xFF)
    assert tuple(m[r] for r in SELECTION) == cses
    emu.write_word(emu.cell("brk_pc"), word(emu, "brk_pc") + 2)
    resume(emu, stop="main_loop_top")
    assert m[emu.cell("dbg_reason")] == DBG_RTS
    assert tuple(m.read_flat(0x1700 + k) for k in range(3)) == mine
    user_code(emu, readback + [0x60], at=CODE)          # a fresh start
    emu.cpu.sp = 0x100 | STACK_TOP
    run_user(emu, CODE, stop="main_loop_top")
    assert tuple(m.read_flat(0x1700 + k) for k in range(3)) == cses


# ── the stack page and E (userland_contract.md § 4, On m65) ─────────

E_FLAG = 0x20                            # P bit 5 on the 45GS02
CLE, SEE, TYS = 0x02, 0x03, 0x2B


@pytest.fixture
def session(cse_m65_prg, m65_snapshot):
    from test_m65_repl import M65Session
    return M65Session(cse_m65_prg, m65_snapshot)


def test_cse_runs_with_e_set_after_a_break_with_e_clear(session):
    """main.md § cse_brk_handler: take_break sets E (`see`) whatever
    the program left; the program's E is in reg_p."""
    s = session
    s.poke(USER, [CLE, 0x00, 0x42, SEE, 0x60])          # CLE · BRK · SEE · RTS
    s.type(f"j ${USER:04x}")
    assert s.v("dbg_reason") == DBG_BRK
    assert s.v("reg_p") & E_FLAG == 0
    assert s.e.cpu.p & E_FLAG


def test_a_break_outside_page_1_ends_the_session(session):
    """userland_contract.md § 4: a break with SPH != $01 is reported
    (`;!stk 0`) and ends the session, CSE's stack back in page 1."""
    s = session
    #   LDY #$17 · TYS · LDX #$01 · TXS (SP = $1701) · CLE · BRK
    s.poke(USER, [0xA0, 0x17, TYS, 0xA2, 0x01, 0x9A, CLE, 0x00, 0x42])
    s.type(f"j ${USER:04x}")
    assert s.find(r";!stk 0\b")
    assert s.v("dbg_reason") == 0
    assert s.v("reg_sp") == STACK_TOP
    assert s.e.cpu.sph == 0x01 and s.e.cpu.p & E_FLAG


@pytest.mark.parametrize("sp,kept", [(0x10, False), (0x24, False), (0x28, False),
                                     (0x29, True)])
def test_a_break_with_the_stack_on_the_map_record_ends_the_session(session, sp, kept):
    """userland_contract.md § 4: a break with SP at $28 or below — its
    stack on the KERNAL's map record, which CSE must write — ends the
    session with `;!stk 0`; $29 is kept and warns.  The escape (the
    Maintenance pass, 2026-11-29): $24-$28 lost the break entirely."""
    s = session
    s.poke(USER, [0xA2, sp, 0x9A, 0x00, 0x42])            # LDX #sp · TXS · BRK
    s.type(f"j ${USER:04x}")
    if kept:
        assert s.v("dbg_reason") == DBG_BRK and s.find(r"^;!stk 1$")
    else:
        assert s.find(r";!stk 0\b") and s.v("dbg_reason") == 0
        assert s.v("reg_sp") == STACK_TOP


def test_an_nmi_that_ends_the_session_arms_the_stop_cooldown(session):
    """main.md § cse_brk_handler (the end path): RUN/STOP+RESTORE from a
    stack outside page 1 ends the session with `;!stk 0` and arms
    stop_cooldown, so main_loop swallows the STOP still held (the
    hygiene's arming needs DBG_NMI, which the end path never stores)."""
    s, e = session, session.e
    #   LDY #$17 · TYS · LDX #$01 · TXS · CLE · JMP *  (a 16-bit stack at $1701)
    s.poke(USER, [0xA0, 0x17, TYS, 0xA2, 0x01, 0x9A, CLE, 0x4C, 0x07, 0x30])
    s.start(f"j ${USER:04x}")
    e.run_steps(20_000)
    e.press_stop()
    e.press_restore()
    e.run_steps(3000)
    assert s.find(r";!stk 0\b") and s.v("dbg_reason") == 0
    assert s.v("stop_cooldown") == 1
    e.release_stop()


def test_a_break_with_the_stack_in_the_program_region_writes_nothing_of_cses(session):
    """userland_contract.md § 4: a 16-bit stack at $40FF (block 2, which
    the CSE map fills with CSE's code) breaks to `;!stk 0` and CSE's
    bytes at 3.40E8-3.40FF are as they were — the stub keeps its index
    in stub_x, the handler tests SPH before its jsr."""
    s, e = session, session.e
    m = e.memory
    before = [m.read_flat(0x34000 + i) for i in range(0xE8, 0x100)]
    #   LDY #$40 · TYS · LDX #$FF · TXS · CLE · BRK
    s.poke(USER, [0xA0, 0x40, TYS, 0xA2, 0xFF, 0x9A, CLE, 0x00, 0x42])
    s.type(f"j ${USER:04x}")
    assert s.find(r";!stk 0\b") and s.v("dbg_reason") == 0
    assert [m.read_flat(0x34000 + i) for i in range(0xE8, 0x100)] == before


def test_a_break_under_a_map_that_hides_the_io_ends_the_session(session):
    """userland_contract.md § 5.4: a break while the program's MAP covers
    block 6 ($C000-$DFFF, hiding the I/O; here with the VIC-II
    personality, so the stub's knock misses too) cannot capture the bank
    state: `;!map`, the session ended, the I/O back in the VIC-IV
    personality for CSE's screen, the saved bank state the premise's."""
    from m65emu.memory import VIC4
    s = session
    #   STA $D02F ($00: VIC-II) · MAP blocks 6, 7 -> 3.C000 (Z = $C3) · EOM · BRK
    s.poke(USER, [0xA9, 0x00, 0x8D, 0x2F, 0xD0,
                  0xA2, 0x00, 0xA0, 0x00, 0xA3, 0xC3, 0x5C, 0xEA, 0x00, 0x42])
    s.poke(0x8000, [0x11, 0x22, 0x33, 0x44])
    s.type(f"j ${USER:04x}")
    assert s.find(r";!map\b")
    assert s.v("dbg_reason") == 0
    assert s.e.memory.io_mode == VIC4
    s.type("@ $8000")                       # the bank state is the premise's again:
    s.type("m")                             #   the user map, not the aborted capture
    assert s.find(r"^8000:m 11 22 33 44")


PHP_PLA_STA = [0x08, 0x68, 0x8D]                         # PHP · PLA · STA abs


def test_c_gives_the_program_its_e_back(session):
    """debugger.md § restore_userland_state: RTI does not load E, so
    PLAT_TO_USER clears it when reg_p's bit 5 is clear."""
    s = session
    #   CLE · BRK · PHP · PLA · STA $1700 · SEE · RTS
    s.poke(USER, [CLE, 0x00, 0x42] + PHP_PLA_STA + [0x00, 0x17, SEE, 0x60])
    s.type(f"j ${USER:04x}")
    assert s.v("reg_p") & E_FLAG == 0
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS
    assert s.peek(0x1700)[0] & E_FLAG == 0


def test_a_resume_lets_go_of_a_cia2_nmi_raised_at_the_prompt(session):
    """userland_contract.md § 2 On m65, *Compromised*: CIA2 raised an
    NMI while CSE had the machine (its timer A flag latched, unread):
    `c` reads $DD0D in PLAT_TO_USER's hold, so the line is released
    before the program runs on.  (CIA2 holds /NMI low until the read;
    unread, no NMI ever reached the program again: xmega65.)"""
    s = session
    s.poke(USER, [0x00, 0x42, 0x60])               # BRK · $42 · RTS
    s.type(f"j ${USER:04x}")
    assert s.v("dbg_reason") == DBG_BRK
    s.e.cia2_icr.latch(0x81)                       # timer A, at the prompt
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS
    assert s.e.cia2_icr.latched == 0


def test_a_fresh_start_installs_the_e_r_shows(session):
    """debugger.md § `r`: `r` clears E in reg_p; `j` starts the program
    with it clear (and CSE runs on with E set)."""
    s = session
    #   PHP · PLA · STA $1700 · SEE · RTS
    s.poke(USER, PHP_PLA_STA + [0x00, 0x17, SEE, 0x60])
    s.type("r nvebdizc")
    s.type(f"j ${USER:04x}")
    assert s.v("dbg_reason") == DBG_RTS
    assert s.peek(0x1700)[0] & E_FLAG == 0
    assert s.e.cpu.p & E_FLAG


# ── the swapped cells as the monitor and the step see them ─────────
# (repl.md § Banks, *The swapped cells*; debugger.md § swap_image)

SWAPPED = {                          # CPU address -> (its copy, the byte's index)
    0xD020: ("um_vic", 0), 0xD021: ("um_vic", 1), 0xD070: ("um_vic", 2),
    0xD030: ("um_d030", 0),
    **{0x0314 + k: ("um_vec", k) for k in range(6)},
    **{0x011C + k: ("um_kmap", k) for k in range(4)},
}
NEIGHBOURS = (0xD01F, 0xD022, 0xD06F, 0xD071, 0xD02F, 0xD031,
              0x0313, 0x031A, 0x011B, 0x0120)


def cpu_peek(emu, addr):
    m = emu.memory
    m[emu.cell("rp_flat")] = 0
    emu.write_word(emu.cell("rp_addr"), addr)
    emu.jsr(emu.sym("zp_peek"), y=0, b=CSE_BP)
    return emu.a


def flat_peek(emu, offset, bank, mb):
    emu.memory[emu.cell("rp_flat")] = 0x80
    set_far(emu, "rp_ptr2", offset, bank, mb)
    emu.jsr(emu.sym("zp_peek"), y=0, b=CSE_BP)
    return emu.a


def test_the_monitor_reads_the_programs_copy_of_each_swapped_cell(emu):
    """In CPU space zp_peek (m, `.`, h, T) reads the copy of each of the
    13 swapped cells, a neighbour and a flat address the live cell."""
    ready(emu)
    seed_premise_bank_state(emu)
    m = emu.memory
    copies = {addr: 0x40 + k for k, addr in enumerate(SWAPPED)}
    for addr, (name, k) in SWAPPED.items():
        m[emu.cell(name) + k] = copies[addr]
        if addr >= 0xD000:
            if addr != 0xD030:                     # $D030 stays the premise's
                m[addr] = 0x01
        else:
            m.write_flat(addr, 0xA0)
    for addr in NEIGHBOURS:
        if addr < 0xD000:
            m.write_flat(addr, 0xB5)
    got = {addr: cpu_peek(emu, addr) for addr in SWAPPED}
    assert got == copies
    for addr in NEIGHBOURS:
        live = m[addr] if addr >= 0xD000 else m.read_flat(addr)
        assert cpu_peek(emu, addr) == live, f"${addr:04X}"
    assert flat_peek(emu, 0x0314, 0, 0) == 0xA0    # 0.0314: CSE's, live
    assert flat_peek(emu, 0x3020, 0xFD, 0x0F) == 0x01   # ffd.3020


def test_a_step_over_jmp_indirect_takes_the_programs_vector(emu):
    """debugger.md § step_next_pc: JMP ($0314) at a break goes where the
    program's IIRQ points, not CSE's (the cold start's)."""
    ready(emu)
    seed_premise_bank_state(emu)
    m = emu.memory
    vec = emu.cell("um_vec")
    m[vec], m[vec + 1] = 0x56, 0x34
    m.write_flat(0x0314, 0x00)
    m.write_flat(0x0315, 0x31)
    assert next_pc(emu, [0x6C, 0x14, 0x03]) == (0x3456, 0)


def test_a_step_over_jmp_indirect_reads_a_mapped_vector_not_the_port(emu):
    """debugger.md § step_next_pc: JMP ($4000) with block 2 mapped to
    4.0000 reads the vector there; the port image answers CPU $0000/
    $0001 only, not a flat 0000 in another bank."""
    ready(emu)
    seed_premise_bank_state(emu)
    m = emu.memory
    m[emu.cell("um_map")], m[emu.cell("um_map") + 1] = 0x43, 0xC0     # $4000 -> 4.0000
    m.write_flat(0x40000, 0x56)
    m.write_flat(0x40001, 0x34)
    assert next_pc(emu, [0x6C, 0x00, 0x40]) == (0x3456, 0)


def test_a_mapped_alias_of_a_swapped_cell_reaches_the_copy(session):
    """repl.md § Banks, *The swapped cells*: a program maps $2000-$3FFF
    onto 0.0000, so $2314 is its IIRQ's alias; at a break `m 2314` shows
    the program's copy, an edit there lands in the copy (the live cell
    keeps CSE's), and a flat `0.0314` stays the live cell."""
    s = session
    #   SEI · IIRQ := $3200 · MAP block 1 -> 0.0000 (A=$E0 X=$2F; the
    #   upper half the user map's) · EOM · BRK · RTS
    s.poke(USER, [0x78, 0xA9, 0x00, 0x8D, 0x14, 0x03, 0xA9, 0x32, 0x8D, 0x15, 0x03,
                  0xA9, 0xE0, 0xA2, 0x2F, 0xA0, 0x00, 0xA3, 0x83, 0x5C, 0xEA,
                  0x00, 0x42, 0x60])
    s.type(f"j ${USER:04x}")
    assert s.v("dbg_reason") == DBG_BRK
    s.type("m $2314")
    k, row = s.find(r"^2314:m ")
    assert row.startswith("2314:m 00 32 "), row            # the program's IIRQ, its copy
    iirq = s.peek(0x0314, 2)
    s.line("2314:m 00 33")
    assert s.peek(0x0314, 2) == iirq                       # the live cell keeps CSE's
    vec = s.cell("um_vec")
    assert (s.e.memory[vec], s.e.memory[vec + 1]) == (0x00, 0x33)
    s.type("m 0.0314")
    k, row = s.find(r"^0\.0314:m ")
    assert row.startswith(f"0.0314:m {iirq[0]:02x} {iirq[1]:02x} "), row   # flat: live


def test_an_edit_of_a_swapped_cell_is_what_the_program_gets_back(session):
    """repl.md § Banks, *The swapped cells*: at a break `m d020` shows
    the program's border, an edit of $D020 and $0314 lands in the copies
    (the live cells keep CSE's) and `c` gives the program the edit."""
    s = session
    #   $D020 := 5 · SEI · IIRQ := $3200 · BRK · then $D020, $0314, $0315
    #   to $1700-$1702 · RTS
    s.poke(USER, [0xA9, 0x05, 0x8D, 0x20, 0xD0, 0x78,
                  0xA9, 0x00, 0x8D, 0x14, 0x03, 0xA9, 0x32, 0x8D, 0x15, 0x03,
                  0x00, 0x42,
                  0xAD, 0x20, 0xD0, 0x8D, 0x00, 0x17,
                  0xAD, 0x14, 0x03, 0x8D, 0x01, 0x17,
                  0xAD, 0x15, 0x03, 0x8D, 0x02, 0x17, 0x60])
    s.type(f"j ${USER:04x}")
    assert s.v("dbg_reason") == DBG_BRK
    s.type("m $d020")
    k, row = s.find(r"^d020:m ")
    assert row.startswith("d020:m 05 "), row
    border, iirq = s.e.memory[0xD020], s.peek(0x0314, 2)
    s.line("d020:m 0b")
    s.line("0314:m 00 33")
    assert (s.e.memory[0xD020], s.peek(0x0314, 2)) == (border, iirq)
    s.type("c")
    assert s.v("dbg_reason") == DBG_RTS
    assert s.peek(0x1700, 3) == [0x0B, 0x00, 0x33]
