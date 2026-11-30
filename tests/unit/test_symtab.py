"""test_symtab.py — Tier-U unit tests for symtab.s.

Owner: doc/modules/symtab.md

Contract source: [doc/modules/symtab.md](../../doc/modules/symtab.md).

Coverage of the documented contract
-----------------------------------
    sym_define / sym_lookup / sym_clear — TestBasicOperations,
        TestCapacity (256 slots: the 257th refused, a redefine at full
        taken, the table emptied by sym_clear)
    Case folding ($C1-$DA → $41-$5A)       — test_case_is_folded
    Exact name matching (no prefix/suffix) — TestNameMatching
    ZP/ABS width flag (scope byte bit 7)   — test_redefine_changes_width
    Hash 0 is valid, names copied to heap  — TestDesignGuarantees
    Caller's $01 kept                       — test_port_restored
    Pass stamp                              — test_an_earlier_pass_entry_reads_forward
    A duplicate reported (sym_fwd = 0)      — test_define_reports_a_name_defined_in_this_pass
    Name-heap bound (refuse before writing) — test_a_full_heap_refuses_before_writing

Bundle: zp + strings + symtab + mem + symtab_test_stub.s
        (mem is pulled in for kernal_bank_out/in used during probe).
"""

import pytest
from py65.devices.mpu6502 import MPU
from conftest import SymbolTable, Bundle, PROD_DEFS, SRC, DEV

_ZP_START   = 0x0000
_CODE_START = 0x4000
_ZP_SIZE    = 0x0100
_NAME_BUF   = 0x1000   # must be above CODE+RODATA+BSS, with room for ~200 names
_RETURN     = 0x0F00

# ── Build ────────────────────────────────────────────────────

_SOURCES = [SRC / "zp.s", SRC / "strings.s", SRC / "symtab.s", SRC / "mem.s",
            DEV / "symtab_test_stub.s"]

_BUNDLE = Bundle("symtab_test", _SOURCES, PROD_DEFS["6510"], tag="st",
                 ca65=["-t", "c64"])

class SymtabSyms:
    def __init__(self):
        self._bundle = _BUNDLE.ensure()
        s = SymbolTable(self._bundle.lbl)
        # Entry points
        self.sym_define = s["test_define"]
        self.sym_lookup = s["test_lookup"]
        self.sym_clear  = s["test_clear"]
        self.sym_name   = s["sym_name"]
        self.sym_val    = s["sym_val"]
        self.sym_wide   = s.get("sym_wide")

    def load_into(self, mem):
        self._bundle.load_into(mem)

@pytest.fixture(scope="session")
def symt():
    return SymtabSyms()

# ── Helpers ──────────────────────────────────────────────────

_name_alloc_ptr = _NAME_BUF

def _petscii(s):
    """Convert ASCII string to PETSCII bytes (NUL-terminated)."""
    SPECIAL = {'.': 0x2E}
    out = []
    for c in s:
        if c in SPECIAL: out.append(SPECIAL[c])
        elif 'a' <= c <= 'z': out.append(ord(c) - ord('a') + 0x41)
        elif 'A' <= c <= 'Z': out.append(ord(c) - ord('A') + 0xC1)
        else: out.append(ord(c))
    out.append(0)
    return bytes(out)

def _place_name(mem, name):
    """Write PETSCII name at next free address."""
    global _name_alloc_ptr
    addr = _name_alloc_ptr
    enc = _petscii(name)
    for i, b in enumerate(enc): mem[addr + i] = b
    _name_alloc_ptr += len(enc)
    return addr

def _setup_cpu(symt):
    global _name_alloc_ptr
    _name_alloc_ptr = _NAME_BUF
    mpu = MPU()
    mem = bytearray(0x10000)
    symt.load_into(mem)
    mpu.memory = mem
    return mpu, mem

def _call(mpu, mem, entry):
    mem[_RETURN] = 0x00
    mpu.sp = 0xFF
    mpu.sp -= 1; mem[0x01FF] = (_RETURN - 1) >> 8
    mpu.sp -= 1; mem[0x01FE] = (_RETURN - 1) & 0xFF
    mpu.pc = entry
    for _ in range(50000):
        if mpu.pc == _RETURN: return
        mpu.step()
    pytest.fail(f"Timeout at PC=${mpu.pc:04X}")

def _define(symt, mpu, mem, name, value, wide=0):
    addr = _place_name(mem, name)
    mem[symt.sym_name] = addr & 0xFF
    mem[symt.sym_name + 1] = (addr >> 8) & 0xFF
    mem[symt.sym_val] = value & 0xFF
    mem[symt.sym_val + 1] = (value >> 8) & 0xFF
    sw = symt.sym_wide
    if sw is not None:
        mem[sw] = wide
    _call(mpu, mem, symt.sym_define)
    return not (mpu.p & 0x01)

def _lookup(symt, mpu, mem, name):
    addr = _place_name(mem, name)
    mem[symt.sym_name] = addr & 0xFF
    mem[symt.sym_name + 1] = (addr >> 8) & 0xFF
    _call(mpu, mem, symt.sym_lookup)
    found = not (mpu.p & 0x01)
    value = mem[symt.sym_val] | (mem[symt.sym_val + 1] << 8)
    sw = symt.sym_wide
    wide = mem[sw] if sw is not None else 0
    return found, value, wide

def _clear(symt, mpu, mem):
    _call(mpu, mem, symt.sym_clear)

# ═══════════════════════════════════════════════════════════════
# Tests
# ═══════════════════════════════════════════════════════════════

class TestBasicOperations:
    def test_lookup_undefined_fails(self, symt):
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        found, _, _ = _lookup(symt, mpu, mem, "foo")
        assert not found

    def test_define_multiple(self, symt):
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        assert _define(symt, mpu, mem, "alpha", 0x0800)
        assert _define(symt, mpu, mem, "beta",  0x0900)
        assert _define(symt, mpu, mem, "gamma", 0x0A00)
        assert _lookup(symt, mpu, mem, "beta")[:2] == (True, 0x0900)

    def test_redefine_updates_value(self, symt):
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        _define(symt, mpu, mem, "ptr", 0x00FB)
        _define(symt, mpu, mem, "ptr", 0x00FD)
        assert _lookup(symt, mpu, mem, "ptr")[:2] == (True, 0x00FD)

    def test_value_zero_and_ffff(self, symt):
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        _define(symt, mpu, mem, "null", 0)
        _define(symt, mpu, mem, "top", 0xFFFF)
        assert _lookup(symt, mpu, mem, "null")[:2] == (True, 0)
        assert _lookup(symt, mpu, mem, "top")[:2] == (True, 0xFFFF)


def test_case_is_folded(symt):
    """Names are case-folded: `LOOP` is `loop`, and a redefinition in
    another case updates the one entry."""
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    _define(symt, mpu, mem, "LOOP", 0x1000)
    assert _lookup(symt, mpu, mem, "loop")[:2] == (True, 0x1000)
    _define(symt, mpu, mem, "loop", 0x2000)
    assert _lookup(symt, mpu, mem, "LOOP")[:2] == (True, 0x2000)


class TestNameMatching:
    def test_no_prefix_or_suffix_match(self, symt):
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        _define(symt, mpu, mem, "foobar", 0x1000)
        _define(symt, mpu, mem, "bar", 0x2000)
        assert not _lookup(symt, mpu, mem, "foo")[0]
        assert not _lookup(symt, mpu, mem, "foobarx")[0]

    def test_a_dotted_name_is_its_own(self, symt):
        """Local labels: `.loop`, and `main.loop` is neither `main` nor `.loop`."""
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        _define(symt, mpu, mem, ".loop", 0x1020)
        _define(symt, mpu, mem, "main.loop", 0xC010)
        assert _lookup(symt, mpu, mem, ".loop")[:2] == (True, 0x1020)
        assert _lookup(symt, mpu, mem, "main.loop")[:2] == (True, 0xC010)
        assert not _lookup(symt, mpu, mem, "main")[0]

    def test_colliding_names_are_each_found(self, symt):
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        names = ["aa", "bb", "cc", "dd", "ee", "ff",
                 "ab", "ba", "ac", "ca", "ad", "da",
                 "xyz", "zyx", "abc", "cba"]
        for i, n in enumerate(names):
            assert _define(symt, mpu, mem, n, 0x1000 + i)
        for i, n in enumerate(names):
            assert _lookup(symt, mpu, mem, n)[:2] == (True, 0x1000 + i)


def test_capacity_is_256_slots(symt):
    """symtab.md § Design: 256 slots.  The 257th define is refused (C=1),
    a redefinition at full is taken, every slot stays reachable, and
    sym_clear empties the table for new names."""
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    for i in range(256):
        assert _define(symt, mpu, mem, f"f{i:03d}", i), f"define #{i} refused"
    assert not _define(symt, mpu, mem, "over", 0xFFFF)
    assert _define(symt, mpu, mem, "f000", 0xBEEF)
    assert _lookup(symt, mpu, mem, "f000")[:2] == (True, 0xBEEF)
    assert _lookup(symt, mpu, mem, "f255")[:2] == (True, 255)
    _clear(symt, mpu, mem)
    assert not _lookup(symt, mpu, mem, "f000")[0]
    assert _define(symt, mpu, mem, "g000", 1000)


def test_redefine_changes_width(symt):
    """sym_wide (ZP/ABS), scope byte bit 7: per entry, and a redefinition
    replaces it."""
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    _define(symt, mpu, mem, "zpvar", 0x00FB, wide=0)
    _define(symt, mpu, mem, "val", 0x0042, wide=0)
    _define(symt, mpu, mem, "val", 0x0042, wide=1)
    assert _lookup(symt, mpu, mem, "val") == (True, 0x0042, 1)
    assert _lookup(symt, mpu, mem, "zpvar") == (True, 0x00FB, 0)


class TestDesignGuarantees:
    """Tests that pin down documented design decisions."""

    def test_hash_zero_is_valid(self, symt):
        """'uw' hashes to 0.  Must round-trip — hash 0 is not a sentinel."""
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        assert _define(symt, mpu, mem, "uw", 0xBEEF)
        assert _lookup(symt, mpu, mem, "uw")[:2] == (True, 0xBEEF)

    def test_heap_isolation(self, symt):
        """After define, overwriting the source buffer must not affect lookup."""
        mpu, mem = _setup_cpu(symt)
        _clear(symt, mpu, mem)
        addr = _place_name(mem, "victim")
        mem[symt.sym_name] = addr & 0xFF
        mem[symt.sym_name + 1] = (addr >> 8) & 0xFF
        mem[symt.sym_val] = 0x42
        mem[symt.sym_val + 1] = 0x00
        mem[symt.sym_wide] = 0
        _call(mpu, mem, symt.sym_define)
        for i in range(7):
            mem[addr + i] = 0xFF
        assert _lookup(symt, mpu, mem, "victim")[:2] == (True, 0x42)


@pytest.mark.parametrize("port,op", [(0x35, "define"), (0x37, "lookup miss")])
def test_port_restored(symt, port, op):
    """symtab.md § KERNAL banking: sym_define / sym_lookup restore the
    caller's $01 on every exit (kernal_out = 0) — banked out stays out,
    banked in stays in."""
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    assert _define(symt, mpu, mem, "zz", 0x1234)
    mem[SymbolTable(symt._bundle.lbl)["kernal_out"]] = 0
    mem[0x01] = port
    if op == "define":
        _define(symt, mpu, mem, "yy", 1)
    else:
        _lookup(symt, mpu, mem, "nope")
    assert mem[0x01] == port


def test_an_earlier_pass_entry_reads_forward(symt):
    """symtab.md § Pass stamp: sym_define stamps scope bit 6 with sym_stamp;
    sym_lookup reports sym_fwd nonzero iff the entry's stamp differs —
    the value and width kept."""
    s = SymbolTable(_BUNDLE.ensure().lbl)
    stamp, fwd = s["sym_stamp"], s["sym_fwd"]
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    mem[stamp] = 0x40
    assert _define(symt, mpu, mem, "later", 0x1234, wide=1)
    assert _lookup(symt, mpu, mem, "later")[0] and mem[fwd] == 0     # same pass
    mem[stamp] = 0
    assert _lookup(symt, mpu, mem, "later") == (True, 0x1234, 1)
    assert mem[fwd] != 0                    # pass 1, not yet redefined
    assert _define(symt, mpu, mem, "later", 0x1234, wide=1)
    _lookup(symt, mpu, mem, "later")
    assert mem[fwd] == 0                    # re-stamped by pass 1


def test_define_reports_a_name_defined_in_this_pass(symt):
    """symtab.md § sym_define: sym_fwd = 0 after a define iff the name was
    already defined with this sym_stamp (a duplicate, which asm_src
    reports); nonzero for a new name and for an earlier pass's entry.
    The value is stored either way."""
    s = SymbolTable(_BUNDLE.ensure().lbl)
    stamp, fwd = s["sym_stamp"], s["sym_fwd"]
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    mem[stamp] = 0x40                       # pass 0
    mem[fwd] = 0
    assert _define(symt, mpu, mem, "loop", 0x1000)
    assert mem[fwd] != 0                    # new
    assert _define(symt, mpu, mem, "LOOP", 0x2000)
    assert mem[fwd] == 0                    # again in pass 0 (case folded)
    mem[stamp] = 0                          # pass 1
    assert _define(symt, mpu, mem, "loop", 0x1000)
    assert mem[fwd] != 0                    # pass 0's entry: not a duplicate
    assert _define(symt, mpu, mem, "loop", 0x3000)
    assert mem[fwd] == 0                    # again in pass 1
    assert _lookup(symt, mpu, mem, "loop")[:2] == (True, 0x3000)


_HEAP_END = 0xEF00      # SYM_HEAP_END (symtab.md § Name heap)


def test_a_full_heap_refuses_before_writing(symt):
    """symtab.md § Caveats: a name that does not fit below SYM_HEAP_END is
    refused (C=1) before any byte of it is written — nothing at or above
    $EF00 changes, the heap pointer never passes the end, the names
    before it are still found, and a short name still fits."""
    mpu, mem = _setup_cpu(symt)
    _clear(symt, mpu, mem)
    mem[_HEAP_END:_HEAP_END + 0x100] = b"\xa5" * 0x100
    names = []
    for i in range(200):
        name = f"n{i:03d}" + "x" * 34          # 38 chars + NUL
        if not _define(symt, mpu, mem, name, i):
            refused = name
            break
        names.append(name)
    else:
        pytest.fail("heap never reported full")
    assert len(names) == (_HEAP_END - 0xE600) // 39     # 2304-byte heap
    assert mem[_HEAP_END:_HEAP_END + 0x100] == b"\xa5" * 0x100
    heap = SymbolTable(symt._bundle.lbl)["_st_heap"]
    assert mem[heap] | mem[heap + 1] << 8 <= _HEAP_END
    for i in (0, len(names) - 1):
        assert _lookup(symt, mpu, mem, names[i])[:2] == (True, i)
    assert not _lookup(symt, mpu, mem, refused)[0]
    assert _define(symt, mpu, mem, "ab", 0x1234)        # 3 bytes left: "ab" + NUL
    assert _lookup(symt, mpu, mem, "ab")[:2] == (True, 0x1234)
