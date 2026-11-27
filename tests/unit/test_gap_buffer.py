"""test_gap_buffer.py — Tier-U unit tests for gap_buffer.s (L3).

Owner: doc/modules/gap_buffer.md

Contract source: [doc/modules/gap_buffer.md](../../doc/modules/gap_buffer.md).

Gap-buffer primitives are pure data-structure operations; they run at
Tier U against a bundle that links real zp + strings + mem + symtab +
gap_buffer (no behavioural mocks).  The tests check the interface — the
text read back, the line count, the dirty flag, the refusals, the
clipboard — not the gap's pointers.

Coverage
--------
Public surface of gap_buffer.s:
  gb_init, ed_ensure_init                       — init / lazy-init
  gb_insert, gb_backspace                       — single-byte edit
  gb_cursor_left, gb_cursor_right, gb_home      — cursor movement
  gb_ensure_room                                — buffer growth
  ed_read_rewind, ed_read_byte, ed_read_line    — sequential reader
  ed_total_lines, clip_base                     — BSS state
  check_buf_end                                 — scan terminator
  gb_clip_copy, gb_delete, gb_clip_put, gb_clip_drop, gb_rev
"""

import pytest

from conftest import make_cpu, push_rts_sentinel, step_until_pc


# ── Helpers ──────────────────────────────────────────────────

_LINE_BUF  = 0x3100   # scratch buffer for ed_read_line output


def _jsr(cpu, mem, addr, a=0, x=0, y=0):
    """JSR to addr and run until RTS returns to the sentinel."""
    cpu.a = a; cpu.x = x; cpu.y = y
    sentinel = push_rts_sentinel(cpu, sentinel=0x01F0)
    cpu.pc = addr
    step_until_pc(cpu, sentinel, max_steps=200_000,
                  what=f"entry=${addr:04X}")


def _insert_text(cpu, mem, gb_syms, text):
    """Seed the gap buffer through gb_insert, byte by byte — the
    product's own insert path (typed keys, load_insert)."""
    _jsr(cpu, mem, gb_syms.ed_ensure_init)
    for ch in text:
        _jsr(cpu, mem, gb_syms.gb_insert,
             a=ch if isinstance(ch, int) else ord(ch))


def _read_back(cpu, mem, gb_syms):
    """Walk the buffer byte-by-byte via ed_read_rewind + ed_read_byte."""
    _jsr(cpu, mem, gb_syms.ed_read_rewind)
    result = []
    for _ in range(10_000):
        _jsr(cpu, mem, gb_syms.ed_read_byte)
        if cpu.a == 0xFF and cpu.x == 0xFF:
            break
        result.append(cpu.a)
    return bytes(result)


def _total_lines(mem, gb_syms):
    return mem[gb_syms.ed_total_lines] | (mem[gb_syms.ed_total_lines + 1] << 8)


def _word(mem, addr):
    return mem[addr] | (mem[addr + 1] << 8)


def _w(mem, addr, val):
    mem[addr], mem[addr + 1] = val & 0xFF, val >> 8


def _gap_lo(mem, gb_syms):
    return _word(mem, gb_syms.gap_lo)


def _gap_hi(mem, gb_syms):
    return _word(mem, gb_syms.gap_hi)


def _buf_base(mem, gb_syms):
    return _word(mem, gb_syms.buf_base)


def _read_one_line(cpu, mem, gb_syms):
    """Call ed_read_line(_LINE_BUF).  Returns (line_bytes, eof_flag)."""
    _jsr(cpu, mem, gb_syms.ed_read_line,
         a=_LINE_BUF & 0xFF, x=(_LINE_BUF >> 8) & 0xFF)
    if cpu.x == 0xFF:
        return b"", True
    length = cpu.a
    return bytes(mem[_LINE_BUF + i] for i in range(length)), False


# ── gb_insert ─────────────────────────────────────────────────

class TestGapBufferInsert:
    """gap_buffer.md § gb_insert: the bytes read back, CR raw (no
    auto-indent — that's editor.s), the line count, the dirty flag."""

    def test_insert_reads_back_and_sets_dirty(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        assert mem[gb_syms.ed_dirty] == 0
        _insert_text(cpu, mem, gb_syms, b"LINE1\rLINE2")
        assert _read_back(cpu, mem, gb_syms) == b"LINE1\rLINE2"
        assert _total_lines(mem, gb_syms) == 2
        assert mem[gb_syms.ed_dirty] != 0

    def test_total_lines_after_insert(self, gb_syms):
        """The empty buffer is one line; each CR adds one."""
        cpu, mem = make_cpu(gb_syms)
        _jsr(cpu, mem, gb_syms.ed_ensure_init)
        assert _total_lines(mem, gb_syms) == 1
        _insert_text(cpu, mem, gb_syms, b"A\rB\rC")
        assert _total_lines(mem, gb_syms) == 3


# ── ed_read_line — sequential line reader ─────────────────────

class TestEdReadLine:
    """ed_read_line reads one line at a time for the assembler."""

    def test_lines_then_eof(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"AAA\r\rCCC")
        _jsr(cpu, mem, gb_syms.ed_read_rewind)
        got = [_read_one_line(cpu, mem, gb_syms) for _ in range(4)]
        assert got == [(b"AAA", False), (b"", False), (b"CCC", False), (b"", True)]

    @pytest.mark.parametrize("n,dropped", [(39, False), (40, True)])
    @pytest.mark.parametrize("cr", [True, False], ids=["cr", "eof"])
    def test_dropped_characters_set_x(self, gb_syms, n, dropped, cr):
        """gap_buffer.md § ed_read_line: at most 39 characters are kept;
        X != 0 exactly when some were dropped — a 39-character line
        fits whole."""
        cpu, mem = make_cpu(gb_syms)
        text = bytes(0x41 + i % 26 for i in range(n))
        _insert_text(cpu, mem, gb_syms, text + (b"\rZ\r" if cr else b""))
        _jsr(cpu, mem, gb_syms.ed_read_rewind)
        line, eof = _read_one_line(cpu, mem, gb_syms)
        assert not eof
        assert line == text[:39]
        assert mem[_LINE_BUF + len(line)] == 0
        assert (cpu.x != 0) == dropped and cpu.x < 0x80
        if cr:                                  # the next line is intact
            assert _read_one_line(cpu, mem, gb_syms) == (b"Z", False)
            assert cpu.x == 0

    def test_eof_calls_are_idempotent(self, gb_syms):
        """§ Partial-result contract: once ed_read_line has returned EOF,
        further calls keep returning EOF and read_ptr stays put."""
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"ONLY\r")
        _jsr(cpu, mem, gb_syms.ed_read_rewind)
        _read_one_line(cpu, mem, gb_syms)           # consume "ONLY"
        assert _read_one_line(cpu, mem, gb_syms)[1] is True
        stable = _word(mem, gb_syms.read_ptr)
        for _ in range(3):
            assert _read_one_line(cpu, mem, gb_syms)[1] is True
            assert _word(mem, gb_syms.read_ptr) == stable


# ── gb_backspace — delete the byte before the gap ─────────────

class TestGbBackspace:

    def test_backspace_deletes_the_byte_before_the_cursor(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"HELLO")
        _jsr(cpu, mem, gb_syms.gb_backspace)
        assert _read_back(cpu, mem, gb_syms) == b"HELL"

    def test_backspace_across_cr_decrements_total_lines(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"A\rB")
        _jsr(cpu, mem, gb_syms.gb_backspace)    # deletes 'B'
        assert _total_lines(mem, gb_syms) == 2
        _jsr(cpu, mem, gb_syms.gb_backspace)    # deletes CR
        assert _total_lines(mem, gb_syms) == 1

    def test_backspace_at_the_start_is_a_noop(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"AB")
        _jsr(cpu, mem, gb_syms.gb_cursor_left)
        _jsr(cpu, mem, gb_syms.gb_cursor_left)
        _jsr(cpu, mem, gb_syms.gb_backspace)
        assert _read_back(cpu, mem, gb_syms) == b"AB"


# ── gb_cursor_left / gb_cursor_right ──────────────────────────

class TestGbCursorMove:
    """The cursor moves keep the text, at either end too."""

    def test_moves_keep_the_text(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"ABCD")
        for name in ("gb_cursor_left", "gb_cursor_left", "gb_cursor_right"):
            _jsr(cpu, mem, gb_syms.s[name])
            assert _read_back(cpu, mem, gb_syms) == b"ABCD"

    def test_moves_past_the_ends_are_noops(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"AB")
        _jsr(cpu, mem, gb_syms.gb_cursor_right)     # at the end
        assert _read_back(cpu, mem, gb_syms) == b"AB"
        for _ in range(3):                          # past the start
            _jsr(cpu, mem, gb_syms.gb_cursor_left)
        assert _read_back(cpu, mem, gb_syms) == b"AB"
        _jsr(cpu, mem, gb_syms.gb_insert, a=ord("X"))
        assert _read_back(cpu, mem, gb_syms) == b"XAB"


# ── gb_home — to the start of the cursor's line ──────────────

class TestGbHome:

    def test_single_line_home_goes_to_buf_base(self, gb_syms):
        """With no CR before the cursor, gb_home walks back to buf_base;
        a second gb_home stays there."""
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"ABC")
        for _ in range(2):
            _jsr(cpu, mem, gb_syms.gb_home)
            assert _gap_lo(mem, gb_syms) == _buf_base(mem, gb_syms)
        assert _read_back(cpu, mem, gb_syms) == b"ABC"

    def test_multi_line_home_stops_after_cr(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"LINE1\rLINE2")
        _jsr(cpu, mem, gb_syms.gb_home)
        assert _gap_lo(mem, gb_syms) == _buf_base(mem, gb_syms) + 6    # 'L' of LINE2
        assert _read_back(cpu, mem, gb_syms) == b"LINE1\rLINE2"

    def test_home_keeps_ed_tmp(self, gb_syms):
        """gb_home clobbers A and Y only: ed_tmp survives the walk."""
        cpu, mem = make_cpu(gb_syms)
        _insert_text(cpu, mem, gb_syms, b"LINE1\rLINE2")
        _w(mem, gb_syms.s["ed_tmp"], 0xBEEF)
        _jsr(cpu, mem, gb_syms.gb_home)
        assert _word(mem, gb_syms.s["ed_tmp"]) == 0xBEEF


# ── growth and the full buffer ────────────────────────────────

class TestGbEnsureRoom:

    def test_growth_preserves_content(self, gb_syms):
        """Two growth rounds (more than $100 bytes) keep the text."""
        cpu, mem = make_cpu(gb_syms)
        payload = bytes(range(0x20, 0x7F)) * 3
        _insert_text(cpu, mem, gb_syms, payload)
        assert _read_back(cpu, mem, gb_syms) == payload


class TestGbInsertFull:
    """gap_buffer.md § gb_insert: on a full buffer the byte is discarded,
    C = 0, nothing written past the gap and the buffer not moved."""

    def test_full_buffer_refuses_the_byte(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _jsr(cpu, mem, gb_syms.ed_ensure_init)
        floor = gb_syms.BUF_FLOOR
        mem[floor:floor + 4] = [0x41, 0x42, 0x00, 0x0D]   # "AB" | 1-byte gap | CR
        for sym, val in ((gb_syms.buf_base, floor), (gb_syms.s["clip_base"], floor),
                         (gb_syms.gap_lo, floor + 2), (gb_syms.gap_hi, floor + 3)):
            _w(mem, sym, val)
        _jsr(cpu, mem, gb_syms.gb_insert, a=0x58)          # X fills the gap
        assert cpu.p & 0x01
        _jsr(cpu, mem, gb_syms.gb_insert, a=0x59)          # Y: no room
        assert cpu.p & 0x01 == 0
        assert _gap_lo(mem, gb_syms) == floor + 3
        assert bytes(mem[floor:floor + 4]) == b"ABX\r"
        assert _buf_base(mem, gb_syms) == floor


# ── gb_init leaf contract (testing.md Principle 17) ───────────

class TestGbInitLeaf:
    """`gb_init` must be a pure leaf: no contact with the symbol table,
    so cold init may call `ed_ensure_init` before `sym_clear` has set
    `_st_heap` (doc/TODO.md § Bugs — Cold-init silently faults: a tail
    call to `update_workend` wrote "workend" over `$0000-$0007`)."""

    def test_gb_init_does_not_touch_zp_lo_with_zero_st_heap(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        canary = bytes([0xA5] * 8)
        mem[0:8] = canary
        _w(mem, gb_syms._st_heap, 0)                       # pre-`sym_clear` state
        _jsr(cpu, mem, gb_syms.gb_init)
        assert bytes(mem[i] for i in range(8)) == canary


# ── define_ws_syms / update_workend ───────────────────────────

class TestWorkspaceSymbols:
    """README: `workstart` = $0800, `workend` = buf_base − 1, following
    the buffer's growth."""

    def _lookup(self, cpu, mem, gb_syms, name_ptr):
        _w(mem, gb_syms.sym_name, name_ptr)
        _jsr(cpu, mem, gb_syms.sym_lookup)
        assert not cpu.p & 0x01, "symbol not found"
        return _word(mem, gb_syms.sym_val)

    def _setup(self, gb_syms):
        cpu, mem = make_cpu(gb_syms)
        _jsr(cpu, mem, gb_syms.sym_clear)
        _jsr(cpu, mem, gb_syms.ed_ensure_init)
        _jsr(cpu, mem, gb_syms.define_ws_syms)
        return cpu, mem

    def test_define_ws_syms_registers_workstart_and_workend(self, gb_syms):
        cpu, mem = self._setup(gb_syms)
        assert self._lookup(cpu, mem, gb_syms, gb_syms.s_workstart) == 0x0800
        assert self._lookup(cpu, mem, gb_syms, gb_syms.s_workend) == \
            (_buf_base(mem, gb_syms) - 1) & 0xFFFF

    def test_update_workend_tracks_growth(self, gb_syms):
        cpu, mem = self._setup(gb_syms)
        initial = self._lookup(cpu, mem, gb_syms, gb_syms.s_workend)
        _insert_text(cpu, mem, gb_syms, b"X")              # the first insert grows
        after = self._lookup(cpu, mem, gb_syms, gb_syms.s_workend)
        assert after == (_buf_base(mem, gb_syms) - 1) & 0xFFFF
        assert after < initial


# ── check_buf_end ─────────────────────────────────────────────

class TestBufferBoundsState:

    @pytest.mark.parametrize("off,past", [(-1, 0), (0, 1), (1, 1)])
    def test_check_buf_end(self, gb_syms, off, past):
        """C=1 at or past BUF_END, C=0 below it."""
        cpu, mem = make_cpu(gb_syms)
        _w(mem, gb_syms.s["ed_scr"], gb_syms.BUF_END + off)
        _jsr(cpu, mem, gb_syms.check_buf_end)
        assert cpu.p & 1 == past


# ── The clipboard below the text (gap_buffer.md § The clipboard below the
# text, § gb_clip_copy …; editor.md § Clipboard and line moves) ───────

class Gap:
    """The bundle's buffer, read straight from memory: the text (pre-gap
    + post-gap) and the clipboard [clip_base, buf_base)."""

    def __init__(self, gb_syms):
        self.g = gb_syms
        self.cpu, self.mem = make_cpu(gb_syms)
        self.clip_base = gb_syms.s["clip_base"]
        _jsr(self.cpu, self.mem, gb_syms.ed_ensure_init)

    def call(self, name, n=None, carry=None, a=0, x=0):
        if n is not None:
            _w(self.mem, self.g.s["ed_tmp"], n)
        if carry is not None:
            self.cpu.p = (self.cpu.p & ~1) | carry
        _jsr(self.cpu, self.mem, self.g.s[name], a=a, x=x)
        return self.cpu.p & 1

    def text(self):
        m, g = self.mem, self.g
        return bytes(m[_buf_base(m, g):_gap_lo(m, g)]) + bytes(m[_gap_hi(m, g):g.BUF_END])

    def clip(self):
        lo = _word(self.mem, self.clip_base)
        assert lo <= _buf_base(self.mem, self.g)
        return bytes(self.mem[lo:_buf_base(self.mem, self.g)])

    def insert(self, text):
        _insert_text(self.cpu, self.mem, self.g, text)

    def left(self, k=1):
        for _ in range(k):
            _jsr(self.cpu, self.mem, self.g.gb_cursor_left)

    def right(self, k=1):
        for _ in range(k):
            _jsr(self.cpu, self.mem, self.g.gb_cursor_right)

    def layout(self, base, pre, clip, post):
        """A state laid out in memory: the clipboard below `base` (buf_base),
        the pre-gap text from it, the post-gap text up to BUF_END."""
        m, g = self.mem, self.g
        m[base - len(clip):base] = clip
        m[base:base + len(pre)] = pre
        end = g.BUF_END
        m[end - len(post):end] = post
        _w(m, self.clip_base, base - len(clip))
        _w(m, g.buf_base, base)
        _w(m, g.gap_lo, base + len(pre))
        _w(m, g.gap_hi, end - len(post))
        _w(m, g.ed_total_lines, (pre + post).count(b"\r") + 1)


class TestClipboard:

    def test_copy_takes_the_bytes_before_the_cursor(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"AB\rCD\rEF")
        b.left(2)                                   # after "CD\r"
        b.mem[gb_syms.ed_dirty] = 0
        assert b.call("gb_clip_copy", n=3, carry=0) == 1
        assert b.clip() == b"CD\r" and b.text() == b"AB\rCD\rEF"
        assert b.mem[gb_syms.ed_dirty] == 0

    def test_copy_with_c_adds_a_cr(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"AB\rEF")
        assert b.call("gb_clip_copy", n=2, carry=1) == 1
        assert b.clip() == b"EF\r" and b.text() == b"AB\rEF"

    def test_copy_drops_the_old_clipboard(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"ONE\rTWO\r")
        b.call("gb_clip_copy", n=4, carry=0)
        b.left(4)
        b.call("gb_clip_copy", n=4, carry=0)
        assert b.clip() == b"ONE\r"

    def test_copy_below_the_floor_is_refused(self, gb_syms):
        b = Gap(gb_syms)
        base = gb_syms.BUF_FLOOR + 0x100
        b.layout(base, b"P" * 300, b"OLD", b"Q\r")
        assert b.call("gb_clip_copy", n=257, carry=0) == 0
        assert b.clip() == b"OLD"
        assert b.call("gb_clip_copy", n=256, carry=0) == 1
        assert b.clip() == b"P" * 256

    def test_delete_removes_the_bytes_before_the_cursor(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"AB\rCD\rEF")
        b.left(2)
        lines = _total_lines(b.mem, gb_syms)
        b.mem[gb_syms.ed_dirty] = 0
        b.call("gb_delete", n=3)
        assert b.text() == b"AB\rEF"
        assert _total_lines(b.mem, gb_syms) == lines - 1
        assert b.mem[gb_syms.ed_dirty] == 1

    def test_put_inserts_the_clipboard_and_keeps_it(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"AB\rCD\r")
        assert b.call("gb_clip_put") == 0           # an empty clipboard: refused
        b.call("gb_clip_copy", n=3, carry=0)       # "CD\r"
        b.left(6)
        lines = _total_lines(b.mem, gb_syms)
        assert b.call("gb_clip_put") == 1
        assert b.call("gb_clip_put") == 1
        assert b.text() == b"CD\rCD\rAB\rCD\r" and b.clip() == b"CD\r"
        assert _total_lines(b.mem, gb_syms) == lines + 2

    def test_put_without_room_changes_nothing(self, gb_syms):
        b = Gap(gb_syms)
        floor = gb_syms.BUF_FLOOR
        b.layout(floor + 3, b"AB", b"XYZ", b"C" * (gb_syms.BUF_END - floor - 3 - 2 - 2))
        assert _gap_hi(b.mem, gb_syms) - _gap_lo(b.mem, gb_syms) == 2
        before = b.text()
        assert b.call("gb_clip_put") == 0
        assert b.text() == before and b.clip() == b"XYZ"

    def test_growth_carries_it_below_the_text(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"KEEP\r")
        b.call("gb_clip_copy", n=5, carry=0)
        base = _buf_base(b.mem, gb_syms)
        b.insert(b"Q" * 300)                        # past the gap: growth
        assert _buf_base(b.mem, gb_syms) < base
        assert b.clip() == b"KEEP\r" and b.text() == b"KEEP\r" + b"Q" * 300

    def test_cursor_moves_and_deletes_never_touch_it(self, gb_syms):
        b = Gap(gb_syms)
        text = b"".join(b"L%02d\r" % k for k in range(30))
        b.insert(text)
        b.left(60)
        b.call("gb_clip_copy", n=8, carry=0)
        b.right(60)
        b.left(120)
        b.right(90)
        for _ in range(5):
            _jsr(b.cpu, b.mem, gb_syms.gb_backspace)
        assert b.clip() == b"L13\rL14\r"
        assert b.text() == text[:85] + text[90:]

    def test_an_insert_drops_it_the_document_wins(self, gb_syms):
        """At the floor, the clipboard keeping the buffer from growing: an
        insert drops it and the buffer grows into its bytes."""
        b = Gap(gb_syms)
        floor = gb_syms.BUF_FLOOR
        base = floor + 0x100
        b.layout(base, b"AB", b"K" * 10, b"C" * (gb_syms.BUF_END - base - 2))
        assert _gap_hi(b.mem, gb_syms) == _gap_lo(b.mem, gb_syms)     # gap empty
        _jsr(b.cpu, b.mem, gb_syms.gb_insert, a=ord("W"))
        assert b.cpu.p & 1 == 1
        assert b.clip() == b""
        assert b.text().startswith(b"ABW")

    def test_without_a_clipboard_at_the_floor_the_insert_is_refused(self, gb_syms):
        b = Gap(gb_syms)
        floor = gb_syms.BUF_FLOOR
        b.layout(floor, b"AB", b"", b"C" * (gb_syms.BUF_END - floor - 2))
        _jsr(b.cpu, b.mem, gb_syms.gb_insert, a=ord("V"))
        assert b.cpu.p & 1 == 0

    def test_the_reader_and_line_count_never_see_it(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"AB\rCD\r")
        b.call("gb_clip_copy", n=3, carry=0)
        assert _read_back(b.cpu, b.mem, gb_syms) == b"AB\rCD\r"
        assert _total_lines(b.mem, gb_syms) == 3

    def test_drop_and_init_empty_it(self, gb_syms):
        b = Gap(gb_syms)
        b.insert(b"AB\r")
        b.call("gb_clip_copy", n=3, carry=0)
        b.call("gb_clip_drop")
        assert b.clip() == b""
        b.call("gb_clip_copy", n=3, carry=0)
        b.call("gb_init")
        assert b.clip() == b""


class TestGbRev:
    """gb_rev reverses the text before the gap from save_ptr up to the end
    in A/X (the swaps' tool)."""

    @pytest.mark.parametrize("n", [0, 1, 300])
    def test_rev(self, gb_syms, n):
        b = Gap(gb_syms)
        text = bytes(0x41 + k % 26 for k in range(310))
        b.insert(text)
        start = _buf_base(b.mem, gb_syms) + 3
        _w(b.mem, gb_syms.s["read_ptr"], start)
        b.call("gb_rev", a=(start + n) & 0xFF, x=(start + n) >> 8)
        assert b.text() == text[:3] + text[3:3 + n][::-1] + text[3 + n:]
