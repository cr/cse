"""
editor_seq.py — random key sequences against a line model, run on the
c64 (test_editor.py): the editor's logic is one source for both
platforms, and the c64 runs it cheapest.

Owner: doc/modules/editor.md

Contract source: editor.md § Clipboard and line moves (mark, cut, copy,
paste, the swaps and the block moves, the view after them; undo), § Page,
top and end, and § Key handling (UP, DOWN, HOME, RETURN, a
printable).  testing.md Principle 22 (model-based sequences): the matrices (editor_cap.py, editor_clip.py) pin each key
from a load; this drives seeded random sequences, where the state one
key leaves — a clipboard, a mark, a scrolled view — is the next key's
start, and checks after every key, against `Model`:

- the buffer's bytes, `ed_cur_line`, `ed_total_lines`;
- a refusal's blip, and none otherwise;
- the view: kept while the cursor's line is in it, else scrolled until
  that line is on the top or the bottom row (the least move); after a
  page, moved by the lines the cursor moved (not above line 1);
- the render: every source row shows the model's line at the view's
  top + row, or spaces past the text's end (bit 7, the cursor's and a
  selection's inversion, masked).  A check of the numbers alone missed
  a stale row after RETURN on the bottom row (2026-11-26).

The suite runs one seed (test_editor.py) that presses RETURN on the
bottom row within its steps; a wider search — more seeds, longer runs —
is run by hand when the editor changes.  A failure names its seed, its
step and the keys before it.  The column is read from the editor (the
model trusts it, for the next printable); RETURN is typed at col 0
(after HOME: no smart indent), and a printable only on a line short of
the cap.
"""

import random

from editor_cap import UP, DOWN, HOME, RETURN
from editor_clip import MARK, CUT, COPY, PASTE, SWAP_UP, SWAP_DOWN, PG_UP, PG_DOWN, TOP, END
from editor_clip import UNDO, screen_line

X = ord("X")
KEYS = [UP, DOWN, DOWN, UP, MARK, CUT, COPY, PASTE, PASTE, SWAP_UP, SWAP_DOWN,
        SWAP_UP, SWAP_DOWN, HOME, RETURN, X, PG_UP, PG_DOWN, TOP, END, UNDO, UNDO]
KEEP_MARK = (UP, DOWN, HOME, MARK, CUT, COPY, SWAP_UP, SWAP_DOWN)
ROWS = 22                                    # the c64's source rows


class Model:
    """The text as lines, the cursor's line, the mark, the clipboard, and
    the undo: the lines, cursor's line and mark the last cut, paste or
    move undoes to (None: nothing to undo)."""

    def __init__(self, lines, rows=ROWS):
        self.lines, self.cur, self.mark, self.clip = list(lines), 0, None, []
        self.rows, self.undo = rows, None

    def text(self):
        return b"\r".join(self.lines)

    def key(self, k, col):
        """Apply key `k` (the cursor at `col`); True when it is refused.
        A refused key changes nothing, the mark included (editor.md
        § Keystroke dispatch: the refused exit restores it)."""
        mark = self.mark
        refused = self._key(k, col)
        if refused:
            self.mark = mark
        return refused

    def _key(self, k, col):
        L = self.lines
        if k not in KEEP_MARK:
            self.mark = None
        before = (list(L), self.cur, self.mark)
        if k in (RETURN, X, COPY):               # an edit, or the clipboard replaced
            self.undo = None
        if k == UNDO:
            if self.undo is None:
                return True
            L[:], self.cur, self.mark = self.undo
            self.undo = None
            return False
        if k == UP:
            if self.cur == 0:
                return True
            self.cur -= 1
        elif k == DOWN:
            if self.cur == len(L) - 1:
                return True
            self.cur += 1
        elif k == MARK:
            self.mark = None if self.mark == self.cur else self.cur
        elif k in (CUT, COPY):
            lo, hi = sorted((self.cur, self.cur if self.mark is None else self.mark))
            self.mark, self.clip = None, L[lo:hi + 1]
            if k == CUT:
                del L[lo:hi + 1]
                L[:] = L or [b""]
                self.cur = min(lo, len(L) - 1)
                self.undo = (before[0], lo, None)
        elif k == PASTE:
            if not self.clip:
                return True
            self.undo = (before[0], self.cur, None)
            L[self.cur:self.cur] = self.clip
            self.cur += len(self.clip)
        elif k in (SWAP_UP, SWAP_DOWN):          # the selected lines, the mark with them
            lo, hi = sorted((self.cur, self.cur if self.mark is None else self.mark))
            d = -1 if k == SWAP_UP else 1
            if (lo == 0) if d < 0 else (hi == len(L) - 1):
                return True
            if d < 0:
                L[lo - 1:hi + 1] = L[lo:hi + 1] + [L[lo - 1]]
            else:
                L[lo:hi + 2] = [L[hi + 1]] + L[lo:hi + 1]
            self.undo = before
            self.cur += d
            if self.mark is not None:
                self.mark += d
        elif k == PG_DOWN:
            if self.cur == len(L) - 1:
                return True
            self.cur = min(self.cur + self.rows, len(L) - 1)
        elif k == PG_UP:
            if self.cur == 0:
                return True
            self.cur = max(self.cur - self.rows, 0)
        elif k == TOP:
            self.cur = 0
        elif k == END:
            self.cur = len(L) - 1
        elif k == RETURN:                        # at col 0
            L.insert(self.cur, b"")
            self.cur += 1
        elif k == X:
            L[self.cur] = L[self.cur][:col] + b"X" + L[self.cur][col:]
        return False


def run(ed, seed, n_lines, steps, rows):
    """`steps` random keys from `seed` on `n_lines` short lines; `rows`:
    the source rows the mode shows.  `ed` is the platform's Ed with
    `word(name)` (a 16-bit cell)."""
    rnd = random.Random(seed)
    m = Model([b"L%02d" % i + b"Q" * rnd.randrange(4) for i in range(n_lines)], rows)
    ed.load(m.text())
    keys = []
    for step in range(steps):
        k = rnd.choice(KEYS)
        if k == X and len(m.lines[m.cur]) > 25:
            continue
        top0, cur0 = ed.word("ed_top_line"), m.cur
        refused = m.key(k, ed.cell("ed_cur_col"))
        blips = ed.press(bytes([HOME, k]) if k == RETURN else bytes([k]))
        keys.append(f"${k:02X}")
        at = f"seed {seed} step {step} after {' '.join(keys[-12:])}"
        assert ed.buffer() == m.text(), f"{at}: buffer"
        assert ed.word("ed_cur_line") == m.cur, f"{at}: ed_cur_line"
        assert ed.word("ed_total_lines") == len(m.lines), f"{at}: ed_total_lines"
        assert (blips > 0) == refused, f"{at}: {blips} blips"
        want = (top0 if top0 <= m.cur < top0 + rows
                else m.cur if m.cur < top0 else m.cur - (rows - 1))
        if k in (PG_UP, PG_DOWN):                # the view moves with the cursor
            want = max(top0 + m.cur - cur0, 0)
        assert ed.word("ed_top_line") == want, f"{at}: ed_top_line"
        width = len(ed.row(0))
        for r in range(rows):
            n = want + r
            line = m.lines[n] if n < len(m.lines) else b""
            got = [c & 0x7F for c in ed.row(r)]
            assert got == screen_line(line, width), f"{at}: row {r}"
