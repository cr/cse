"""test_log.py — Tier-U unit tests for log.s.

Owner: doc/modules/log.md

Contract source: [doc/modules/log.md](../../doc/modules/log.md).

Coverage of the documented contract
-----------------------------------
The exported entry points:

    log_open / log_close           — primitive open/close (+ auto-newline
                                      contract: enter anywhere, exit at col 0)
    log_open_puts                  — open + content, the row left open
    log_line                       — open + content + close
    log_err / log_warn / log_info  — convenience wrappers (Y preset)
    puts_imm                       — inline-string print (via `puts` macro)
    seg_line / prg_line / free_line — "; TAG  AAAA-BBBB NNNNNb [free]"
    info_line                      — head + desc + tail (TestInfoLine)

Plus the documented "enter anywhere, exit at col 0" invariant: log_open
both ways, and one line-starter per composition path (log_line,
seg_line).

Bundle
------
`zp + strings + cse_io + screen + log + cse_io_test_stub`.  The stub
provides the shared `kplot_stub` symbol (KERNAL PLOT replacement
using cse_io's own scr_lo/scr_hi tables — a sanctioned slim mock
per testing.md § Shared stubs).  $FFF0 is patched at setup time to
jump into `kplot_stub` so cse_io's `io_sync` reaches it.
"""

import pytest

from conftest import make_cpu, push_rts_sentinel, step_until_pc

# ── Screen/layout constants ─────────────────────────────────────────
SCREEN_BASE = 0x0400
COLS        = 40
TEST_ROW    = 10
CONTENT_ADDR = 0x3100   # scratch area for NUL-terminated test strings

# Screen codes (identity with PETSCII for punctuation range)
SC_SPACE = 0x20
SC_SEMI  = 0x3B
SC_EXCL  = 0x21


# ── Harness setup ────────────────────────────────────────────────────

def _patch_plot(mem, kplot_addr):
    """Patch $FFF0 with JMP kplot_stub so cse_io's io_sync reaches
    the shared PLOT replacement from cse_io_test_stub.s."""
    mem[0xFFF0] = 0x4C                          # JMP abs
    mem[0xFFF1] = kplot_addr & 0xFF
    mem[0xFFF2] = (kplot_addr >> 8) & 0xFF


def _setup(log_syms, row=TEST_ROW, col=0):
    """Fresh MPU with log bundle loaded, PLOT patched, cursor at
    (row, col), and TEST_ROW cleared to spaces."""
    cpu, mem = make_cpu(log_syms)
    _patch_plot(mem, log_syms.kplot_stub)

    # Clear TEST_ROW
    base = SCREEN_BASE + row * COLS
    for i in range(COLS):
        mem[base + i] = SC_SPACE

    # Place cursor via KERNAL PLOT (CLC path).  We drive it by
    # priming $D6/$D3 then calling io_sync which reads those back
    # through PLOT's GET+SET cycle — the same path every io_putc
    # implicitly uses.
    mem[0xD6] = row
    mem[0xD3] = col
    _run(cpu, log_syms.io_sync)
    return cpu, mem


def _run(cpu, entry, a=0, x=0, y=0, max_steps=200_000):
    """JSR-sentinel driver: push fake return, set regs, step to
    sentinel, raise on overflow."""
    sentinel = push_rts_sentinel(cpu, sentinel=0x01F0)
    cpu.a = a; cpu.x = x; cpu.y = y
    cpu.pc = entry
    step_until_pc(cpu, sentinel, max_steps=max_steps, what=f"entry=${entry:04X}")


def _row(mem, row=TEST_ROW):
    """Read one screen row as a list of bytes."""
    base = SCREEN_BASE + row * COLS
    return [mem[base + c] for c in range(COLS)]


def _row_text(mem, row=TEST_ROW):
    """Decode screen row to ASCII (CSE shifted charset: $01-$1A →
    lowercase, $41-$5A → uppercase, $20-$3F → identity, $00 → '@')."""
    out = []
    for sc in _row(mem, row):
        sc &= 0x7F
        if sc == 0x00:          out.append('@')
        elif 0x01 <= sc <= 0x1A: out.append(chr(sc + 0x60))
        elif 0x20 <= sc <= 0x3F: out.append(chr(sc))
        elif 0x41 <= sc <= 0x5A: out.append(chr(sc))
        else:                    out.append('?')
    return ''.join(out).rstrip()


def _write_string(mem, addr, s):
    """Write a NUL-terminated PETSCII string."""
    for i, ch in enumerate(s.encode('ascii')):
        mem[addr + i] = ch
    mem[addr + len(s)] = 0


# ── log_open / log_close primitives ─────────────────────────────────

def test_log_close_advances_cursor(log_syms):
    """log_close does io_clear_eol + newline — cursor moves next row."""
    cpu, mem = _setup(log_syms)
    _run(cpu, log_syms.log_open, y=0x20)
    assert mem[0xD6] == TEST_ROW
    _run(cpu, log_syms.log_close)
    assert mem[0xD6] == TEST_ROW + 1, \
        f"cursor should have advanced one row; got {mem[0xD6]}"


def test_puts_imm_reads_inline_word_correctly(log_syms):
    """puts_imm must read the .word argument after its JSR — verify
    by assembling a tiny stub at RAM that does `jsr puts_imm; .word
    str_known; rts`.  Guards against the Y=$FF backstep regression
    (see optimization.md §19): log_info/err/warn pass A/X directly to
    io_puts and do NOT exercise puts_imm's inline-word path."""
    cpu, mem = _setup(log_syms)
    str_addr = log_syms.s["str_blk_eq"]
    stub = 0x3200
    puts = log_syms.puts_imm
    mem[stub + 0] = 0x20                            # JSR
    mem[stub + 1] = puts & 0xFF
    mem[stub + 2] = (puts >> 8) & 0xFF
    mem[stub + 3] = str_addr & 0xFF                 # .word lo
    mem[stub + 4] = (str_addr >> 8) & 0xFF          # .word hi
    mem[stub + 5] = 0x60                            # RTS
    _run(cpu, stub)
    text = _row_text(mem).lower()
    assert "blk=" in text, f"puts_imm didn't print str_blk_eq; row={text!r}"


# ── Convenience entries (log_err / log_warn / log_info) ─────────────

@pytest.mark.parametrize("entry,level", [("log_info", " "), ("log_warn", "!"),
                                         ("log_err", "?")])
def test_the_wrappers(log_syms, entry, level):
    """log_info / log_warn / log_err (A/X=content): `;` + the level +
    the content, then the newline."""
    cpu, mem = _setup(log_syms)
    _write_string(mem, CONTENT_ADDR, "hello")
    _run(cpu, getattr(log_syms, entry), a=CONTENT_ADDR & 0xFF, x=CONTENT_ADDR >> 8)
    assert _row_text(mem) == ";" + level + "HELLO"
    assert (mem[0xD6], mem[0xD3]) == (TEST_ROW + 1, 0)


def test_log_open_puts_leaves_the_row_open(log_syms):
    """log_open_puts(Y=level, A/X=content) → ';!CONTENT', the cursor
    right after it on the same row (no clear, no newline)."""
    cpu, mem = _setup(log_syms)
    _write_string(mem, CONTENT_ADDR, "hey")
    _run(cpu, log_syms.log_open_puts, a=CONTENT_ADDR & 0xFF,
         x=(CONTENT_ADDR >> 8), y=ord('!'))
    row = _row(mem)
    assert row[0] == SC_SEMI
    assert row[1] == SC_EXCL
    assert "HEY" in _row_text(mem), f"decoded row: {_row_text(mem)!r}"
    assert mem[0xD6] == TEST_ROW and mem[0xD3] == 5, \
        "the row stays open: the cursor right after the content"


# ── Range-line formatters (seg_line / prg_line / free_line) ─────────

def _range(log_syms, mem, lo, hi, info_mode=0):
    """Prime the range-line state: tag `org`, rp_addr = lo, rp_cnt = hi,
    no highlight."""
    tag = log_syms.s["str_tag_org"]
    mem[log_syms.rp_ptr2], mem[log_syms.rp_ptr2 + 1] = tag & 0xFF, tag >> 8
    mem[log_syms.rp_addr], mem[log_syms.rp_addr + 1] = lo & 0xFF, lo >> 8
    mem[log_syms.rp_cnt], mem[log_syms.rp_cnt + 1] = hi & 0xFF, hi >> 8
    mem[log_syms.rp_save2] = 0
    mem[log_syms._info_mode] = info_mode


def test_seg_line_shows_range_and_size(log_syms):
    """seg_line formats '; TAG  AAAA-BBBB NNNNNb' (inclusive end)."""
    cpu, mem = _setup(log_syms)
    _range(log_syms, mem, 0xC000, 0xC00F)
    _run(cpu, log_syms.seg_line)
    assert _row_text(mem).lower().split() == [";", "org", "c000-c00f", "16b"]


def test_prg_line_decrements_inclusive(log_syms):
    """prg_line takes exclusive-end rp_cnt, emits inclusive-end display.
    rp_addr=$1000, rp_cnt=$1010 (exclusive) → shows $1000-$100F."""
    cpu, mem = _setup(log_syms)
    _range(log_syms, mem, 0x1000, 0x1010)
    _run(cpu, log_syms.prg_line)
    assert "1000-100f" in _row_text(mem).lower()


def test_free_line_appends_free_suffix(log_syms):
    """free_line emits '; TAG  AAAA-BBBB NNNNNb free'."""
    cpu, mem = _setup(log_syms)
    _range(log_syms, mem, 0xC000, 0xC00F, info_mode=1)
    _run(cpu, log_syms.free_line)
    text = _row_text(mem).lower()
    assert "c000-c00f" in text and text.endswith("free"), text


class TestInfoLine:
    """log.md § info_line: `"; TAG  AAAA-BBBB <desc>"` at the cursor,
    the range optionally highlighted (rp_save2), padded to 40 columns,
    then a newline — head + desc (rp_ptr) + tail in one call."""

    def _line(self, log_syms, highlight, col=0):
        cpu, mem = _setup(log_syms, col=col)
        _range(log_syms, mem, 0x1000, 0x1FFF)
        mem[log_syms.rp_save2] = highlight
        _write_string(mem, CONTENT_ADDR, "DESC")
        rp_ptr = log_syms.s["rp_ptr"]
        mem[rp_ptr], mem[rp_ptr + 1] = CONTENT_ADDR & 0xFF, CONTENT_ADDR >> 8
        _run(cpu, log_syms.info_line)
        return mem

    def test_layout(self, log_syms):
        """The text, padded to 40, no inverse, the cursor on the next row."""
        mem = self._line(log_syms, highlight=0)
        assert _row_text(mem).lower() == "; org  1000-1fff desc"
        assert _row(mem)[21:] == [SC_SPACE] * 19
        assert not any(b & 0x80 for b in _row(mem))
        assert mem[0xD6] == TEST_ROW + 1 and mem[0xD3] == 0

    def test_highlight_covers_the_range_only(self, log_syms):
        mem = self._line(log_syms, highlight=1)
        row = _row(mem)
        assert [c for c in range(COLS) if row[c] & 0x80] == list(range(7, 16))  # "1000-1fff"

    def test_enter_mid_line(self, log_syms):
        mem = self._line(log_syms, highlight=0, col=5)
        # auto-advanced: the line is on the next row
        assert _row_text(mem, TEST_ROW + 1).lower() == "; org  1000-1fff desc"


# ── log_open auto-newline contract (enter-anywhere, exit-at-col-0) ──

def test_log_open_auto_advances_when_cursor_mid_line(log_syms):
    """log_open's 'enter-anywhere, exit-at-col-0' contract: if
    CUR_COL != 0 at entry, log_open must advance to a fresh row
    before emitting ';'.  See [log.md § Interface]."""
    cpu, mem = _setup(log_syms, row=TEST_ROW, col=12)
    _run(cpu, log_syms.log_open, y=0x20)
    assert mem[0xD6] == TEST_ROW + 1
    assert _row(mem, TEST_ROW + 1)[:2] == [SC_SEMI, SC_SPACE]


def test_log_open_no_newline_when_cursor_at_col_0(log_syms):
    """When CUR_COL=0, log_open does NOT consume a row — it emits
    ';' + level char at the current row."""
    cpu, mem = _setup(log_syms)
    _run(cpu, log_syms.log_open, y=0x20)
    assert mem[0xD6] == TEST_ROW
    assert _row(mem)[:2] == [SC_SEMI, SC_SPACE]


@pytest.mark.parametrize("entry,args", [
    ("log_line", {"y": 0x20, "a": CONTENT_ADDR & 0xFF, "x": CONTENT_ADDR >> 8}),
    ("seg_line", {}),
])
def test_a_line_starter_entered_mid_line_advances(log_syms, entry, args):
    """log.md § Contract, enter anywhere: every line-starting entry
    advances to a fresh row when called mid-line.  One per path:
    `log_line` (the log_open composition) and `seg_line` (the
    info_line_head composition); log_open itself is pinned above."""
    cpu, mem = _setup(log_syms, row=TEST_ROW, col=12)
    for i in range(COLS):
        mem[SCREEN_BASE + (TEST_ROW + 1) * COLS + i] = SC_SPACE
    _range(log_syms, mem, 0xC000, 0xC00F)
    _write_string(mem, CONTENT_ADDR, "hi")
    _run(cpu, getattr(log_syms, entry), **args)
    assert mem[0xD6] > TEST_ROW, "still on the mid-line row"
    assert _row(mem, TEST_ROW)[12:] == [SC_SPACE] * (COLS - 12), "glued onto the mid-line row"
    assert _row(mem, TEST_ROW + 1)[0] == SC_SEMI
