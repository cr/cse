"""
test_breakpoints.py — breakpoints.s BP-table contract tests (Tier U)

Owner: doc/modules/breakpoints.md

Covers the pure-data-structure surface of breakpoints.s (L3):
  * bp_init      — bp_table + dbg_bp_hit zero sweep; dbg_bp_hit = $FF
  * dbg_bp_set   — find empty slot, install (addr, saved, flags)
  * dbg_bp_del   — slot-number delete
  * dbg_bp_clear — wipe all user slots (0–7)
  * patch_all    — write $00 at every armed BP addr, save original byte
  * unpatch_all  — restore saved bytes (reverse order for overlap safety)
  * dbg_bp_find  — address → slot lookup
  * dbg_step_clear — zero step slots (8–9)

Breakpoint-table CRUD is its own L3 module (breakpoints.s); this
test file follows the module.  The step/BRK
state machine still lives in debugger.s (L4) and is covered at
integration tier by test_kernel_transition.py / test_step_rom.py.

Test binary: breakpoints.s + zp.s + breakpoints_test_stub.s (linker
scaffolding only — no behavioural mocks).
Protocol: write command byte + args at $0B00, JSR bp_test_entry.
"""

import pytest
from py65.devices.mpu6502 import MPU
from conftest import SymbolTable, Bundle, PROD_DEFS, SRC, DEV

_ZP_START   = 0x0000
_CODE_START = 0x4000
_ZP_SIZE    = 0x0100
_RETURN     = 0x0F00

CMD   = 0x0B00
ARG1  = 0x0B01
ARG2  = 0x0B02
RFLAGS = 0x0B03
RVAL   = 0x0B04    # result value (slot#, count, etc.)

BP_SLOTS = 8
BP_SIZE  = 4

# ── Build ────────────────────────────────────────────────────

_SOURCES = [SRC / "zp.s", SRC / "breakpoints.s",
            DEV / "breakpoints_test_stub.s"]

_BUNDLE = Bundle("breakpoints_test", _SOURCES, PROD_DEFS["6510"], tag="bp",
                 ca65=["-t", "c64"])


# ── Fixture ──────────────────────────────────────────────────

class BpSymbols:
    def __init__(self):
        self._bundle = _BUNDLE.ensure()
        s = SymbolTable(self._bundle.lbl)

        self.entry       = s["bp_test_entry"]

        # BSS symbols
        self.bp_table    = s["bp_table"]
        self.step_bp     = s["step_bp"]
        self.dbg_bp_hit  = s["dbg_bp_hit"]

    def load_into(self, memory):
        self._bundle.load_into(memory)


@pytest.fixture(scope="session")
def dbg_syms():
    return BpSymbols()


# ── Helpers ──────────────────────────────────────────────────

def make_cpu(dbg_syms):
    mpu = MPU()
    mem = bytearray(0x10000)
    dbg_syms.load_into(mem)
    # Place RTS at return address
    mem[_RETURN] = 0x60
    mpu.memory = mem
    # Run dbg_init so the debugger state is in the post-cold-boot
    # shape production code assumes.  Tests that want dirtied state
    # can freely overwrite after this.
    cmd_init(mpu, dbg_syms)
    return mpu

def call(mpu, addr):
    """JSR to addr and run until RTS returns to _RETURN."""
    # Push return address - 1 (as JSR does)
    ret = _RETURN - 1
    mpu.sp = 0xFD
    mpu.memory[0x01FE] = ret & 0xFF
    mpu.memory[0x01FF] = (ret >> 8) & 0xFF
    mpu.pc = addr
    cycles = 0
    while cycles < 50000:
        mpu.step()
        cycles += 1
        if mpu.pc == _RETURN:
            return
    raise TimeoutError(f"CPU did not reach ${_RETURN:04X} within 50000 cycles")

def cmd_init(mpu, syms):
    mpu.memory[CMD] = 0x00
    call(mpu, syms.entry)

def cmd_bp_set(mpu, syms, addr_lo, addr_hi):
    mpu.memory[CMD] = 0x01
    mpu.memory[ARG1] = addr_lo
    mpu.memory[ARG2] = addr_hi
    call(mpu, syms.entry)
    flags = mpu.memory[RFLAGS]
    slot = mpu.memory[RVAL]
    return (flags == 0), slot  # (success?, slot#)

def cmd_bp_del(mpu, syms, slot):
    mpu.memory[CMD] = 0x02
    mpu.memory[ARG1] = slot
    call(mpu, syms.entry)
    return mpu.memory[RFLAGS] == 0  # success?

def cmd_bp_clear(mpu, syms):
    mpu.memory[CMD] = 0x03
    call(mpu, syms.entry)

def cmd_bp_count(mpu, syms):
    """The set user slots, counted here: a slot is set when its address
    is not $0000 (breakpoints.md § Table layout)."""
    return sum(1 for i in range(BP_SLOTS)
               if read_bp_slot(mpu, syms, i)[:2] != (0, 0))

def read_bp_slot(mpu, syms, slot):
    """Read a breakpoint slot: (addr_lo, addr_hi, saved, flags)."""
    base = syms.bp_table + slot * BP_SIZE
    return (mpu.memory[base], mpu.memory[base+1],
            mpu.memory[base+2], mpu.memory[base+3])


# ── Tests ────────────────────────────────────────────────────

class TestBpInit:
    """bp_init zeroes the bp_table (40 bytes) and sets dbg_bp_hit = $FF.

    Scope narrowed after the 2026-04-20 debugger split: the larger
    dbg_init (which also zeros the step-state block and seeds CPU-port
    bytes in the ZP save buffers) lives in debugger.s (L4) and is
    covered at integration tier by test_kernel_transition.py.  bp_init
    is the L3 contract — pure table zeroing, nothing else.
    """

    def test_init_clears_table(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        # Dirty all 10 slots (including step slots 8–9).
        for i in range(10 * BP_SIZE):
            mpu.memory[dbg_syms.bp_table + i] = 0xFF
        # Dirty dbg_bp_hit too so we can observe the $FF seed.
        mpu.memory[dbg_syms.dbg_bp_hit] = 0x07
        cmd_init(mpu, dbg_syms)
        # All 10 slots zero.
        for i in range(10 * BP_SIZE):
            assert mpu.memory[dbg_syms.bp_table + i] == 0, \
                f"bp_table[{i}] not zeroed"
        # dbg_bp_hit = $FF (no hit yet).
        assert mpu.memory[dbg_syms.dbg_bp_hit] == 0xFF


class TestBpSet:
    def test_set_one(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        ok, slot = cmd_bp_set(mpu, dbg_syms, 0x20, 0x10)  # $1020
        assert ok
        assert slot == 0
        lo, hi, saved, flags = read_bp_slot(mpu, dbg_syms, 0)
        assert lo == 0x20
        assert hi == 0x10
        assert saved == 0
        assert flags == 1

    def test_set_fills_sequentially(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        for i in range(BP_SLOTS):
            ok, slot = cmd_bp_set(mpu, dbg_syms, i, 0x10)
            assert ok
            assert slot == i

    def test_set_table_full(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        # Fill all 8 slots
        for i in range(BP_SLOTS):
            ok, _ = cmd_bp_set(mpu, dbg_syms, i + 1, 0x10)
            assert ok
        # 9th should fail
        ok, _ = cmd_bp_set(mpu, dbg_syms, 0xFF, 0x20)
        assert not ok

    def test_set_reuses_deleted_slot(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        # Set slots 0, 1, 2
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x10)
        cmd_bp_set(mpu, dbg_syms, 0x01, 0x10)
        cmd_bp_set(mpu, dbg_syms, 0x02, 0x10)
        # Delete slot 1
        cmd_bp_del(mpu, dbg_syms, 1)
        # Next set should reuse slot 1
        ok, slot = cmd_bp_set(mpu, dbg_syms, 0xFF, 0x20)
        assert ok
        assert slot == 1
        lo, hi, _, _ = read_bp_slot(mpu, dbg_syms, 1)
        assert lo == 0xFF
        assert hi == 0x20


class TestBpSetDuplicate:
    """breakpoints.md § dbg_bp_set: one breakpoint per address."""

    def test_set_same_addr_returns_existing_slot(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x30)
        cmd_bp_set(mpu, dbg_syms, 0x10, 0x30)
        ok, slot = cmd_bp_set(mpu, dbg_syms, 0x00, 0x30)
        assert ok and slot == 0
        assert cmd_bp_count(mpu, dbg_syms) == 2


class TestBpDel:
    def test_del_valid(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x10)
        ok = cmd_bp_del(mpu, dbg_syms, 0)
        assert ok
        lo, hi, saved, flags = read_bp_slot(mpu, dbg_syms, 0)
        assert lo == 0 and hi == 0 and saved == 0 and flags == 0

    def test_del_invalid_slot(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        ok = cmd_bp_del(mpu, dbg_syms, 8)  # out of range
        assert not ok
        ok = cmd_bp_del(mpu, dbg_syms, 255)
        assert not ok


class TestBpHitInvalidation:
    """breakpoints.md § dbg_bp_del / dbg_bp_clear: deleting the hit
    slot (or all slots) drops dbg_bp_hit to $FF."""

    def test_del_hit_slot_clears_hit(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x30)
        mpu.memory[dbg_syms.dbg_bp_hit] = 0
        cmd_bp_del(mpu, dbg_syms, 0)
        assert mpu.memory[dbg_syms.dbg_bp_hit] == 0xFF

    def test_del_other_slot_keeps_hit(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x30)
        cmd_bp_set(mpu, dbg_syms, 0x10, 0x30)
        mpu.memory[dbg_syms.dbg_bp_hit] = 0
        cmd_bp_del(mpu, dbg_syms, 1)
        assert mpu.memory[dbg_syms.dbg_bp_hit] == 0

    def test_clear_clears_hit(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x30)
        mpu.memory[dbg_syms.dbg_bp_hit] = 0
        cmd_bp_clear(mpu, dbg_syms)
        assert mpu.memory[dbg_syms.dbg_bp_hit] == 0xFF


class TestBpClear:
    def test_clear_all(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        # Set several
        for i in range(5):
            cmd_bp_set(mpu, dbg_syms, i + 1, 0x10)
        cmd_bp_clear(mpu, dbg_syms)
        for i in range(BP_SLOTS):
            lo, hi, saved, flags = read_bp_slot(mpu, dbg_syms, i)
            assert lo == 0 and hi == 0 and saved == 0 and flags == 0


class TestBpCount:
    def test_count_empty(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        assert cmd_bp_count(mpu, dbg_syms) == 0

    def test_count_after_set(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x10)
        cmd_bp_set(mpu, dbg_syms, 0x01, 0x10)
        cmd_bp_set(mpu, dbg_syms, 0x02, 0x10)
        assert cmd_bp_count(mpu, dbg_syms) == 3

    def test_count_after_del(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x00, 0x10)
        cmd_bp_set(mpu, dbg_syms, 0x01, 0x10)
        cmd_bp_del(mpu, dbg_syms, 0)
        assert cmd_bp_count(mpu, dbg_syms) == 1

    def test_count_full(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        for i in range(BP_SLOTS):
            cmd_bp_set(mpu, dbg_syms, i + 1, 0x10)
        assert cmd_bp_count(mpu, dbg_syms) == 8

    def test_count_after_clear(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        for i in range(3):
            cmd_bp_set(mpu, dbg_syms, i + 1, 0x10)
        cmd_bp_clear(mpu, dbg_syms)
        assert cmd_bp_count(mpu, dbg_syms) == 0


# ── Phase B helpers ──────────────────────────────────────────

def cmd_bp_patch(mpu, syms):
    mpu.memory[CMD] = 0x05
    call(mpu, syms.entry)

def cmd_bp_unpatch(mpu, syms):
    mpu.memory[CMD] = 0x06
    call(mpu, syms.entry)

def cmd_bp_find(mpu, syms, addr_lo, addr_hi):
    mpu.memory[CMD] = 0x07
    mpu.memory[ARG1] = addr_lo
    mpu.memory[ARG2] = addr_hi
    call(mpu, syms.entry)
    flags = mpu.memory[RFLAGS]
    slot = mpu.memory[RVAL]
    return (flags == 0), slot  # (found?, slot#)


# ── Phase B tests ────────────────────────────────────────────

# Target addresses for patch/unpatch tests — use high memory area
# that doesn't overlap CODE or BSS.  $3000+ is safe.
TARGET1 = 0x3000
TARGET2 = 0x3010
TARGET3 = 0x3020


class TestBpPatch:
    def test_patch_writes_brk(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        # Place known opcodes at target addresses
        mpu.memory[TARGET1] = 0xA9  # LDA #imm
        mpu.memory[TARGET2] = 0x8D  # STA abs
        # Set breakpoints
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_set(mpu, dbg_syms, TARGET2 & 0xFF, TARGET2 >> 8)
        # Patch
        cmd_bp_patch(mpu, dbg_syms)
        # Targets should now be $00 (BRK)
        assert mpu.memory[TARGET1] == 0x00
        assert mpu.memory[TARGET2] == 0x00
        # Saved bytes should have original opcodes
        _, _, saved1, _ = read_bp_slot(mpu, dbg_syms, 0)
        _, _, saved2, _ = read_bp_slot(mpu, dbg_syms, 1)
        assert saved1 == 0xA9
        assert saved2 == 0x8D

    def test_patch_skips_empty_slots(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        mpu.memory[TARGET2] = 0x8D
        # Only set one breakpoint
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_patch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0x00  # patched
        assert mpu.memory[TARGET2] == 0x8D  # untouched


class TestBpUnpatch:
    def test_unpatch_restores_originals(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        mpu.memory[TARGET2] = 0x8D
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_set(mpu, dbg_syms, TARGET2 & 0xFF, TARGET2 >> 8)
        cmd_bp_patch(mpu, dbg_syms)
        # Verify patched
        assert mpu.memory[TARGET1] == 0x00
        assert mpu.memory[TARGET2] == 0x00
        # Unpatch
        cmd_bp_unpatch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0xA9
        assert mpu.memory[TARGET2] == 0x8D

    def test_patch_unpatch_roundtrip(self, dbg_syms):
        """Patch + unpatch is idempotent — memory restored exactly."""
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        # Set up 3 breakpoints with different opcodes
        targets = [TARGET1, TARGET2, TARGET3]
        opcodes = [0xA9, 0x8D, 0x4C]
        for addr, opc in zip(targets, opcodes):
            mpu.memory[addr] = opc
            cmd_bp_set(mpu, dbg_syms, addr & 0xFF, addr >> 8)
        cmd_bp_patch(mpu, dbg_syms)
        cmd_bp_unpatch(mpu, dbg_syms)
        for addr, opc in zip(targets, opcodes):
            assert mpu.memory[addr] == opc


class TestBpPatchedFlag:
    """breakpoints.md § Table layout: flags bit 7 = patched.  unpatch_all
    restores only slots patch_all actually patched, and only once."""

    def test_unpatch_never_patched_slot_leaves_memory(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_unpatch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0xA9

    def test_patch_sets_and_unpatch_clears_flag(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_patch(mpu, dbg_syms)
        assert read_bp_slot(mpu, dbg_syms, 0)[3] == 0x81
        cmd_bp_unpatch(mpu, dbg_syms)
        assert read_bp_slot(mpu, dbg_syms, 0)[3] == 0x01

    def test_second_unpatch_keeps_user_edit(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_patch(mpu, dbg_syms)
        cmd_bp_unpatch(mpu, dbg_syms)
        mpu.memory[TARGET1] = 0xEA          # the user edits the byte
        cmd_bp_unpatch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0xEA

    def test_second_patch_keeps_original(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        cmd_bp_patch(mpu, dbg_syms)
        cmd_bp_patch(mpu, dbg_syms)
        cmd_bp_unpatch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0xA9


class TestBpFind:
    def test_find_existing(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x20, 0x10)  # $1020
        cmd_bp_set(mpu, dbg_syms, 0x50, 0x20)  # $2050
        found, slot = cmd_bp_find(mpu, dbg_syms, 0x50, 0x20)
        assert found
        assert slot == 1

    def test_find_first(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x20, 0x10)
        found, slot = cmd_bp_find(mpu, dbg_syms, 0x20, 0x10)
        assert found
        assert slot == 0

    def test_find_not_found(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        cmd_bp_set(mpu, dbg_syms, 0x20, 0x10)
        found, slot = cmd_bp_find(mpu, dbg_syms, 0xFF, 0xFF)
        assert not found
        assert slot == 0xFF

    def test_find_empty_table(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_init(mpu, dbg_syms)
        found, _ = cmd_bp_find(mpu, dbg_syms, 0x20, 0x10)
        assert not found




# ── Step slots 8–9, dbg_step_clear, overlap ──────────────────

def cmd_step_clear(mpu, syms):
    mpu.memory[CMD] = 0x08
    call(mpu, syms.entry)


def arm_step_slot(mpu, syms, n, addr):
    """Install a step BRK in step slot n (0/1 = table slots 8/9) the way
    debugger.s's arm_step_bp does: addr, saved 0, enabled."""
    base = syms.step_bp + n * BP_SIZE
    mpu.memory[base] = addr & 0xFF
    mpu.memory[base + 1] = addr >> 8
    mpu.memory[base + 2] = 0
    mpu.memory[base + 3] = 1


class TestStepSlots:
    """breakpoints.md § Table layout: slots 8–9 are the step pair
    (step_bp = bp_table + 32); patch_all/unpatch_all cover them."""

    def test_step_bp_is_slot_8(self, dbg_syms):
        assert dbg_syms.step_bp == dbg_syms.bp_table + 8 * BP_SIZE

    def test_step_slots_patch_and_unpatch(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        mpu.memory[TARGET2] = 0x8D
        arm_step_slot(mpu, dbg_syms, 0, TARGET1)
        arm_step_slot(mpu, dbg_syms, 1, TARGET2)
        cmd_bp_patch(mpu, dbg_syms)
        assert (mpu.memory[TARGET1], mpu.memory[TARGET2]) == (0, 0)
        cmd_bp_unpatch(mpu, dbg_syms)
        assert (mpu.memory[TARGET1], mpu.memory[TARGET2]) == (0xA9, 0x8D)

    def test_step_slots_not_user_visible(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        arm_step_slot(mpu, dbg_syms, 0, TARGET1)
        assert cmd_bp_count(mpu, dbg_syms) == 0
        found, _ = cmd_bp_find(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        assert not found
        cmd_bp_clear(mpu, dbg_syms)
        assert mpu.memory[dbg_syms.step_bp] == TARGET1 & 0xFF


class TestStepClear:
    """breakpoints.md § dbg_step_clear: slots 8–9 zeroed, 0–7 kept."""

    def test_step_clear_zeroes_only_step_slots(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        arm_step_slot(mpu, dbg_syms, 0, TARGET2)
        arm_step_slot(mpu, dbg_syms, 1, TARGET3)
        user = [mpu.memory[dbg_syms.bp_table + i] for i in range(32)]
        cmd_step_clear(mpu, dbg_syms)
        assert [mpu.memory[dbg_syms.step_bp + i] for i in range(8)] == [0] * 8
        assert [mpu.memory[dbg_syms.bp_table + i] for i in range(32)] == user


class TestOverlap:
    """breakpoints.md § patch_all: forward patch / reverse unpatch keep
    the user's byte when a step slot shares a breakpoint's address."""

    def test_user_bp_and_step_slot_same_addr(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        mpu.memory[TARGET1] = 0xA9
        cmd_bp_set(mpu, dbg_syms, TARGET1 & 0xFF, TARGET1 >> 8)
        arm_step_slot(mpu, dbg_syms, 0, TARGET1)
        cmd_bp_patch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0x00
        cmd_bp_unpatch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0xA9

    def test_both_step_slots_same_addr(self, dbg_syms):
        mpu = make_cpu(dbg_syms)
        mpu.memory[TARGET1] = 0xD0
        arm_step_slot(mpu, dbg_syms, 0, TARGET1)
        arm_step_slot(mpu, dbg_syms, 1, TARGET1)
        cmd_bp_patch(mpu, dbg_syms)
        cmd_bp_unpatch(mpu, dbg_syms)
        assert mpu.memory[TARGET1] == 0xD0
