"""
editor_clip.py — the clipboard's and the line moves' contract matrix,
shared by the c64 and m65 tests.

Owner: doc/modules/editor.md

Contract source: editor.md § Clipboard and line moves — the keys C= (MEGA)
+ B mark, + X cut, + C copy, + V paste, + K / + J swap with the line
above / below (with a mark: move the selected lines); whole lines; the
mark kept by the cursor keys, K and J and cleared by the other keys;
paste above the cursor's line; swaps exchanging line contents with the
CRs in place.  § Find and go-to (C= + F, + G: the prompt, its keys,
the field in the status bar) and § Page, top and end (C= + U, + D,
+ T, + E).  § Clipboard and line moves, *Undo* (C= + Z): the last cut,
paste or move undone once.

Every case starts from a load (editor_cap.Ed.load: the text, the
cursor at line 0 col 0, `ed_dirty` = 0), moves the cursor with `nav`,
types `keys`, and is checked whole by `check`: the buffer, the
cursor's line and column, `ed_total_lines`, `ed_dirty`, the blips, the
view (`ed_top_line`, the cursor's screen row), and the first rows of
the screen and the cursor's against the buffer's lines from the top
line — inverted, the whole row, where a line is selected (`sel`, the
selection's first and last line while a mark is set).

The view cases (§ Clipboard and line moves, the view: it moves as
little as it can) run on FORTY lines with the 22 rows both platforms'
tested modes show: a move that leaves the cursor's line in view keeps
it, one below it scrolls the line onto the bottom row, one above onto
the top row.
"""

from dataclasses import dataclass

from editor_cap import TAB, HOME, DOWN, UP, RIGHT, RETURN, DEL

MARK, CUT, COPY, PASTE, SWAP_UP, SWAP_DOWN = 0xBF, 0xBD, 0xBC, 0xBE, 0xA1, 0xB5
FIND, GOTO, PG_UP, PG_DOWN, TOP, END = 0xBB, 0xA5, 0xB8, 0xAC, 0xA3, 0xB1
UNDO = 0xAD
STOP, ESC = 0x03, 0x1B
P_FIND, P_GOTO = 1, 2                        # ed_prompt: the prompt open


@dataclass
class Clip:
    name: str
    text: bytes
    nav: bytes
    keys: bytes
    want: bytes
    line: int
    col: int
    blip: bool = False
    dirty: int = 1
    sel: tuple = None           # (first, last) selected line while a mark is set
    top: int = 0                # ed_top_line after
    prompt: tuple = None        # (P_FIND / P_GOTO, the text typed) while one is open


def k(*codes):
    return bytes(codes)


ABC = b"AA\rBB\rCC"
ABCDE = b"AA\rBB\rCC\rDD\rEE"
ROWS = 22                                    # the source rows (c64; m65 80x25, 40x25)
FORTY = [b"L%02d" % i for i in range(40)]


def text(lines):
    return b"\r".join(lines)


def moved(lines, *edits):
    """FORTY with `edits` applied: (index, slice-replacement lines) in order."""
    out = list(lines)
    for at, new, drop in edits:
        out[at:at + drop] = new
    return text(out)

CASES = [
    # the mark
    Clip("the mark is set and its line inverted", ABC, k(DOWN), k(MARK), ABC, 1, 0, dirty=0,
         sel=(1, 1)),
    Clip("the selection runs down to the cursor", ABCDE, k(DOWN), k(MARK, DOWN, DOWN), ABCDE,
         3, 0, dirty=0, sel=(1, 3)),
    Clip("the selection runs up to the cursor", ABCDE, k(DOWN, DOWN, DOWN), k(MARK, UP, UP),
         ABCDE, 1, 0, dirty=0, sel=(1, 3)),
    Clip("moving back shrinks the selection", ABCDE, k(DOWN), k(MARK, DOWN, DOWN, UP), ABCDE,
         2, 0, dirty=0, sel=(1, 2)),
    Clip("the mark key on the marked line clears it", ABC, k(DOWN), k(MARK, MARK), ABC, 1, 0,
         dirty=0),
    Clip("a selected trailing empty line is inverted", b"AA\rBB\r", k(DOWN), k(MARK, DOWN),
         b"AA\rBB\r", 2, 0, dirty=0, sel=(1, 2)),
    Clip("cursor keys keep the mark", ABC, k(DOWN), k(MARK, DOWN, UP, RIGHT, HOME), ABC, 1, 0,
         dirty=0, sel=(1, 1)),
    Clip("another key clears the mark", ABC, k(DOWN), k(MARK) + b"Q", b"AA\rQBB\rCC", 1, 1),
    # cut
    Clip("cut the cursor's line", ABC, k(DOWN), k(CUT), b"AA\rCC", 1, 0),
    Clip("cut from a mark above", ABCDE, k(DOWN), k(MARK, DOWN, DOWN, CUT), b"AA\rEE", 1, 0),
    Clip("cut to a mark below", ABCDE, k(DOWN, DOWN, DOWN), k(MARK, UP, UP, CUT),
         b"AA\rEE", 1, 0),
    Clip("cut the last line takes the CR before it", ABC, k(DOWN, DOWN), k(CUT),
         b"AA\rBB", 1, 0),
    Clip("cut the only line", b"AA", b"", k(CUT), b"", 0, 0),
    Clip("cut, then paste puts it back", ABC, k(DOWN), k(CUT, PASTE), ABC, 2, 0),
    Clip("cut a block, then paste it two lines down", ABCDE, k(DOWN),
         k(MARK, DOWN, CUT, DOWN, PASTE), b"AA\rDD\rBB\rCC\rEE", 4, 0),
    # copy and paste
    Clip("copy leaves the text and the cursor", ABC, k(DOWN, RIGHT), k(COPY), ABC, 1, 1,
         dirty=0),
    Clip("copy, then paste twice", ABC, k(DOWN), k(COPY, PASTE, PASTE),
         b"AA\rBB\rBB\rBB\rCC", 3, 0),
    Clip("copy a block, paste below it", ABC, b"", k(MARK, DOWN, COPY, DOWN, PASTE),
         b"AA\rBB\rAA\rBB\rCC", 4, 0),
    Clip("copy the last line adds its CR", b"AA\rBB", k(DOWN), k(COPY, UP, PASTE),
         b"BB\rAA\rBB", 1, 0),
    Clip("the copy clears the mark", ABC, b"", k(MARK, COPY), ABC, 0, 0, dirty=0),
    Clip("paste with an empty clipboard is refused", ABC, b"", k(PASTE), ABC, 0, 0,
         blip=True, dirty=0),
    # swaps
    Clip("swap up", ABC, k(DOWN, RIGHT), k(SWAP_UP), b"BB\rAA\rCC", 0, 1),
    Clip("swap down", ABC, k(DOWN, RIGHT), k(SWAP_DOWN), b"AA\rCC\rBB", 2, 1),
    Clip("swap up on line 1 is refused", ABC, b"", k(SWAP_UP), ABC, 0, 0, blip=True, dirty=0),
    Clip("swap down on the last line is refused", ABC, k(DOWN, DOWN), k(SWAP_DOWN), ABC, 2, 0,
         blip=True, dirty=0),
    Clip("swap down into the last line (no CR)", b"AA\rBBB", b"", k(SWAP_DOWN),
         b"BBB\rAA", 1, 0),
    Clip("swap keeps the column on a longer line", b"A\rBBBBBB", k(DOWN) + k(RIGHT) * 4,
         k(SWAP_UP), b"BBBBBB\rA", 0, 4),
    Clip("swap moves tabs with their line", bytes([TAB]) + b"X\rYY", k(DOWN), k(SWAP_UP),
         b"YY\r" + bytes([TAB]) + b"X", 0, 0),
    Clip("two swaps restore", ABC, k(DOWN), k(SWAP_DOWN, SWAP_UP), ABC, 1, 0),
    # swaps with a clipboard present
    Clip("copy, then swap up", ABC, k(DOWN), k(COPY, SWAP_UP), b"BB\rAA\rCC", 0, 0),
    Clip("copy, then swap down", ABC, k(DOWN), k(COPY, SWAP_DOWN), b"AA\rCC\rBB", 2, 0),
    Clip("paste, then swaps across the pasted lines", ABCDE, k(DOWN),
         k(MARK, DOWN, COPY, DOWN, DOWN, PASTE, SWAP_UP, SWAP_UP, SWAP_UP, SWAP_DOWN),
         b"AA\rBB\rCC\rDD\rEE\rBB\rCC", 4, 0),
    # the view
    Clip("paste on the bottom row scrolls by its lines", text(FORTY),
         k(MARK, DOWN, DOWN, COPY) + k(DOWN) * 19, k(PASTE),
         moved(FORTY, (21, FORTY[0:3], 0)), 24, 0, top=24 - (ROWS - 1)),
    Clip("swap down on the bottom row scrolls by one", text(FORTY), k(DOWN) * 21,
         k(SWAP_DOWN), moved(FORTY, (21, [FORTY[22], FORTY[21]], 2)), 22, 0, top=1),
    Clip("swap down on the bottom row of a scrolled view", text(FORTY), k(DOWN) * 25,
         k(SWAP_DOWN), moved(FORTY, (25, [FORTY[26], FORTY[25]], 2)), 26, 0, top=5),
    Clip("swap up on the top row scrolls back by one", text(FORTY),
         k(DOWN) * 22 + k(UP) * 21, k(SWAP_UP), moved(FORTY, (0, [FORTY[1], FORTY[0]], 2)),
         0, 0, top=0),
    Clip("swap in view keeps the view", text(FORTY), k(DOWN) * 25 + k(UP) * 10,
         k(SWAP_DOWN), moved(FORTY, (15, [FORTY[16], FORTY[15]], 2)), 16, 0, top=4),
    Clip("cut with the mark above the view puts its line on top", text(FORTY),
         k(DOWN, MARK) + k(DOWN) * 24, k(CUT), moved(FORTY, (1, [], 25)), 1, 0, top=1),
    Clip("copy on the bottom row keeps the view", text(FORTY), k(DOWN) * 20 + k(MARK, DOWN),
         k(COPY), text(FORTY), 21, 0, dirty=0),
    # moving a block (a mark set): K / J move the selected lines
    Clip("move a block up", ABCDE, k(DOWN, DOWN, RIGHT), k(MARK, DOWN, SWAP_UP),
         b"AA\rCC\rDD\rBB\rEE", 2, 1, sel=(1, 2)),
    Clip("move a block down", ABCDE, k(DOWN), k(MARK, DOWN, SWAP_DOWN),
         b"AA\rDD\rBB\rCC\rEE", 3, 0, sel=(2, 3)),
    Clip("move a block down onto the last line", ABCDE, k(DOWN, DOWN), k(MARK, DOWN, SWAP_DOWN),
         b"AA\rBB\rEE\rCC\rDD", 4, 0, sel=(3, 4)),
    Clip("move a block with the cursor above the mark", ABCDE, k(DOWN, DOWN, DOWN),
         k(MARK, UP, UP, SWAP_UP), b"BB\rCC\rDD\rAA\rEE", 0, 0, sel=(0, 2)),
    Clip("move a block up twice", ABCDE, k(DOWN, DOWN, DOWN), k(MARK, DOWN, SWAP_UP, SWAP_UP),
         b"AA\rDD\rEE\rBB\rCC", 2, 0, sel=(1, 2)),
    Clip("move a block up from line 1 is refused", ABC, b"", k(MARK, DOWN, SWAP_UP), ABC, 1, 0,
         blip=True, dirty=0, sel=(0, 1)),
    Clip("move a block down at the end is refused", ABC, k(DOWN), k(MARK, DOWN, SWAP_DOWN),
         ABC, 2, 0, blip=True, dirty=0, sel=(1, 2)),
    Clip("move a block down and back", ABCDE, k(DOWN), k(MARK, DOWN, SWAP_DOWN, SWAP_UP),
         ABCDE, 2, 0, sel=(1, 2)),
    # undo (C= + Z): the last cut, paste or move, once
    Clip("undo a cut", ABC, k(DOWN, RIGHT), k(CUT, UNDO), ABC, 1, 0),
    Clip("undo a block cut", ABCDE, k(DOWN), k(MARK, DOWN, DOWN, CUT, UNDO), ABCDE, 1, 0),
    Clip("undo a cut of the last line", ABC, k(DOWN, DOWN), k(CUT, UNDO), ABC, 2, 0),
    Clip("undo a cut of the last lines", ABCDE, k(DOWN, DOWN, DOWN), k(MARK, DOWN, CUT, UNDO),
         ABCDE, 3, 0),
    Clip("undo a cut of all the lines", ABC, b"", k(MARK, DOWN, DOWN, CUT, UNDO), ABC, 0, 0),
    Clip("undo a cut of the only line", b"AA", b"", k(CUT, UNDO), b"AA", 0, 0),
    Clip("undo a paste", ABC, k(DOWN), k(COPY, DOWN, PASTE, UNDO), ABC, 2, 0),
    Clip("undo a block paste", ABC, b"", k(MARK, DOWN, COPY, DOWN, PASTE, UNDO), ABC, 2, 0),
    Clip("undo a paste after a cut undoes the paste", ABC, k(DOWN), k(CUT, PASTE, UNDO),
         b"AA\rCC", 1, 0),
    Clip("undo a swap up", ABC, k(DOWN, RIGHT), k(SWAP_UP, UNDO), ABC, 1, 0),
    Clip("undo a swap down", ABC, k(DOWN, RIGHT), k(SWAP_DOWN, UNDO), ABC, 1, 0),
    Clip("undo the second of two swaps", ABCDE, k(DOWN), k(SWAP_DOWN, SWAP_DOWN, UNDO),
         b"AA\rCC\rBB\rDD\rEE", 2, 0),
    Clip("undo a block move up brings the mark back", ABCDE, k(DOWN, DOWN, RIGHT),
         k(MARK, DOWN, SWAP_UP, UNDO), ABCDE, 3, 0, sel=(2, 3)),
    Clip("undo a block move down brings the mark back", ABCDE, k(DOWN),
         k(MARK, DOWN, SWAP_DOWN, UNDO), ABCDE, 2, 0, sel=(1, 2)),
    Clip("undo with nothing to undo is refused", ABC, b"", k(UNDO), ABC, 0, 0, blip=True,
         dirty=0),
    Clip("a second undo is refused", ABC, k(DOWN), k(CUT, UNDO, UNDO), ABC, 1, 0, blip=True),
    Clip("typing ends the undo", ABC, k(DOWN), k(CUT) + b"Q" + k(UNDO), b"AA\rQCC", 1, 1,
         blip=True),
    Clip("DEL ends the undo", ABC, k(DOWN), k(CUT, RIGHT, DEL, UNDO), b"AA\rC", 1, 0,
         blip=True),
    Clip("RETURN ends the undo", ABC, k(DOWN), k(CUT, RETURN, UNDO), b"AA\r\rCC", 2, 0,
         blip=True),
    Clip("a copy ends the undo", ABC, k(DOWN), k(CUT, COPY, UNDO), b"AA\rCC", 1, 0,
         blip=True),
    Clip("cursor keys keep the undo", ABC, k(DOWN), k(CUT, UP, RIGHT, DOWN, UNDO), ABC, 1, 0),
    Clip("the mark, top and end keep the undo", ABC, k(DOWN), k(CUT, MARK, TOP, END, UNDO),
         ABC, 1, 0),
    Clip("a find keeps the undo", ABC, k(DOWN), k(CUT, FIND) + b"A" + k(STOP, UNDO), ABC, 1, 0),
    Clip("undo a cut below the view puts its line on the bottom row", text(FORTY),
         k(DOWN) * 30, k(CUT, TOP, UNDO), text(FORTY), 30, 0, top=30 - (ROWS - 1)),
    # page, top and end
    Clip("page down from the top", text(FORTY), b"", k(PG_DOWN), text(FORTY), 22, 0, dirty=0,
         top=22),
    Clip("page down keeps the row and the column", text(FORTY), k(DOWN) * 5 + k(RIGHT) * 2,
         k(PG_DOWN), text(FORTY), 27, 2, dirty=0, top=22),
    Clip("page down near the end stops on the last line", text(FORTY), k(DOWN) * 30,
         k(PG_DOWN), text(FORTY), 39, 0, dirty=0, top=18),
    Clip("page down on the last line is refused", text(FORTY), k(DOWN) * 39, k(PG_DOWN),
         text(FORTY), 39, 0, blip=True, dirty=0, top=18),
    Clip("page down twice, then up", text(FORTY), b"", k(PG_DOWN, PG_DOWN, PG_UP), text(FORTY),
         17, 0, dirty=0, top=17),
    Clip("page up stops the view at line 1", text(FORTY), k(DOWN) * 30, k(PG_UP), text(FORTY),
         8, 0, dirty=0, top=0),
    Clip("page up near the top goes to line 1", text(FORTY), k(DOWN) * 10, k(PG_UP),
         text(FORTY), 0, 0, dirty=0),
    Clip("page up on line 1 is refused", text(FORTY), b"", k(PG_UP), text(FORTY), 0, 0,
         blip=True, dirty=0),
    Clip("top", text(FORTY), k(DOWN) * 30 + k(RIGHT), k(TOP), text(FORTY), 0, 0, dirty=0),
    Clip("end", text(FORTY), b"", k(END), text(FORTY), 39, 3, dirty=0, top=18),
    Clip("end of a short text", ABC, b"", k(END), ABC, 2, 2, dirty=0),
    Clip("top clears the mark", ABC, k(DOWN), k(MARK, TOP), ABC, 0, 0, dirty=0),
    # find (editor.md § Find and go-to)
    Clip("find opens with an empty field", ABC, b"", k(FIND), ABC, 0, 0, dirty=0,
         prompt=(P_FIND, b"")),
    Clip("find as typed", ABCDE, b"", k(FIND) + b"C", ABCDE, 2, 0, dirty=0,
         prompt=(P_FIND, b"C")),
    Clip("find mid-line", b"XYZ", b"", k(FIND) + b"Z", b"XYZ", 0, 2, dirty=0,
         prompt=(P_FIND, b"Z")),
    Clip("find wraps to the start", ABCDE, k(DOWN) * 3, k(FIND) + b"B", ABCDE, 1, 0, dirty=0,
         prompt=(P_FIND, b"B")),
    Clip("find stays while the longer text matches", b"AB\rAC", b"", k(FIND) + b"AB",
         b"AB\rAC", 0, 0, dirty=0, prompt=(P_FIND, b"AB")),
    Clip("find moves when the longer text matches further on", b"AB\rAC", b"",
         k(FIND) + b"AC", b"AB\rAC", 1, 0, dirty=0, prompt=(P_FIND, b"AC")),
    Clip("find refuses a character with no match", ABC, b"", k(FIND) + b"Z", ABC, 0, 0,
         blip=True, dirty=0, prompt=(P_FIND, b"")),
    Clip("RETURN finds the next", b"XA\rXB\rXC", b"", k(FIND) + b"X" + k(RETURN),
         b"XA\rXB\rXC", 1, 0, dirty=0, prompt=(P_FIND, b"X")),
    Clip("RETURN wraps", b"XA\rXB\rXC", b"", k(FIND) + b"X" + k(RETURN) * 3,
         b"XA\rXB\rXC", 0, 0, dirty=0, prompt=(P_FIND, b"X")),
    Clip("RETURN on the only match stays", b"XA\rYB", b"", k(FIND) + b"X" + k(RETURN),
         b"XA\rYB", 0, 0, dirty=0, prompt=(P_FIND, b"X")),
    Clip("a match across the cursor", b"AAA", b"", k(FIND) + b"AA" + k(RETURN, RETURN),
         b"AAA", 0, 0, dirty=0, prompt=(P_FIND, b"AA")),
    Clip("DEL drops the last character", b"AB\rAC", b"", k(FIND) + b"AC" + k(DEL),
         b"AB\rAC", 1, 0, dirty=0, prompt=(P_FIND, b"A")),
    Clip("DEL on an empty find is refused", ABC, b"", k(FIND, DEL), ABC, 0, 0, blip=True,
         dirty=0, prompt=(P_FIND, b"")),
    Clip("the find takes 12 characters", b"A" * 14, b"", k(FIND) + b"A" * 13, b"A" * 14, 0, 0,
         blip=True, dirty=0, prompt=(P_FIND, b"A" * 12)),
    Clip("a cursor key ends the find", ABCDE, b"", k(FIND) + b"C" + k(DOWN), ABCDE, 2, 0,
         dirty=0),
    Clip("HOME ends the find", b"XYZ", b"", k(FIND) + b"Z" + k(HOME), b"XYZ", 0, 2, dirty=0),
    Clip("RUN/STOP ends the find", ABCDE, b"", k(FIND) + b"C" + k(STOP), ABCDE, 2, 0, dirty=0),
    Clip("ESC ends the find", ABCDE, b"", k(FIND) + b"C" + k(ESC), ABCDE, 2, 0, dirty=0),
    Clip("RETURN with nothing typed ends the find", ABC, b"", k(FIND, RETURN), ABC, 0, 0,
         dirty=0),
    Clip("another key is refused in the find", ABC, b"", k(FIND, MARK), ABC, 0, 0, blip=True,
         dirty=0, prompt=(P_FIND, b"")),
    Clip("the find clears the mark", ABC, k(DOWN), k(MARK, FIND), ABC, 1, 0, dirty=0,
         prompt=(P_FIND, b"")),
    Clip("a find below the view scrolls it", text(FORTY), b"", k(FIND) + b"30", text(FORTY),
         30, 1, dirty=0, top=9, prompt=(P_FIND, b"30")),
    # go to
    Clip("go to shows its digits", text(FORTY), b"", k(GOTO) + b"2", text(FORTY), 0, 0,
         dirty=0, prompt=(P_GOTO, b"2")),
    Clip("go to a line", text(FORTY), b"", k(GOTO) + b"25" + k(RETURN), text(FORTY), 24, 0,
         dirty=0, top=3),
    Clip("go to a line in view keeps the view", text(FORTY), k(DOWN) * 30,
         k(GOTO) + b"20" + k(RETURN), text(FORTY), 19, 0, dirty=0, top=9),
    Clip("go to a line above the view", text(FORTY), k(DOWN) * 30, k(GOTO) + b"3" + k(RETURN),
         text(FORTY), 2, 0, dirty=0, top=2),
    Clip("go to line 0 is line 1", text(FORTY), k(DOWN) * 5, k(GOTO) + b"0" + k(RETURN),
         text(FORTY), 0, 0, dirty=0),
    Clip("go to past the last line", text(FORTY), b"", k(GOTO) + b"99" + k(RETURN),
         text(FORTY), 39, 0, dirty=0, top=18),
    Clip("go to past 16 bits", text(FORTY), b"", k(GOTO) + b"99999" + k(RETURN), text(FORTY),
         39, 0, dirty=0, top=18),
    Clip("go to takes 5 digits", text(FORTY), b"", k(GOTO) + b"111111", text(FORTY), 0, 0,
         blip=True, dirty=0, prompt=(P_GOTO, b"11111")),
    Clip("DEL drops a digit", text(FORTY), b"", k(GOTO) + b"25" + k(DEL, RETURN), text(FORTY),
         1, 0, dirty=0),
    Clip("RETURN with no digits ends go to", text(FORTY), k(DOWN) * 3, k(GOTO, RETURN),
         text(FORTY), 3, 0, dirty=0),
    Clip("RUN/STOP ends go to", text(FORTY), k(DOWN) * 3, k(GOTO) + b"9" + k(STOP),
         text(FORTY), 3, 0, dirty=0),
    Clip("a cursor key ends go to", text(FORTY), b"", k(GOTO) + b"9" + k(DOWN), text(FORTY),
         0, 0, dirty=0),
    Clip("a letter is refused in go to", text(FORTY), b"", k(GOTO) + b"X", text(FORTY), 0, 0,
         blip=True, dirty=0, prompt=(P_GOTO, b"")),
]

KEYWORD = {P_FIND: b"FIND:", P_GOTO: b"GOTO:"}


def refused_insert_keeps_the_undo(ed, cap):
    """editor.md § Keystroke dispatch (refused: nothing changes) and
    § Clipboard and line moves, Undo: a character refused at the line
    cap keeps the undo — the cut is undone after it."""
    text = b"AA\rBB\r" + b"X" * cap
    ed.load(text)
    ed.press(bytes([DOWN, CUT]))                # BB cut; the cursor on the full line
    assert ed.press(b"Q") == 1                  # refused: the line is at the cap
    assert ed.press(bytes([UNDO])) == 0
    assert ed.buffer() == text


def return_on_the_bottom_row(ed, rows, width, col):
    """editor.md § Keystroke dispatch, RETURN: on the bottom row the view
    scrolls and both halves of the split line are drawn — the row above
    the cursor shows the first half ("LIN" at col 3, an empty line at
    col 0), not the line before the split (it did: the scroll drew only
    the new bottom row)."""
    text = b"\r".join(b"LINE%d" % i for i in range(rows + 8))
    ed.load(text)
    ed.press(bytes([DOWN] * (rows - 1) + [RIGHT] * col + [RETURN]))
    assert ed.word("ed_top_line") == 1
    assert ed.row(rows - 2) == screen_line(b"LINE"[:col], width)


def screen_line(line, width):
    """The screen codes a short line of capitals, digits and tabs renders as."""
    out, col = [], 0
    for b in line:
        if b == TAB:
            pad = 8 - col % 8
            out += [0x20] * pad
            col += pad
        else:
            out.append(b - 0x40 if 0x41 <= b <= 0x5A else b)
            col += 1
    return out + [0x20] * (width - len(out))


def check(ed, case):
    ed.load(case.text)
    ed.press(case.nav)
    blips = ed.press(case.keys)
    got = ed.buffer()
    assert got == case.want, f"{case.name}: buffer {got!r}"
    assert (ed.cell("ed_cur_line"), ed.cell("ed_cur_col")) == (case.line, case.col), \
        f"{case.name}: line/col"
    assert ed.cell("ed_total_lines") == got.count(b"\r") + 1, f"{case.name}: ed_total_lines"
    assert ed.cell("ed_dirty") == case.dirty, f"{case.name}: ed_dirty"
    assert (blips > 0) == case.blip, f"{case.name}: {blips} blips"
    assert ed.cell("ed_top_line") == case.top, f"{case.name}: ed_top_line"
    row, col = ed.cursor()
    assert row == case.line - case.top, f"{case.name}: cursor row {row}"
    width = len(ed.row(0))
    lines = got.split(b"\r")
    for r in sorted({*range(5), row}):
        if case.top + r >= len(lines):
            continue
        line = lines[case.top + r]
        shown = list(ed.row(r))
        want = screen_line(line, width)
        if case.sel and case.sel[0] <= case.top + r <= case.sel[1]:
            want = [c | 0x80 for c in want]      # the selection: the whole row inverted
        if r == row:                             # the cursor shown on it (m65's main_loop)
            shown[col] &= 0x7F
            want[col] &= 0x7F
        assert shown == want, f"{case.name}: row {r}"
    kind, typed = case.prompt or (0, b"")
    assert ed.cell("ed_prompt") == kind, f"{case.name}: ed_prompt"
    if case.prompt:                              # the field: cols 1-17, reversed
        field = screen_line(KEYWORD[kind] + typed, 17)
        assert ed.status()[1:18] == [c | 0x80 for c in field], f"{case.name}: the field"
