# disk.s — CBM File I/O

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/disk.s`](../../src/disk.s) | implementation |
| [`tests/integration/test_disk.py`](../../tests/integration/test_disk.py) | test contract — every export on the real PRG: with no drive (error codes, no file left open, no hang) and on a virtual 1541 (transfers, status, directory) |
| [`tests/integration/test_m65_disk.py`](../../tests/integration/test_m65_disk.py) | test contract — the same on the m65 PRG, on IEC unit 10 (§ On m65): `$` into `DIR_BUF` with the program region untouched and its info lines in the info colour, the header in the 80×50 screen's bank, PRG / SEQ load and save, `s` / `l` typed; what goes through the MEGA65 KERNAL's serial and file code on every ROM, the rest on the newest |
| [`tests/emulator/test_m65_d81.py`](../../tests/emulator/test_m65_d81.py) | test contract (Tier X) — the D81 through CBDOS (unit 8) in xmega65: the prompt, `$` as `c1541 -list`, PRG `s` / `l`, the source `s`, the display's font kept (§ On m65); a far start `j 4.2000` through a CBDOS call (repl.md) |

**Test coverage** — Tier I on the real PRG (`test_disk.py`).  With no
drive, C64Emu models an empty serial bus, so every KERNAL OPEN / LOAD
on a serial device fails with "device not present": the error codes,
no file left open, the status read that must not hang.  With a
virtual 1541 on the bus
([testing.md § Virtual IEC drives](../testing.md#virtual-iec-drives))
every export runs its transfer through the KERNAL for real:
`disk_load_prg` (header and given address, file not found),
`disk_save_prg` (header + payload, `@:` replace), `disk_load_seq` /
`disk_save_seq` (bytes, line and byte counts, missing and empty
files), `floppy_read_status`, `list_directory`
(header, entries, blocks free, other devices, STOP, the workspace
kept).  The REPL
commands over them (`l`, `s`, `$`) are tested in
`test_repl_disk.py`.  On m65 the same contract runs on M65Emu on an
IEC unit (`test_m65_disk.py`), and CBDOS on a D81 in xmega65
(`test_m65_d81.py`).  Left to manual walks: real drive timing, a
physical MEGA65's internal drive, the release D81's `DLOAD` start.

## Interface

Every entry that takes a filename reads it through `disk_ptr` (ZP,
set by the caller; NUL-terminated PETSCII, in CSE's view) and leaves
`disk_ptr` as it was.  The device is `cur_device` (zp.s) except for
`list_directory`, which takes it in A.

### floppy_read_status
**In:** none
**Out:** the drive's command-channel status line in `fl_buf`: at most
30 characters, its ending CR dropped, NUL-terminated.  Uses LFN 14 /
SA 15 and closes it.  `fl_buf` empty, nothing opened, when no drive
answers.
**Clobbers:** A, X, Y

The device is probed first (`LISTEN` + `UNLSN`, then `ST` bit 7):
`OPEN` with an empty name sends nothing on the bus, and the KERNAL's
`CHKIN` on a missing serial device waits forever in its talk
turnaround — a stock C64 hangs there.  With no drive the routine
returns at once, nothing opened.

### list_directory
**In:** A = device number
**Out:** the directory printed, one screen line per entry (each
cleared to the end of the row, then `newline`):
- header: `; ` then the disk name and id, from the first `"` on, in
  reverse video (RVS codes dropped, shifted spaces as spaces);
- files: `l "name,t"; N blocks` — a line the user can RETURN on to
  load the file;
- last: `; N blocks free.`

The header and the last line are log info lines: each is opened with
`log_open` (`LOG_INFO`) and closed with `log_close`, so on m65 they
take the info lines' colour ([log.md § log_open](log.md#log_open)); a
file line is a command the user can run, not a log line, and keeps the
foreground, its `; N blocks` a trailing comment.

A key in the keyboard buffer between entries is taken: RUN/STOP ends
the listing early with `break` (no blocks-free line); any other key
is dropped and the listing goes on.  With no device, or on an open
error (on m65 a `LOAD` error), nothing is printed; on c64 a read
error ends the listing where it is, without the blocks-free line.  No
file is left open.
**Clobbers:** A, X, Y, `disk_ptr` (m65), `_io_tmp`, `_io_scr`, on m65 also Z,
`fl_buf`, `rp_tmp` (`puts`), and what `newline` clobbers — **none of
the user's memory**.

On c64 the listing **streams**: the device is probed (LISTEN /
UNLSN, as `floppy_read_status` does — CHKIN on a missing device hangs
in the KERNAL), then OPEN `"$"` on LFN 3 with SA 0, CHKIN, and the
BASIC-style lines are read byte by byte (CHRIN, READST after each)
and printed as they arrive; a key between entries is read with the
channel cleared (CLRCHN), then CHKIN resumes the listing.  No buffer:
the workspace from `$0801` and the source text above it stay
untouched, whatever the directory's size.  The channel path is what
the Open ROMs' C64 build breaks (MEGA65/open-roms#116, #117): there
`$` lists nothing (TODO § OR1).  On m65 it LOADs into `DIR_BUF`,
CSE's reserve ([§ On m65](#on-m65)), and reads the same lines from
there.  The caller reads the drive status afterwards (the
REPL's `$` prints `floppy_read_status`'s line).

### disk_load_prg
**In:** A/X = load address, or 0 for the file's own; `disk_ptr` =
filename
**Out:** A/X = end address (KERNAL LOAD's end: the first byte after
the data), A = X = 0 on error; `_io_tmp` = start address (where the
file landed).  LFN 1 is closed on both paths.  `fl_buf` = the drive's
status.
**Clobbers:** A, X, Y, `fl_buf`

The load itself is KERNAL `LOAD` with SA=0, to a known address:
- addr ≠ 0 → that address.
- addr = 0 → the file's 2-byte header address, read first through
  `OPEN 2` + two `CHRIN`s on the same name (SA=1 would load there too,
  but leave the start unknown to the caller).  A file with nothing
  after its header is an error — `LOAD` would wait for data forever.

### disk_save_prg
**In:** A/X = size in bytes; `disk_ptr` = filename; `_io_tmp` = start
address
**Out:** A = 0, X = 0, Z = 1 on success; A = 1, X = 0, Z = 0 if the
OPEN failed or the drive refused the file (its status code is not
`0x`: write protect, disk full).  `fl_buf` = the drive's status.
Writes the 2-byte load-address header (the start address,
little-endian), then `size` bytes from the start address.
**Clobbers:** A, X, Y, `_io_tmp` (left past the last byte written), on m65 also Z,
`open_buf`, `fl_buf`, `disk_seq_bytes` / `disk_seq_lines` (cleared
at the OPEN)

Uses OPEN + CHKOUT + CHROUT + CLOSE on LFN 2 / SA 2 (same flow as
`disk_save_seq`) with the name built by `_disk_open_name` for type
`p`: `@:` save-with-replace prefix and a `,p,w` suffix.  No KERNAL
SAVE call.

### disk_load_seq
**In:** A/X = insert callback; `disk_ptr` = filename
**Out:** A = 0, X = 0 on success.  A = 1, X = 0 if the OPEN failed,
READST reported an error (bits 0, 1 or 7) at the end, or the file
was empty.  After a successful OPEN, `disk_seq_bytes` = bytes read
and `disk_seq_lines` = CRs + 1.  `fl_buf` = the drive's status.
**Clobbers:** A, X, Y, `open_buf`, `eof_flag`, `callback`, `fl_buf`,
and what the callback clobbers

The callback is called once per byte with the byte in A, before the
counters are updated; it may clobber A, X, Y and the KERNAL status
byte `$90`.  The loop runs until READST reports EOF (bit 6).  For a
missing file the drive sends one byte with error status; it reaches
the callback before the error is detected.

### disk_save_seq
**In:** A/X = read callback; `disk_ptr` = filename
**Out:** A = 0, X = 0, Z = 1 on success; A = 1, X = 0, Z = 0 if the
OPEN failed or the drive refused the file (status code not `0x`).
After a successful OPEN, `disk_seq_bytes` / `disk_seq_lines` = bytes
and CRs + 1 written.  `fl_buf` = the drive's status.
**Clobbers:** A, X, Y, `open_buf`, `callback`, `fl_buf`, and what
the callback clobbers

The callback returns a byte in A with X = 0, or X = $FF for the end
(the editor's returns A = X = $FF).  The file is opened with `@:`
and `,s,w`.

### disk_abort
**In:** none (the KERNAL mapped)
**Out:** the KERNAL's default channels back (`CLRCHN`: the keyboard in,
the screen out) and CSE's files closed: LFN 2 (`l` / `s` of a SEQ
file), 14 (the status channel) and on the c64 3 (`$`'s listing; the
m65's listing is a `LOAD`, no file).  A `CLOSE` of a
file that is not open does nothing, so with no transfer under way the
call touches neither the bus nor the file table.
**Clobbers:** A, X, Y

The end of a transfer a warm start abandons: RUN/STOP+RESTORE during
`l`, `s` or `$` reaches `cse_refresh`, and a fault in kernel code
`cse_recover`, both through main.md's `refresh_body`.  Without it the
input channel stays the drive and `main_loop`'s next `GETIN` reads the
rest of the file as typed lines; a SEQ file being written is closed on
the drive with the bytes sent so far.

### On m65

The same entries with the same contracts, on the MEGA65 KERNAL's
jump table ([platform_layer.md § Constants](../platform_layer.md#constants),
[§ Disk bank](../platform_layer.md#disk-bank)).  What differs:

- **The units.**  Units 8 and 9 are usually CBDOS's (the internal
  drive or a mounted D81 image; the book, 6-3), every other unit the
  IEC bus's.  disk.s does not tell them apart: the KERNAL routes each
  call.  RUN/STOP+RESTORE during `s`, `$` or `l` on the D81 reaches
  CSE: none of them switches the map (recorded on both ROMs,
  userland_contract.md § 5.5).
  Tested: CBDOS units in xmega65 (Tier X, a D81 on unit 8),
  IEC units in M65Emu (Tier I, a virtual drive on unit 10 —
  [testing.md § The m65 PRG on M65Emu](../testing.md#the-m65-prg-on-m65emu)).
- **`ST`.**  No KERNAL cell is read or written
  ([platform_layer.md § Constants](../platform_layer.md#constants),
  *KERNAL cells*): the status comes from `READSS` (`$FFB7`, as
  `READST`).
  `floppy_read_status`'s device probe is `LISTEN` · `UNLSN` ·
  `READSS`, bit 7 = device not present; the C64 body clears `ST`
  first, which the m65 body cannot and need not do — `LISTEN` starts
  a new operation, and `READSS` reports it.
- **The filename** is read through `disk_ptr` as a plain pointer,
  `(disk_ptr),y`: a filename is always in CSE's own view, so no bank
  is set for it (the directory walk sets `DIR_BANK` on the same
  pointer, and takes no filename).
- **The directory buffer** `DIR_BUF`, `2.D000–2.FFFF` (12 K of the
  source bank —
  [memory_design.md § Memory Map — m65](../memory_design.md#memory-map--m65-mega65-mode)),
  is CSE's only while `$` lists; the help popup also saves the screen
  there ([help.md § Saving the screen](help.md#saving-the-screen)).
  `list_directory` loads `$` into it, not into the user's program
  region: a full D81 directory (296 entries) is under 10 K.
  `PLAT_SETBNK DIR_BANK` gives `LOAD` that bank; the walk reads it
  through `disk_ptr` with `FAR_BANK disk_ptr, DIR_BANK`.  So `$`
  leaves the user's memory alone, as the c64's streamed listing does.
  It overwrites the ROM's font C copy at `2.D000`, which the display
  does not use: the screen keeps the VIC-IV's internal character set
  (CHARPTR `$001800`).
- **The pointer banks.**  `disk_save_prg` reads the program through
  `_io_tmp` as a user address (`FAR_USER _io_tmp`);
  `list_directory`'s reverse-video cell (`@putc_inv`) is written
  through cse_io's `_io_scr`, which `io_putc` has just set to the row
  with the screen's bank.
- **The load target** of a PRG `l` is the user's bank 0
  (`PLAT_SETBNK`'s default `BANK_USER`); a SEQ `l` goes through
  `CHRIN` and the insert callback into the source region, as on
  c64.

### Memory

**ZP** (allocation in [zp.md](zp.md)): `disk_ptr` (2; 4 on m65, a far
pointer: filename pointer, set by the caller and only read; on m65
`list_directory` also walks the loaded directory with it and sets its
bank to `DIR_BANK`), `_io_tmp` (2; 4 on m65, a far pointer whose bank
`disk_save_prg` sets through `FAR_USER`: cse_io's
scratch: the load / save address), `_io_scr` (cse_io's row pointer:
`list_directory`'s reverse-video cell), `cur_device` (1, read).  No
ZP of its own: the user's free `$FB`–`$FE` stay untouched
([userland_contract.md § 3](../userland_contract.md#3-memory-regions)).

**BSS (81 bytes; 82 on m65):**

| Variable | Size | Purpose |
|----------|------|---------|
| `callback` | 2 | SEQ I/O function pointer (first, 2-aligned — § Caveats) |
| `disk_seq_bytes` | 2 | Bytes transferred (last SEQ op; exported) |
| `disk_seq_lines` | 2 | Lines transferred (last SEQ op; exported) |
| `fl_buf` | 32 | Drive status line (left by every transfer) / directory line buffer (exported) |
| `open_buf` | 28 | Filename build buffer for CBM open |
| `eof_flag` | 1 | READST value after the last CHRIN of a SEQ read |
| proc-local `@` scratch | 14 (m65 15) | `_disk_open_name` 2 (the mode and the type), `list_directory` 10 (m65 11: the loaded data's end instead of the EOF byte), `disk_save_prg` 2 (the size) — in BSS, so disk.s's CODE stays read-only |

**Depends on:** log (puts_imm, log_open, log_close), screen (newline), cse_io
(io_putc, io_putdec, io_getc, io_kbhit, _io_scr), strings
(str_dname, str_dir_brk, str_dir_l, str_semi_sp, str_blk_suf,
str_free_suf),
zp (disk_ptr, _io_tmp, cur_device),
KERNAL (the file I/O calls, § Design).

## Design

All file I/O uses direct KERNAL calls: SETLFS, SETNAM, OPEN, CLOSE,
CHKIN, CHKOUT, CHRIN, CHROUT, LOAD, READST, CLRCHN, LISTEN and UNLSN
(the device probe), and on m65 SETBNK.  SAVE is never
called (PRG save writes through CHROUT).

**Device number** comes from `cur_device`, a cross-module byte in
zp.s (default 8, set by the REPL's `$` command with a unit number).

**CBM DOS open strings** are built by `_disk_open_name`, which takes
mode (`r`/`w` in A) and file type (`s` for SEQ, `p` for PRG in X).
It copies the filename from `disk_ptr` into `open_buf` up to its NUL,
after an `@:` for write (save-with-replace), and appends
`,<type>,<mode>` — or only `,<mode>` (the shared tail) if the name
already ends with `,s` / `,p`, or nothing if it ends with `,r` /
`,w` — then opens it on LFN 2 / SA 2 (`_disk_open_buf`, which also
clears the transfer counters).  Shared by the SEQ paths and PRG save.

**The KERNAL sequences** go through small helpers, each call order
unchanged: `_open_lfn` (SETLFS with `cur_device`, the m65's SETBNK,
OPEN — the status channel, the PRG header, LFN 2), `_setlfs` (the
same without the OPEN, before the PRG `LOAD`), `_close2` (CLOSE 2),
`_close2_status` (CLRCHN, CLOSE 2, the status read: every LFN 2
transfer's end), `_disk_fail` (a failed OPEN's status read and
error return), `_seq_open` (the SEQ entries' start: the callback
saved, then `_disk_open_name` with type `s`), `_callback` (`jmp
(callback)`), `_seq_count` (`disk_seq_bytes` + 1, `disk_seq_lines` + 1
on a CR; A, X, Y kept) and `_fail_ret` (A = 1, X = 0).

**SEQ I/O uses callbacks** so disk.s never depends on editor.s.  The
editor passes its insert function for loading and its read function
for saving.  Callbacks are stored in `callback` (2B BSS) and invoked
via `jmp (callback)`.

**No file left open.**  Every entry returns with none of its
logical files open, on success and on error.  The SEQ and PRG-save
paths open LFN 2 through `_disk_open_buf`; when OPEN fails there
(device not present), the KERNAL has already entered LFN 2 in its
file table, so `_disk_open_buf` closes LFN 2 again before returning
C = 1 — otherwise every later OPEN 2 would fail with "file open".
`disk_load_prg` (KERNAL LOAD, LFN 1) closes LFN 1 on both paths.

**SEQ read loop:** After each CHRIN, READST is called immediately
(before the callback) to capture the EOF flag — the callback may
clobber the KERNAL status byte at $90.

**Error channel:** Every transfer (`disk_load_prg`, `disk_save_prg`,
`disk_load_seq`, `disk_save_seq`) ends, after its CLOSE, by reading
the drive's error channel (channel 15) into `fl_buf`, on success and
on error — empty when no drive answers.  (Never between OPEN and
CHKIN: that disrupts the serial bus channel.)  The drive clears its
message once it is read, so this is the only read: a save checks the
code there (a drive can accept the OPEN and still refuse the file —
write protect, disk full — which ST does not show), and the REPL
prints `fl_buf` after `l` / `s` without reading again; `$` prints
`floppy_read_status`'s line.

## Caveats

- PRG load uses KERNAL LOAD (after an OPEN / CHKIN / CHRIN read of
  the header when no address is given); PRG save and both SEQ paths
  use OPEN / CHKOUT or CHKIN / CHROUT or CHRIN / CLOSE.
- Saves use the `@:` prefix: an existing file is replaced silently,
  no "file exists" error.
- A drive's refusal after a successful OPEN is detected by its
  status code after CLOSE (§ Design, Error channel), not as it
  happens: the bytes are sent first.
- An empty SEQ file (0 bytes read) is treated as an error by
  `disk_load_seq` (returns 1).
- `_disk_open_name` uses `open_buf` (28 B BSS) as scratch.
- `callback` is the first BSS byte pair, on an even address
  (`.align 2`, the BSS segment 2-aligned in every production linker
  config): the SEQ paths call it through `jmp (callback)`, and the
  NMOS CPUs take `$xxFF`'s high byte from `$xx00`.
- The routines' mutable locals (`_disk_open_name`'s,
  `list_directory`'s, `disk_save_prg`'s) are BSS in their procs; CODE
  stays read-only
  (memory_design.md § Design Principles).
