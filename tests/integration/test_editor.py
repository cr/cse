"""
test_editor.py — ASM-level editor tests via C64Emu.

Owner: doc/modules/editor.md

Tests the real editor.s code (gap buffer, insert, read-back, line reader)
against the production binary.  Replaces the Python mirror anti-pattern.

Requires: build/debug/6510/cse.prg (auto-built by the cse_prg fixture).
"""

import pytest
from c64emu import C64Emu


def make_emu(cse_prg):
    """Fresh C64Emu with the 6510 PRG loaded + editor initialized."""
    prg, map_path = cse_prg
    emu = C64Emu()
    emu.load_prg(prg, map_path)
    emu.init_cse(editor=True)
    return emu


def insert_text(emu, text):
    """Insert a PETSCII string into the editor gap buffer."""
    emu.insert_text(text)


def read_back(emu):
    """Read the entire gap buffer content via ed_read_rewind + ed_read_byte."""
    emu.jsr(emu.sym("ed_read_rewind"))
    result = []
    for _ in range(10000):
        emu.jsr(emu.sym("ed_read_byte"))
        if emu.a == 0xFF and emu.x == 0xFF:
            break
        result.append(emu.a)
    return bytes(result)


def total_lines(emu):
    """Read ed_total_lines (16-bit)."""
    addr = emu.sym("ed_total_lines")
    return emu.memory[addr] | (emu.memory[addr + 1] << 8)


# ── Gap buffer: insert + read back ─────────────────────────────────────────
#
# The insert/read-back tests are in tests/unit/test_gap_buffer.py.  They
# exercise pure gap-buffer primitives (gb_insert, ed_read_byte, ed_total_lines,
# ed_dirty) that now live in gap_buffer.s (L3) and bundle-test at
# Tier U against real zp + strings + mem + symtab — no C64Emu, no
# full PRG.  Same coverage, ~50x faster per test.  See
# doc/testing.md § Principle 9 Pattern B (subsumed).


# ── Smart indent (ed_handle_key RETURN) ───────────────────────────────────

def type_keys(emu, keys):
    """Feed keystrokes through ed_handle_key one at a time."""
    for ch in keys:
        code = ch if isinstance(ch, int) else ord(ch)
        emu.jsr(emu.sym("ed_handle_key"), a=code)


class TestSmartIndent:
    """Smart indent: BOL early-out, strip tabs around cursor, colon strips line."""

    # ── Normal RETURN (end of line) ──

    def test_return_eol(self, cse_prg):
        """RETURN at end of instruction line → CR + tab."""
        emu = make_emu(cse_prg)
        type_keys(emu, b"LDA #1")
        type_keys(emu, b"\r")
        assert read_back(emu) == b"LDA #1\r\xa0"

    # ── BOL early-out: just CR, no tab ──

    def test_return_bol_before_label(self, cse_prg):
        """RETURN at col 0 before label → just CR, label stays put."""
        emu = make_emu(cse_prg)
        insert_text(emu, b"MAIN:")
        type_keys(emu, [0x13])  # HOME
        type_keys(emu, b"\r")
        assert read_back(emu) == b"\rMAIN:"

    def test_return_bol_empty(self, cse_prg):
        """RETURN on empty line at col 0 → just CR."""
        emu = make_emu(cse_prg)
        type_keys(emu, b"\r")
        assert read_back(emu) == b"\r"

    # ── Strip tabs around cursor on split ──

    def test_split_strips_left_tab(self, cse_prg):
        """Split after gutter: left tab stripped, new line gets tab."""
        emu = make_emu(cse_prg)
        insert_text(emu, b"\xa0RTS")
        type_keys(emu, [0x13])  # HOME
        type_keys(emu, [0x1D])  # RIGHT over tab
        type_keys(emu, b"\r")
        assert read_back(emu) == b"\r\xa0RTS"

    # ── Smart colon: strips leading tab on keystroke ──

    def test_colon_in_comment_no_strip(self, cse_prg):
        """Typing ':' at EOL after ';' does NOT strip gutter."""
        emu = make_emu(cse_prg)
        type_keys(emu, [0xA0])
        type_keys(emu, b"; NOTE:")
        # Semicolon in line → colon is in a comment, gutter stays
        assert read_back(emu)[:1] == b"\xa0"

    def test_colon_mid_line_no_strip(self, cse_prg):
        """Typing ':' mid-line does NOT strip gutter."""
        emu = make_emu(cse_prg)
        type_keys(emu, [0xA0])       # tab
        type_keys(emu, b"LDA #")
        # Now insert content AFTER cursor position via raw insert
        insert_text(emu, b"00")
        # Move left to be before "00"
        type_keys(emu, [0x9D, 0x9D])  # LEFT LEFT
        # Type colon here (mid-line, not EOL)
        type_keys(emu, b":")
        # Gutter should still be there — colon is not at EOL
        assert read_back(emu)[:1] == b"\xa0"

    def test_colon_at_return(self, cse_prg):
        """RETURN after colon: label at col 0, new line gets tab."""
        emu = make_emu(cse_prg)
        type_keys(emu, [0xA0])  # tab (sets ed_cur_col = TAB_WIDTH)
        type_keys(emu, b"MAIN:")
        type_keys(emu, b"\r")
        assert read_back(emu) == b"MAIN:\r\xa0"



# ── Two tab characters (editor.md § Tab character, v1.1) ───────────────────
#
# $A0 (SHIFT+SPACE) and $09 (the MEGA65's TAB; on the C64 from a loaded
# file) are both tabs: each key inserts itself through the TAB path, and
# widths, cursor, rendering, DEL and smart indent treat them alike.  The
# editor itself writes $A0 only (RETURN's gutter tab).

def col(emu):
    return emu.memory[emu.sym("ed_cur_col")]


@pytest.mark.parametrize("tab", [0xA0, 0x09], ids=["a0", "09"])
class TestTwoTabs:

    def test_the_key_inserts_itself_to_the_next_stop(self, cse_prg, tab):
        emu = make_emu(cse_prg)
        type_keys(emu, b"X" + bytes([tab]) + b"Y")
        assert read_back(emu) == b"X" + bytes([tab]) + b"Y"
        assert col(emu) == 9
        assert emu.screen_text(0).startswith("x       y")      # the gap to the stop

    def test_right_and_del_cross_it_in_one_step(self, cse_prg, tab):
        emu = make_emu(cse_prg)
        insert_text(emu, bytes([tab]) + b"A")
        type_keys(emu, [0x13, 0x1D])            # HOME, RIGHT over the tab
        assert col(emu) == 8
        type_keys(emu, [0x14])                  # DEL: the tab goes
        assert read_back(emu) == b"A" and col(emu) == 0

    def test_colon_strips_it_as_the_gutter(self, cse_prg, tab):
        emu = make_emu(cse_prg)
        type_keys(emu, bytes([tab]) + b"LOOP:")
        assert read_back(emu) == b"LOOP:"

    def test_a_split_strips_it_and_the_new_line_gets_a0(self, cse_prg, tab):
        emu = make_emu(cse_prg)
        type_keys(emu, b"LOOP:" + bytes([tab]) + b"RTS")
        type_keys(emu, [0x13] + [0x1D] * 5)     # HOME, past "LOOP:"
        type_keys(emu, b"\r")
        assert read_back(emu) == b"LOOP:\r\xa0RTS"


# ── ed_new — reset buffer ──────────────────────────────────────────────────

class TestEdNew:
    """ed_new clears the buffer and resets state."""

    def test_new_clears_content_lines_and_dirty(self, cse_prg):
        emu = make_emu(cse_prg)
        insert_text(emu, b"SOME TEXT\rLINE2")
        emu.jsr(emu.sym("ed_new"))
        assert total_lines(emu) == 1
        assert read_back(emu) == b""
        assert emu.memory[emu.sym("ed_dirty")] == 0


# ── enter_editor smart-indent seed ────────────────────────────────────────

class TestEnterEditorSeed:
    """The smart-indent seed in enter_editor inserts a single $A0
    (tab) byte only when the buffer is **truly empty**.  Empty
    means both halves of the gap-buffer envelope are at their
    init positions — no content before the gap (`gap_lo ==
    buf_base`) AND no content after (`gap_hi == BUF_END`).

    Pre-fix bug (TODO.md): only the first half was checked.  After
    `l NAME` (load source), the cursor is rewound to the start so
    `gap_lo == buf_base` even though the loaded source lives in
    `[gap_hi, BUF_END)`.  enter_editor's emptiness test fired
    spuriously and inserted a leading tab into the loaded file.
    """

    def test_seed_on_truly_empty_buffer(self, cse_prg):
        """Empty buffer + enter_editor → exactly one $A0 byte
        seeded, ed_cur_col = TAB_WIDTH, ed_dirty stays 0."""
        emu = make_emu(cse_prg)
        # Buffer is empty after init_cse(editor=True).
        emu.jsr(emu.sym("enter_editor"))
        assert read_back(emu) == b"\xa0"
        # Smart indent leaves ed_dirty=0 (seed is not a user edit).
        assert emu.memory[emu.sym("ed_dirty")] == 0

    def test_no_seed_when_loaded_buffer_at_start(self, cse_prg):
        """Loaded source + cursor rewound to start → enter_editor
        must NOT insert a tab.  Simulates the post-`l` state where
        gap_lo == buf_base but content lives in [gap_hi, BUF_END)."""
        emu = make_emu(cse_prg)
        text = b"LOADED\rTEXT"
        insert_text(emu, text)
        for _ in text:                         # rewound, as ed_load_source leaves it
            emu.jsr(emu.sym("gb_cursor_left"))
        emu.jsr(emu.sym("enter_editor"))
        assert read_back(emu) == text, "no leading $A0"
        emu.jsr(emu.sym("leave_editor"))       # the cursor at the end: no seed either
        for _ in text:
            emu.jsr(emu.sym("gb_cursor_right"))
        emu.jsr(emu.sym("enter_editor"))
        assert read_back(emu) == text


# ── ed_read_line — sequential line reader ──────────────────────────────────
#
# The ed_read_line tests (all 7 cases + the 4 Principle-13 position-
# pinning tests) are in tests/unit/test_gap_buffer.py.  ed_read_line is pure gap-buffer traversal
# (no screen, no KERNAL) and now lives in gap_buffer.s (L3); the tests
# run against the Tier U gap_buffer bundle instead of the full PRG via
# C64Emu.  Same coverage, ~50x faster per test.  See doc/testing.md
# § Principle 9 Pattern B (subsumed).


# ── Buffer-overflow safety ─────────────────────────────────────────────────
#
# The gap buffer can grow downward by paging buf_base (gb_ensure_room),
# but only as far as BUF_FLOOR.  Once buf_base hits the floor and the
# gap is empty, gb_insert returns C=0.  The keystrokes that insert
# (printable, TAB, RETURN, INS) are then refused; the load's path is
# TestEdDiskOnADrive::test_load_too_large_returns_2_and_an_empty_buffer.

class TestBufferOverflow:
    """The keystroke path refuses cleanly on a full buffer."""

    # BUF_FLOOR is page-aligned just above the LOADER region; the
    # production layout pins it at $1400 (compute_layout.py).  The
    # gb_ensure_room check is `cmp #>BUF_FLOOR+1` so any buf_base.hi
    # ≤ $14 triggers the no-room branch.
    BUF_FLOOR = 0x1400

    @staticmethod
    def _force_full(emu):
        """Directly poke gap-buffer pointers to a known-full state:
        buf_base pinned at BUF_FLOOR (gb_ensure_room can't page down)
        and gap_lo == gap_hi (gap exhausted).  Far faster than
        filling via 30K+ gb_insert calls in emulation."""
        floor_lo = TestBufferOverflow.BUF_FLOOR & 0xFF
        floor_hi = (TestBufferOverflow.BUF_FLOOR >> 8) & 0xFF
        for sym in ("buf_base", "clip_base", "gap_lo", "gap_hi"):   # no clipboard
            addr = emu.sym(sym)
            emu.memory[addr]     = floor_lo
            emu.memory[addr + 1] = floor_hi
        # Cursor at the (now empty) start of the only line so the
        # line-width pre-checks in ed_handle_key pass and we reach
        # gb_insert.
        emu.memory[emu.sym("ed_cur_col")] = 0
        cur_line = emu.sym("ed_cur_line")
        emu.memory[cur_line]     = 0
        emu.memory[cur_line + 1] = 0
        # Plant a CR at gap_hi so cursor_line_vwidth returns 0 (current
        # line is empty).  Otherwise random bytes between gap_hi and
        # BUF_END could push line_vwidth above the 39-col cap, making
        # the line-width pre-check refuse the keystroke for the wrong
        # reason — the real test is whether the gb_insert C=0 carry is
        # honoured.
        emu.memory[TestBufferOverflow.BUF_FLOOR] = 0x0D       # CR
        # Sanity: a probe gb_insert must report C=0 (full).
        emu.jsr(emu.sym("gb_insert"), a=ord('?'))
        assert not emu.carry, "_force_full: gb_insert unexpectedly succeeded"

    @pytest.mark.parametrize("key", [ord("A"), 0xA0, 0x0D, 0x94],
                             ids=["printable", "tab", "return", "ins"])
    def test_full_buffer_refuses_the_key(self, cse_prg, key):
        """editor.md § Buffer-full refuse: gb_insert's C = 0 refuses the
        key — one blip, the buffer, the column and the line as before
        (they drifted from the buffer when the carry was ignored)."""
        ed = C64Ed(cse_prg)
        TestBufferOverflow._force_full(ed.emu)
        before = (ed.buffer(), ed.cell("ed_cur_col"), ed.word("ed_cur_line"))
        assert ed.press(bytes([key])) == 1
        assert (ed.buffer(), ed.cell("ed_cur_col"), ed.word("ed_cur_line")) == before

    def test_return_with_one_byte_of_room_opens_line_without_indent(self, cse_prg):
        """RETURN mid-content with room for the CR but not the gutter
        tab: the CR lands, the indent does not, so the cursor is at
        column 0 of the new line — ed_cur_col matches the buffer."""
        emu = make_emu(cse_prg)
        floor = TestBufferOverflow.BUF_FLOOR
        for sym, val in (("buf_base", floor), ("clip_base", floor),   # no clipboard
                         ("gap_lo", floor + 2), ("gap_hi", floor + 3)):
            emu.write_word(emu.sym(sym), val)
        emu.memory[floor:floor + 4] = b"AB\x00\r"   # "AB" | 1-byte gap | CR
        emu.memory[emu.sym("ed_cur_col")] = 2
        emu.write_word(emu.sym("ed_cur_line"), 0)
        emu.write_word(emu.sym("ed_top_line"), 0)
        emu.write_word(emu.sym("ed_top_ptr"), floor)
        type_keys(emu, b"\r")
        gap_lo = emu.read_word(emu.sym("gap_lo"))
        assert gap_lo == floor + 3 and emu.memory[floor + 2] == 0x0D
        assert emu.read_word(emu.sym("ed_cur_line")) == 1
        assert emu.memory[emu.sym("ed_cur_col")] == 0, \
            "the tab did not fit: the cursor is at column 0"


# ── leave_editor (editor.md § Mode switching) ──────────────────────────────

ST_REPL, ST_EDIT = 1, 2


class TestLeaveEditor:
    """leave_editor restores the REPL screen verbatim and the REPL
    cursor, and sets state = ST_REPL."""

    def test_round_trip_restores_repl_screen_and_cursor(self, cse_prg):
        emu = make_emu(cse_prg)
        for i in range(1000):
            emu.memory[0x0400 + i] = (i * 7) & 0x7F
        repl_screen = [emu.memory[0x0400 + i] for i in range(1000)]
        emu.set_cursor(17, 23)
        emu.jsr(emu.sym("enter_editor"))
        assert emu.memory[emu.sym("state")] == ST_EDIT
        type_keys(emu, b"LDA #1")                  # the editor draws over it
        emu.jsr(emu.sym("leave_editor"))
        assert [emu.memory[0x0400 + i] for i in range(1000)] == repl_screen
        assert (emu.memory[0xD6], emu.memory[0xD3]) == (17, 23)
        assert emu.memory[emu.sym("state")] == ST_REPL


class TestReplScreenSave:
    """The REPL screen save is the RAM under the I/O, $D000-$D3E7,
    written and read by copy_1000 with $01 = $34 and put back after
    (editor.md § Mode switching; memory_design.md § Banked layout)."""

    @staticmethod
    def _fill(emu):
        for i in range(1000):
            emu.memory[0x0400 + i] = (i * 7 + 3) & 0x7F
        return [emu.memory[0x0400 + i] for i in range(1000)]

    def test_the_save_lands_under_the_io_not_in_its_registers(self, cse_prg):
        emu = make_emu(cse_prg)
        repl = self._fill(emu)
        io = list(emu._mem.io[:0x3E8])
        kbss = emu._mem.ram[0xEF00:0xEF93]          # COLD_ZP, ED_PROMPT, UNDO_REC
        emu.set_cursor(12, 0)
        emu.jsr(emu.sym("enter_editor"))
        assert emu._mem.ram[0xD000:0xD3E8] == repl
        assert list(emu._mem.io[:0x3E8]) == io, "the VIC and SID untouched"
        assert emu._mem.ram[0xEF00:0xEF93] == kbss
        assert emu.memory[0x01] == 0x36, "$01 put back"

    @pytest.mark.parametrize("cy, src", [(24, 22), (1, 0)])
    def test_context_rows_are_the_two_repl_rows_above_the_cursor(
            self, cse_prg, cy, src):
        """Rows 23-24 show REPL rows max(0, cy - 2) and the next, taken
        from the screen; with the cursor on row 24 the copy overlaps
        its source (rows 22-23 to 23-24), on row 1 it starts at row 0."""
        emu = make_emu(cse_prg)
        for r in range(25):
            for c in range(40):
                emu.memory[0x0400 + r * 40 + c] = (r * 3 + c) & 0x3F
        want = [emu.memory[0x0400 + src * 40 + i] for i in range(80)]
        emu.set_cursor(cy, 0)
        emu.jsr(emu.sym("enter_editor"))
        assert [emu.memory[0x0400 + 920 + i] for i in range(80)] == want

    def test_rows_below_the_source_are_blank(self, cse_prg):
        """No clear before the render: ed_render pads every row 0-21."""
        emu = make_emu(cse_prg)
        for i in range(1000):
            emu.memory[0x0400 + i] = 0x01             # 'a' everywhere
        emu.jsr(emu.sym("enter_editor"))
        for r in range(1, 22):
            row = [emu.memory[0x0400 + r * 40 + c] for c in range(40)]
            assert row == [0x20] * 40, f"row {r}"
        assert all(emu.memory[0x0400 + c] & 0x7F == 0x20 for c in range(40))


# ── ed_save_source / ed_load_source return codes (editor.md § File I/O) ────
#
# Without a drive C64Emu models an empty serial bus (testing.md § C64Emu),
# so the disk-error paths run for real; with attach_drive() a virtual 1541
# delivers the bytes (§ Virtual IEC drives) for the success paths and for
# code 2 (file too large).

_NAME = 0x3800


def _set_name(emu, name=b"SRC"):
    for i, c in enumerate(name + b"\0"):
        emu.memory[_NAME + i] = c
    emu.memory[emu.sym("cur_device")] = 8


class TestEdDiskErrors:

    def test_save_with_no_drive_returns_1_and_keeps_buffer_dirty(self, cse_prg):
        emu = make_emu(cse_prg)
        insert_text(emu, b"\xa0NOP\r")
        emu.memory[emu.sym("ed_dirty")] = 1
        _set_name(emu)
        emu.jsr(emu.sym("ed_save_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert (emu.a, emu.x) == (1, 0)
        assert emu.memory[emu.sym("ed_dirty")] == 1, "unsaved: still dirty"
        assert read_back(emu) == b"\xa0NOP\r"

    def test_load_with_no_drive_returns_1_and_leaves_empty_buffer(self, cse_prg):
        emu = make_emu(cse_prg)
        insert_text(emu, b"\xa0NOP\r")
        _set_name(emu)
        emu.jsr(emu.sym("ed_load_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert (emu.a, emu.x) == (1, 0)
        assert not emu.zero, "Z follows A: the REPL branches on it"
        assert read_back(emu) == b"", "a failed load leaves a clean empty buffer"
        assert total_lines(emu) == 1


class TestEdDiskOnADrive:
    """The transfers themselves, on a virtual 1541 as device 8."""

    SRC = b"\xa0LDA #1\r\xa0RTS\r; END"

    def _emu(self, cse_prg):
        emu = make_emu(cse_prg)
        _set_name(emu)
        return emu, emu.attach_drive(8)

    def test_save_writes_the_source_clears_dirty_and_counts(self, cse_prg):
        emu, d = self._emu(cse_prg)
        insert_text(emu, self.SRC)
        emu.memory[emu.sym("ed_dirty")] = 1
        emu.jsr(emu.sym("ed_save_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert (emu.a, emu.x) == (0, 0) and emu.zero
        assert d.get("SRC") == self.SRC and d.find("SRC").type == "SEQ"
        assert emu.memory[emu.sym("ed_dirty")] == 0
        assert emu.read_word(emu.sym("ed_save_bytes")) == len(self.SRC)
        assert emu.read_word(emu.sym("ed_save_lines")) == 3
        assert read_back(emu) == self.SRC, "the buffer is untouched"

    def test_save_replaces_the_file(self, cse_prg):
        emu, d = self._emu(cse_prg)
        d.put("SRC", b"old", "SEQ")
        insert_text(emu, b"\xa0NOP\r")
        emu.jsr(emu.sym("ed_save_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert emu.a == 0 and d.get("SRC") == b"\xa0NOP\r"

    def test_load_fills_the_buffer_cursor_at_the_top_clean(self, cse_prg):
        emu, d = self._emu(cse_prg)
        d.put("SRC", self.SRC, "SEQ")
        insert_text(emu, b"\xa0OLD\r")
        emu.memory[emu.sym("ed_dirty")] = 1
        emu.jsr(emu.sym("ed_load_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert (emu.a, emu.x) == (0, 0) and emu.zero
        assert read_back(emu) == self.SRC, "the old text is gone"
        assert total_lines(emu) == 3
        assert emu.memory[emu.sym("ed_dirty")] == 0
        assert emu.read_word(emu.sym("ed_cur_line")) == 0
        assert emu.memory[emu.sym("ed_cur_col")] == 0
        assert emu.read_word(emu.sym("ed_top_line")) == 0
        assert emu.read_word(emu.sym("ed_save_bytes")) == len(self.SRC)
        assert emu.read_word(emu.sym("ed_save_lines")) == 3

    @pytest.mark.parametrize("setup", [lambda d: None,
                                       lambda d: d.put("SRC", b"", "SEQ")],
                             ids=["missing", "empty"])
    def test_load_missing_or_empty_returns_1_and_an_empty_buffer(self, cse_prg, setup):
        emu, d = self._emu(cse_prg)
        setup(d)
        insert_text(emu, b"\xa0OLD\r")
        emu.jsr(emu.sym("ed_load_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert (emu.a, emu.x) == (1, 0) and not emu.zero
        assert read_back(emu) == b"" and total_lines(emu) == 1

    def test_load_too_large_returns_2_and_an_empty_buffer(self, cse_prg):
        """Code 2: the buffer runs out mid-load.  Filling the 30 KB
        workspace byte by byte is too slow under py65, so a trap on
        disk_load_seq's entry — after ed_load_source has reset the
        buffer — pins buf_base at BUF_FLOOR with no gap left
        (TestBufferOverflow._force_full's state): the drive's bytes
        then meet a full buffer through the real load_insert."""
        emu, d = self._emu(cse_prg)
        d.put("SRC", self.SRC, "SEQ")
        floor = emu.sym("__BUF_FLOOR__")

        def full(e):
            for sym in ("buf_base", "clip_base", "gap_lo", "gap_hi"):   # no clipboard
                e.write_word(e.sym(sym), floor)
            e.remove_trap(e.sym("disk_load_seq"))
        emu.add_trap(emu.sym("disk_load_seq"), full)
        emu.jsr(emu.sym("ed_load_source"), a=_NAME & 0xFF, x=_NAME >> 8)
        assert (emu.a, emu.x) == (2, 0) and not emu.zero
        assert read_back(emu) == b"", "the partial load is wiped"
        assert total_lines(emu) == 1
        assert d.get("SRC") == self.SRC, "the file is untouched"


# ── TAB_WIDTH build guard (editor.md § Tab width) ─────────────────────────

import pathlib as _pathlib
import subprocess as _subprocess
from conftest import PLATFORM_DEFS as _PLATFORM_DEFS

_SRC = _pathlib.Path(__file__).resolve().parents[2] / "src"


@pytest.mark.parametrize("width,ok", [(1, True), (32, True), (0, False), (12, False),
                                      (64, False)])
def test_tab_width_must_be_power_of_two(tmp_path, width, ok):
    """TAB_WIDTH is a power of two in 1..32; `col and TAB_WIDTH-1` is
    the column modulo, so any other value must not assemble."""
    r = _subprocess.run(["ca65", "-t", "c64", *_PLATFORM_DEFS["c64"],
                         "-DCPU_6510", f"-DTAB_WIDTH={width}", str(_SRC / "editor.s"),
                         "-o", str(tmp_path / "editor.o")],
                        capture_output=True, text=True)
    assert (r.returncode == 0) == ok, r.stderr


class TestStatusLineNumber:
    """editor.md § status bar: the line number is right-aligned in
    cols 33-36, up to four digits, clamped at 9999."""

    @pytest.mark.parametrize("line,text", [(0, "   1,01"), (999, "1000,01"),
                                           (9998, "9999,01"), (20000, "9999,01")])
    def test_line_field(self, cse_prg, line, text):
        emu = make_emu(cse_prg)
        emu.write_word(emu.sym("ed_cur_line"), line)
        emu.memory[emu.sym("ed_cur_col")] = 0
        emu.jsr(emu.sym("ed_render_status"))
        row = emu.screen_text(22)
        assert row[33:40] == text, repr(row)
        assert row[29:33] != "    ", "free address overwritten"


class TestLineStartsOverTheGap:
    """prev_line_start / find_line_start step back over the gap through
    _ed_scr_back: every byte they read is the text's, never one of the
    gap's interior (stale copies — poisoned with CRs here)."""

    @staticmethod
    def _setup(emu, lefts):
        insert_text(emu, b"AB\rCDE\rFG")
        for _ in range(lefts):
            emu.jsr(emu.sym("gb_cursor_left"))
        w = lambda n: emu.memory[emu.sym(n)] | (emu.memory[emu.sym(n) + 1] << 8)
        lo, hi = w("gap_lo"), w("gap_hi")
        for a in range(lo, hi):
            emu.memory[a] = 0x0D
        return lo, hi

    @staticmethod
    def _scr(emu, val=None):
        a = emu.sym("ed_scr")
        if val is not None:
            emu.memory[a], emu.memory[a + 1] = val & 0xFF, val >> 8
        return emu.memory[a] | (emu.memory[a + 1] << 8)

    def test_prev_line_start_from_after_the_gap(self, cse_prg, lefts=4):
        """From line 3's start (after the gap) to line 2's, the gap in
        line 2 (after D)."""
        emu = make_emu(cse_prg)
        lo, hi = self._setup(emu, lefts)
        cr = hi + (lefts - 3)                  # line 2's CR, after the gap
        self._scr(emu, cr + 1)                 # line 3 "FG"
        emu.jsr(emu.sym("prev_line_start"))
        start = lo - (6 - lefts)               # "C", before the gap
        assert self._scr(emu) == start

    def test_find_line_start(self, cse_prg, lefts=4):
        emu = make_emu(cse_prg)
        lo, _ = self._setup(emu, lefts)
        emu.jsr(emu.sym("find_line_start"))
        assert self._scr(emu) == lo - (6 - lefts)


class TestDirtyMarker:
    """editor.md § status bar: col 0 shows a reversed '*' once the
    source is edited, and a reversed space while it is clean."""

    @pytest.mark.parametrize("keys", [b"A", b"AB\x14"], ids=["printable", "delete"])
    def test_first_edit_draws_the_marker(self, cse_prg, keys):
        emu = make_emu(cse_prg)
        self._clean(emu)
        type_keys(emu, keys)
        self._assert_marked(emu)

    def test_return_that_scrolls_draws_the_marker(self, cse_prg):
        """RETURN on the bottom row scrolls instead of re-rendering the
        rows (and with them the status bar)."""
        emu = make_emu(cse_prg)
        type_keys(emu, b"\r" * 21)
        self._clean(emu)
        type_keys(emu, b"\r")
        assert emu.memory[emu.sym("ed_top_line")] == 1, "did not scroll"
        self._assert_marked(emu)

    @staticmethod
    def _col0(emu):
        return (emu.memory[emu.sym("scr_lo") + 22]
                | emu.memory[emu.sym("scr_hi") + 22] << 8)

    def _clean(self, emu):
        emu.memory[emu.sym("ed_dirty")] = 0
        emu.jsr(emu.sym("ed_render"))
        assert emu.memory[self._col0(emu)] == 0xA0

    def _assert_marked(self, emu):
        assert emu.memory[emu.sym("ed_dirty")] == 1
        assert emu.memory[self._col0(emu)] == 0xAA


# ── The line cap: editor.md § Long lines and the overflow indicator, its
# contract matrix (editor_cap.py; m65 runs four of its cases).  Escape
# Analysis 2026-11-21 (TODO § Records › Fixed bugs): the width was checked
# before the insert, so a character before a tab pushed the line past 39. ─

from editor_cap import Ed, cases                   # noqa: E402

CASES = cases(39)


class C64Ed(Ed):
    """The c64 editor: C64Emu, keys through ed_handle_key, screen at $0400."""

    def __init__(self, cse_prg):
        self.emu = make_emu(cse_prg)

    def load(self, text):
        """As ed_load_source leaves it: the text in, the gap at the start,
        line 0 col 0, the view at the top, ed_dirty 0, rendered."""
        e, m = self.emu, self.emu.memory
        insert_text(e, text)
        for _ in text:
            e.jsr(e.sym("gb_cursor_left"))
        for name, size in (("ed_cur_col", 1), ("ed_cur_line", 2), ("ed_top_line", 2),
                           ("ed_dirty", 1)):
            for k in range(size):
                m[e.sym(name) + k] = 0
        top, base = e.sym("ed_top_ptr"), e.sym("buf_base")
        m[top], m[top + 1] = m[base], m[base + 1]
        e.jsr(e.sym("ed_render"))

    def press(self, keys):
        e = self.emu
        cpu, blip, n = e._cpu, e.sym("io_blip"), [0]
        step = cpu.step

        def watched():
            if cpu.pc == blip:
                n[0] += 1
            step()
        cpu.step = watched
        try:
            type_keys(e, keys)
        finally:
            del cpu.step
        return n[0]

    def buffer(self):
        """The text, pre-gap then post-gap, read from memory (the reader is
        test_gap_buffer.py's; read_back stops at 10 000 bytes)."""
        e, m = self.emu, self.emu.memory
        w = lambda name: m[e.sym(name)] | m[e.sym(name) + 1] << 8     # noqa: E731
        return bytes(m[w("buf_base"):w("gap_lo")]) + bytes(m[w("gap_hi"):e.sym("__BORDER_RUN__")])

    def cell(self, name):
        return self.emu.memory[self.emu.sym(name)]

    def word(self, name):
        return self.emu.read_word(self.emu.sym(name))

    def row(self, r):
        return [self.emu.memory[0x0400 + 40 * r + k] for k in range(40)]

    def cursor(self):
        return self.emu.memory[0xD6], self.emu.memory[0xD3]

    def status(self):
        return self.row(22)


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_the_line_cap(cse_prg, case):
    C64Ed(cse_prg).check(case)


def test_end_on_a_long_last_line_leaves_the_users_memory_alone(session):
    """editor.md § Long lines: no key puts the cursor past col 39.  The
    escape (the Maintenance pass, 2026-11-29): END stored a 200-column
    line's end as the column, and the idle cursor's reverse bit landed at
    row 21 + 200 — the user's byte at $0810 — through main_loop."""
    from test_kernel_transition import put_source
    s, m = session, session.e.memory
    for a in range(0x0800, 0x0900):
        m[a] = 0x11                                     # a program's bytes
    put_source(s, b"".join(b"L%02d\r" % k for k in range(30)) + b"Y" * 200)
    s.keys(b"\x03")                                    # STOP: the editor
    s.keys(bytes([0xB1]))                              # C=+E: the end
    assert s.v("ed_cur_col") == 39
    assert [a for a in range(0x0800, 0x0900) if m[a] != 0x11] == []
    s.keys(b"\x03")                                    # and out
    assert [a for a in range(0x0800, 0x0900) if m[a] != 0x11] == []


# ── The clipboard and the line moves: editor.md § Clipboard and line
# moves, its contract matrix (editor_clip.py; m65 runs five of its cases) ─

import editor_clip                                 # noqa: E402
from test_kernel_transition import session        # noqa: E402,F401  (the REPL check)


@pytest.mark.parametrize("case", editor_clip.CASES, ids=[c.name for c in editor_clip.CASES])
def test_the_clipboard(cse_prg, case):
    editor_clip.check(C64Ed(cse_prg), case)


def test_a_refused_insert_keeps_the_undo(cse_prg):
    editor_clip.refused_insert_keeps_the_undo(C64Ed(cse_prg), 39)


@pytest.mark.parametrize("col", [3, 0])
def test_return_on_the_bottom_row_draws_both_halves(cse_prg, col):
    editor_clip.return_on_the_bottom_row(C64Ed(cse_prg), 22, 40, col)


# ── random key sequences against a line model (editor_seq.py; testing.md
# Principle 22).  Seed 4 presses RETURN on the bottom row at steps 15 and
# 74: the 2026-11-26 stale row (five of the eight seeds 0-7 reach it in
# 200 steps; 4 is the earliest). ─────────────────────────────────────

import editor_seq                                  # noqa: E402


def test_key_sequences(cse_prg):
    editor_seq.run(C64Ed(cse_prg), 4, 40, 100, 22)


class TestClipboardFullBuffer:
    """editor.md § Clipboard and line moves, *The document wins*: the
    buffer one page above its floor with a 3-byte clipboard below the
    text, which keeps the buffer from growing; the gap empty."""

    CLIP = b"CD\r"

    def _full(self, cse_prg, last=b"XYZ"):
        ed = C64Ed(cse_prg)
        e, m = ed.emu, ed.emu.memory
        ed.load(b"AA")
        floor, end = e.sym("__BUF_FLOOR__"), e.sym("__BORDER_RUN__")
        base = floor + 0x100
        post = b"EF"
        lo = end - len(post)
        pre = bytearray(b"Z" * (lo - base))
        for k in range(29, len(pre), 30):
            pre[k] = 0x0D                                   # lines of 29
        pre[-len(last) - 1] = 0x0D                          # a last pre line
        pre[-len(last):] = last
        m[base:lo] = pre
        m[lo:end] = post
        m[base - 3:base] = self.CLIP
        w = lambda name, v: (m.__setitem__(e.sym(name), v & 0xFF),     # noqa: E731
                             m.__setitem__(e.sym(name) + 1, v >> 8))
        for zp, v in (("buf_base", base), ("gap_lo", lo), ("gap_hi", lo),
                      ("clip_base", base - 3)):
            w(zp, v)
        lines = bytes(pre).count(b"\r")
        w("ed_total_lines", lines + 1)
        w("ed_cur_line", lines)
        w("ed_top_line", lines)
        start = base + bytes(pre).rfind(b"\r") + 1
        w("ed_top_ptr", start)
        m[e.sym("ed_cur_col")] = lo - start
        e.jsr(e.sym("ed_render"))
        return ed, bytes(pre) + post

    def clip(self, ed):
        e, m = ed.emu, ed.emu.memory
        w = lambda name: m[e.sym(name)] | m[e.sym(name) + 1] << 8     # noqa: E731
        return bytes(m[w("clip_base"):w("buf_base")])

    def test_a_paste_that_cannot_fit_is_refused(self, cse_prg):
        ed, text = self._full(cse_prg)
        assert ed.press(bytes([editor_clip.PASTE])) == 1
        assert ed.buffer() == text
        assert self.clip(ed) == self.CLIP

    def test_an_undo_whose_lines_cannot_fit_is_refused_and_kept(self, cse_prg):
        """§ Clipboard and line moves, Undo: refused when the room is gone,
        the undo kept (a cut's record poked: its line the cursor's)."""
        ed, text = self._full(cse_prg)
        e, m = ed.emu, ed.emu.memory
        rec = _platform_const("UNDO_REC")
        m[rec], m[rec + 1] = m[e.sym("ed_cur_line")], m[e.sym("ed_cur_line") + 1]
        m[e.sym("ed_undo")] = 2
        ed.press(bytes([editor_clip.UP]))                 # away from the record's line
        where = (ed.word("ed_cur_line"), ed.cell("ed_cur_col"))
        assert ed.press(bytes([editor_clip.UNDO])) == 1
        assert ed.buffer() == text
        assert self.clip(ed) == self.CLIP
        assert m[e.sym("ed_undo")] == 2
        assert (ed.word("ed_cur_line"), ed.cell("ed_cur_col")) == where   # the cursor kept

    def test_a_refused_cut_keeps_the_cursor_and_the_mark(self, cse_prg):
        """§ Keystroke dispatch (refused: nothing changes): a cut the
        clipboard cannot hold leaves the cursor and the mark."""
        ed, text = self._full(cse_prg)
        last = ed.word("ed_cur_line")
        ed.press(bytes([editor_clip.MARK] + [editor_clip.UP] * 15))  # sixteen lines: 480 bytes
        assert (ed.word("ed_cur_line"), ed.word("ed_mark1")) == (last - 15, last + 1)
        assert ed.press(bytes([editor_clip.CUT])) == 1
        assert ed.buffer() == text and self.clip(ed) == self.CLIP
        assert (ed.word("ed_cur_line"), ed.cell("ed_cur_col"), ed.word("ed_mark1")) \
            == (last - 15, 3, last + 1)

    def test_a_refused_copy_keeps_the_undo_and_the_mark(self, cse_prg):
        """A copy the clipboard cannot hold ends neither the undo nor the
        selection."""
        ed, text = self._full(cse_prg)
        last = ed.word("ed_cur_line")
        ed.emu.memory[ed.emu.sym("ed_undo")] = 2
        ed.press(bytes([editor_clip.MARK] + [editor_clip.UP] * 15))
        assert ed.press(bytes([editor_clip.COPY])) == 1
        assert ed.buffer() == text and self.clip(ed) == self.CLIP
        assert (ed.word("ed_cur_line"), ed.word("ed_mark1"), ed.cell("ed_undo")) \
            == (last - 15, last + 1, 2)

    def test_a_refused_insert_grows_nothing_and_keeps_the_clipboard(self, cse_prg):
        """§ Long lines: a byte refused at the cap is never inserted, so a
        full buffer neither grows a page nor drops the clipboard for it."""
        ed, text = self._full(cse_prg, last=b"X" * 39)
        e, m = ed.emu, ed.emu.memory
        bases = [m[e.sym(n)] | m[e.sym(n) + 1] << 8 for n in ("buf_base", "clip_base")]
        assert ed.press(b"Q") == 1
        assert ed.buffer() == text and self.clip(ed) == self.CLIP
        assert [m[e.sym(n)] | m[e.sym(n) + 1] << 8 for n in ("buf_base", "clip_base")] == bases


def _platform_const(name):
    import re
    text = (_SRC / "platform.inc").read_text()
    return int(re.search(rf"^{name}\s*=\s*\$([0-9A-Fa-f]+)", text, re.M).group(1), 16)


class TestUndoAcrossTheRepl:
    """editor.md § Clipboard and line moves, Undo: nothing to undo after
    the cold start; leaving the editor and coming back keeps the undo,
    `k` ends it; with F3's combinations off C=+Z types its graphic."""

    @staticmethod
    def load(s, text):
        """put_source, then rewound: the cursor at line 1, col 0."""
        from test_kernel_transition import put_source
        put_source(s, text)
        for _ in text:
            s.call("gb_cursor_left")

    @staticmethod
    def text(s):
        e, m = s.e, s.e.memory
        return bytes(m[s.w("buf_base"):s.w("gap_lo")]) + \
            bytes(m[s.w("gap_hi"):e.sym("__BORDER_RUN__")])

    def test_leaving_the_editor_keeps_the_undo(self, session):
        s = session
        assert s.v("ed_undo") == 0                     # nothing after the cold start
        self.load(s, b"AA\rBB\rCC")
        s.keys(b"\x03\x11\x11" + bytes([editor_clip.CUT]))  # the last line cut
        assert self.text(s) == b"AA\rBB"
        s.keys(b"\x03\x03" + bytes([editor_clip.UNDO]))    # the REPL and back
        assert self.text(s) == b"AA\rBB\rCC"
        assert (s.w("ed_cur_line"), s.v("ed_cur_col")) == (2, 0)

    def test_k_ends_the_undo(self, session):
        s = session
        self.load(s, b"AA\rBB")
        s.keys(b"\x03" + bytes([editor_clip.CUT]) + b"\x03")
        assert s.v("ed_undo") >= 2
        s.start("k")
        s.keys(b"Y")
        assert s.v("ed_undo") == 0

    def test_f3_off_types_the_graphic(self, session):
        from test_kernel_transition import F3
        s = session
        s.keys(b"\x03" + F3 + bytes([editor_clip.UNDO]))
        row = 0x0400 + 40 * s.e.memory[0xD6]
        assert s.e.memory[row + s.e.memory[0xD3] - 1] == 0x6D


def test_the_clipboard_keys_stay_characters_in_the_repl(session):
    """editor.md § Clipboard and line moves: editor only — in the REPL
    C=+X types its graphics character, as any other key."""
    s = session
    col = s.e.memory[0xD3]
    s.keys(bytes([editor_clip.CUT]))
    assert s.e.memory[0xD3] == col + 1
    assert s.e.memory[0x0400 + 40 * s.e.memory[0xD6] + col] != 0x20


def test_run_stop_ends_a_prompt_and_stays_in_the_editor(session):
    """main.md § Keyboard, RUN/STOP; editor.md § Find and go-to: with a
    prompt open RUN/STOP goes to the editor, which ends it; the next
    RUN/STOP goes back to the REPL."""
    s = session
    repl = s.v("state")
    s.keys(b"\x03")                                 # to the editor
    edit = s.v("state")
    assert edit != repl and s.v("ed_prompt") == 0
    s.keys(bytes([editor_clip.FIND]))
    assert s.v("ed_prompt") == editor_clip.P_FIND
    s.keys(b"\x03")
    assert (s.v("state"), s.v("ed_prompt")) == (edit, 0)
    s.keys(b"\x03")
    assert s.v("state") == repl


class TestRenderCharacters:
    """editor.md § Rendering: PETSCII → screen code as the REPL's
    io_putc (pet_to_scr) — `@ [ £ ] ↑ ←`, the letters, the C= graphics."""

    def test_each_byte_shows_as_the_repl_shows_it(self, cse_prg):
        emu = make_emu(cse_prg)
        text = [0x40, 0x5B, 0x5C, 0x5D, 0x5E, 0x5F, 0xB0, 0xA1, 0xBF,
                0x41, 0x5A, 0xC1, 0xDA, 0x31, 0x2E]
        insert_text(emu, text + [0x0D])
        emu.jsr(emu.sym("ed_render"))
        want = [0x00, 0x1B, 0x1C, 0x1D, 0x1E, 0x1F, 0x70, 0x61, 0x7F,
                0x01, 0x1A, 0x41, 0x5A, 0x31, 0x2E]
        assert [emu.memory[0x0400 + i] for i in range(len(want))] == want
