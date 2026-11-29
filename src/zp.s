; zp.s — Central zero-page layout definition
; Owner: doc/modules/zp.md
;
; Single source of truth for the entire ZP allocation.  Every ZP variable
; in the project is defined here and exported.  Modules .importzp what they
; need.  The linker places this segment at $02 on c64 (c64_cse.cfg.in,
; c64_trial.cfg) and at $00 of CSE's base page on m65 (m65_cse.cfg).
;
; c64 total: 126 bytes ($02–$7F), none past the segment's end (7 held
; holes, zp.md; see the tail below).
; Allocation table and user-ZP rules: doc/modules/zp.md.
;
; m65: CSE's own base page (0.1F00), shared with no one, so the C64's
; held holes are not reserved there, and the cells zp.md § The m65 base
; page lists live in zp.s's BSS: `.ifdef PLATFORM_C64` around each.

        .setcpu "6502"
ZP_S = 1                        ; platform.inc: the m65 cells are defined here
        .include "platform.inc"

.segment "ZEROPAGE"

.ifdef PLATFORM_M65
; ── the bank state and the stub's targets (m65; mem.md § Interface) ── $00
; hyppo_get_mapping writes at a page start, so um_map is the base page's
; first six bytes.  The resident stub writes the port image under the
; user map (absolute, 0.1Fxx); its CSE entries jump through the targets
; once the CSE map is back.
        .exportzp um_map, userland_zp_buf, um_d030
        .exportzp stub_brk_target, stub_nmi_target, stub_cold_target, stub_x
um_map:         .res 6          ; MAP's X A Z Y operands, the two megabytes
userland_zp_buf: .res ZP_SAVE_LEN ; the user's CPU port: $00, $01
um_d030:        .res 1          ; the user's $D030
stub_brk_target: .res 2         ; where the stub's entries jump, by X:
stub_nmi_target: .res 2         ;   0 BRK, 2 NMI, 4 cold
stub_cold_target: .res 2
stub_x:         .res 1          ; the entry's index across the stub's MAPs
                                ;   (not the stack: the program's SP may be
                                ;   outside page 1)
        .assert um_map = 0, error, "hyppo_get_mapping writes at the page start"

; ── the terminal and the geometry (m65; platform_layer.md § Display) ──
; CSE's own cursor (no KERNAL cell on m65), the key lookahead, and the
; run-time geometry io_geometry (cse_io.s) sets; named at inline sites
; through platform.inc's IO_CX / IO_CY and WIDTH / HEIGHT defines.
; The hot ones only (every character's clamp); the rest of the
; geometry is cse_io.s's BSS — the base page has no room for it.
        .exportzp io_cx, io_cy, io_key, scr_width, scr_last_col
io_cx:          .res 1          ; the cursor column
io_cy:          .res 1          ;   and row
io_key:         .res 1          ; io_kbhit's lookahead (0: none)
scr_width:      .res 1
scr_last_col:   .res 1          ; width - 1

; ── the terminal's colour (m65; cse_io.md § Colour on m65) ──
; Every cell the terminal writes gets io_colour, through _io_col: the
; colour RAM byte of _io_scr's row (_io_scr_setup the offset, io_geometry
; the upper bytes).
        .exportzp _io_col, io_colour
_io_col:        .res 4          ; a far pointer (FAR_SIZE) into the colour RAM
io_colour:      .res 1          ; the colour each written cell gets

; ── the monitor's CPU lens (m65; mem.md § far_user, repl.md § Banks) ──
; One CPU address at a time through the program's bank state: the REPL's
; per-byte staging and pokes, `M`'s pages, the edit guard.
        .exportzp lens_ptr
lens_ptr:       .res 4          ; a far pointer (FAR_SIZE)

; ── main.s: the ESC mode switch (m65; main.md § Layer 4) ──
        .exportzp esc_armed
esc_armed:      .res 1          ; the REPL's last key was ESC: a 4, 5 or 8
                                ;   next switches the mode (D-P2-9)
.endif

; ── main.s: runtime scratch ───────────────────────────────────────────── $02
        .exportzp rp_ptr, rp_ptr2, rp_tmp, rp_tmp2
        FAR_PTR rp_ptr          ; scratch pointer (repl, debugger, breakpoints, log, main; help on m65)
        FAR_PTR rp_ptr2         ; scratch pointer (repl.s)
rp_tmp:         .res 1          ; scratch byte (repl.s, log.s; m65 peek_far)
rp_tmp2:        .res 1          ; scratch byte (repl.s)

; ── asm_line.s: error recovery ────────────────────────────────────────── $08
; m65: plain scratch, zp.s's BSS (below, with cur_project_name).
.ifdef PLATFORM_C64
        .exportzp _asm_saved_sp
_asm_saved_sp:  .res 1          ; saved 6502 SP for asm_error recovery
.endif

; ── asm_vars: assembler I/O + symbol table + expression parser ────────── $09
        .exportzp asm_pc, asm_out, asm_cpu, asm_len
        .exportzp asm_prof, asm_pidx, asm_base, asm_mode
        .exportzp asm_tmp, asm_tmp2
        .exportzp sym_name, sym_val, sym_wide
        .exportzp expr_ptr, expr_val, expr_wide
        FAR_PTR asm_pc          ; current PC (lo, hi)
        FAR_PTR asm_out         ; output buffer pointer (lo, hi)
asm_cpu:        .res 1          ; CPU target: 0=6502, 1=6510, 2=65C02, 3=4510, 4=45GS02
asm_len:        .res 1          ; bytes asm_line emitted for the instruction
.ifdef PLATFORM_C64
warm_guard:     .res 1          ; $0F main.s: cse_recover's re-entry guard
.endif
asm_prof:       .res 1          ; raw packed profile byte
asm_pidx:       .res 1          ; effective profile index
asm_base:       .res 1          ; base opcode from mn_base_op
.ifdef PLATFORM_C64
stop_cooldown:  .res 1          ; $13 main.s: the RUN/STOP edge filter
.endif
asm_mode:       .res 1          ; addressing-mode index (0–15; m65 0–19)
asm_tmp:        .res 1          ; scratch; in asm_line the digit suffix
asm_tmp2:       .res 1          ; scratch; mode_parse's ZPREL zero-page byte
sym_name:       .res 2          ; pointer to NUL-terminated name string
.ifdef PLATFORM_M65
sym_val:        .res 4          ; 32-bit symbol value (expr.md § 32-bit values)
.else
sym_val:        .res 2          ; 16-bit symbol value
.endif
sym_wide:       .res 1          ; width flag: 0=ZP, nonzero=ABS
expr_ptr:       .res 2          ; pointer to PETSCII expression string (in/out)
.ifdef PLATFORM_M65
expr_val:       .res 4          ; 32-bit expression result
expr_wide:      .res 1          ; 0=ZP-eligible, 1=force ABS, 3=FAR
.else
expr_val:       .res 2          ; 16-bit expression result
expr_wide:      .res 1          ; 0=ZP-eligible, 1=force ABS
.endif

; ── asm_src.s: source assembler scratch ───────────────────────────────── $21
        .exportzp _as_wsize
.ifdef PLATFORM_C64
                .res 2          ; $21-$22 unallocated (was _as_ptr; held so later addresses stay put)
.endif
_as_wsize:      .res 1          ; word size or general byte scratch

; ── mn_classify: mnemonic classifier inputs ──────────────────────────── $24
        .exportzp mn_c1, mn_c2, mn_c3
mn_c1:          .res 1          ; first letter (1–26: asm_line's key loop)
mn_c2:          .res 1          ; middle letter
mn_c3:          .res 1          ; last letter

; ── mn6/mn7: hash classifier scratch (only one linked at a time) ──────── $27
        .exportzp mn7_h_tmp, mn6_h_tmp
mn7_h_tmp:                      ; mn7: c3>>2 during fingerprint check
mn6_h_tmp:      .res 1          ; mn6: c1*8 during hash computation

; ── addr_mode.s: mode parser I/O ──────────────────────────────────────── $28
        .exportzp asm_ptr, asm_opr
asm_ptr:        .res 2          ; pointer to argument string
asm_opr:        .res 2          ; output operand bytes (lo, hi)

; ── main.s: the key being dispatched ─────────────────────────────────── $2C
.ifdef PLATFORM_C64
main_key:       .res 1          ; main_loop: the key it dispatches
.endif

; ── cse_io.s: screen I/O scratch ──────────────────────────────────────── $2D
        .exportzp _io_tmp, _io_scr
        FAR_PTR _io_tmp         ; string pointer / putdec dividend
        FAR_PTR _io_scr         ; screen row pointer for io_putc (m65: far, the screen's bank)

; ── disk.s: filename pointer ──────────────────────────────────────────── $31
        .exportzp disk_ptr
        FAR_PTR disk_ptr        ; filename pointer for disk functions

; ── expr.s: expression parser scratch ─────────────────────────────────── $33
; m65: plain scratch, in expr.s's BSS (zp.md § The m65 base page).
.ifdef PLATFORM_C64
        .exportzp _ex_tmp, _ex_digits
_ex_tmp:        .res 2          ; scratch for expression evaluation
_ex_digits:     .res 1          ; digit counter
run_user_pending: .res 1        ; $36 main.s: MODE_* (run_state.inc), set by a
                                ;   command, dispatched by main_loop
.endif

; ── symtab.s: hash table state ────────────────────────────────────────── $37
        .exportzp _st_hash, _st_idx, _st_ptr, _st_nptr, _st_heap
_st_hash:       .res 1          ; computed hash
_st_idx:        .res 1          ; current probe index
_st_ptr:        .res 2          ; pointer to current entry
_st_nptr:       .res 2          ; pointer for name comparison
_st_heap:       .res 2          ; current heap write pointer
.ifdef PLATFORM_C64
                .res 2          ; $3F-$40 unallocated (held so later addresses stay put)
.endif

; ── dasm.s: disassembler scratch ──────────────────────────────────────── $41
        .exportzp _dasm_ptr, _dasm_mne, _dasm_wptr, _dasm_midx, _dasm_mode
        FAR_PTR _dasm_ptr       ; instruction address
.ifdef PLATFORM_C64
                .res 1          ; $43 unallocated (was _dasm_opc; held so later addresses stay put)
.endif
_dasm_mne:      .res 2          ; packed mnemonic (2 bytes)
_dasm_wptr:     .res 1          ; write index into dasm_buf
_dasm_midx:     .res 1          ; mnemonic index
_dasm_mode:     .res 1          ; mode index

; ── editor.s: gap-buffer state ────────────────────────────────────────── $49
        .exportzp gap_lo, gap_hi, buf_base, ed_top_ptr
        .exportzp read_ptr, ed_tmp, ed_scr
        FAR_PTR gap_lo          ; first byte of gap (insert point)
        FAR_PTR gap_hi          ; first byte after gap (read point)
        FAR_PTR buf_base        ; lowest address of buffer
        FAR_PTR ed_top_ptr      ; cached buffer pos for first visible line
        FAR_PTR read_ptr        ; sequential reader/save position (overlaps save_ptr)
        FAR_PTR ed_tmp          ; scratch (16-bit)
        FAR_PTR ed_scr          ; screen pointer for rendering

; ── main.s's cells in the C64's old holes ($0F $13 $2C $36, above) ──────
; main_key, run_user_pending, stop_cooldown, warm_guard (main.md § State):
; ZP on the c64, where the held holes took them; on m65 zp.s's BSS (the
; base page keeps its free bytes).
.ifdef PLATFORM_C64
        .exportzp warm_guard, stop_cooldown, main_key, run_user_pending
.else
        .export warm_guard, stop_cooldown, main_key, run_user_pending
.segment "BSS"
warm_guard:             .res 1
stop_cooldown:          .res 1
main_key:               .res 1
run_user_pending:       .res 1
.segment "ZEROPAGE"
.endif

; ── Cross-module flags ───────────────────────────────────────────────── $57
; Shared 1-byte state bytes read across module boundaries — typically by
; a lower-layer module than the writer.  Hosting them here eliminates
; back-edges that would otherwise arise.  See doc/modules/zp.md for the
; writer/reader table.  c64: in_userland is zp.s's BSS, below — the
; handlers read it while the user's $00-$7F is live (zp.md § What the
; handlers read) — and its byte, $57, is editor.s's ed_cur_col.
        .exportzp state, warm_cont
.ifdef PLATFORM_C64
        .exportzp kernal_out
.endif
        .exportzp ed_dirty, dbg_reason, cur_device
.ifdef PLATFORM_C64
        .exportzp ed_cur_col
ed_cur_col:     .res 1          ; editor.s: the cursor's visual column
.else
        .exportzp in_userland
in_userland:    .res 1          ; $80 = user code running (bit 7: bit/bmi), 0 = kernel,
                                ;   $40 = a transition (bit 6: bit/bvs; platform.inc)
.endif
state:          .res 1          ; 0=STOP, 1=REPL, 2=EDIT
warm_cont:      .res 1          ; 0=fresh prompt, 1=replay line_buf
.ifdef PLATFORM_C64
kernal_out:     .res 1          ; nonzero = KERNAL banked out (batch flag; m65: no
.endif                          ;   KERNAL to bank, mem.s reads it on c64 only)
ed_dirty:       .res 1          ; buffer modified flag
dbg_reason:     .res 1          ; DBG_NONE/RTS/BRK/NMI = 0-3 (dbg_reason.inc)
cur_device:     .res 1          ; floppy device number (default 8)

.ifdef PLATFORM_C64
        .export in_userland
.segment "BSS"
in_userland:    .res 1          ; $80 = user code running (bit 7: bit/bmi), 0 = kernel,
                                ;   $40 = a transition (bit 6: bit/bvs; platform.inc)
.segment "ZEROPAGE"
.endif

; ── Current project name ─────────────────────────────────────────────── $5E
; 17-byte filename stem (FILENAME_MAX + NUL).  Written by repl.s
; (parse_ls_args, get_filename: copy_stem_to_project), cleared by
; editor.s's ed_new; read by editor.s (status bar), asm_src.s (;asm "PROJ"
; log line + save-suggestion emitter), and repl.s (logging).  Hosting
; here eliminates asm_src→repl and editor→repl back-edges.
;
; ZP promotion is partially effective for this 17-byte buffer — the
; `,y` sites are absolute-indexed regardless — and on m65 it is not
; worth the base page: there it is zp.s's BSS, imported with `.import`
; and written bare (no BP_ABS), its far pointers' bank BANK_CSE.
.ifdef PLATFORM_C64
        .exportzp cur_project_name
cur_project_name:       .res 17         ; FILENAME_MAX + 1
.else
        .export cur_project_name, _asm_saved_sp, vec_buf
.segment "BSS"
cur_project_name:       .res 17         ; FILENAME_MAX + 1
_asm_saved_sp:          .res 1          ; saved SP for asm_error recovery
; The KERNAL's vector table as main.s's setup_interrupts reads it through
; VECTOR (cold and warm starts, while CSE has the machine): its IIRQ is
; the KERNAL's handler, which debugger.s's bank_state_swap puts in place
; of a program's at every break.
vec_buf:                .res VEC_SIZE
.segment "ZEROPAGE"
.endif

; ── Shared output-formatter scratch ──────────────────────────────────── $6F
; General repl/log working registers.  Used by:
;   - repl.s's command handlers (cmd_mem, the `d` handler, etc.) as
;     general 16-bit address/count scratch;
;   - log.s's range-line formatters (seg_line / prg_line / free_line /
;     info_line_head / info_line_tail / _range_core) as the calling
;     convention for "range start / range end / highlight flag".
;
; Hosting here keeps asm_src and log free of a back-edge to repl, and
; ZP addressing makes each of the ~240 access sites 1 byte shorter
; than BSS would.
        .exportzp rp_addr, rp_cnt, rp_save, rp_save2
        .exportzp rp_next_lo, _info_mode
rp_addr:        .res 2          ; working address / range start
rp_cnt:         .res 2          ; loop counter / range end
rp_save:        .res 1          ; general scratch byte
rp_save2:       .res 1          ; secondary scratch / highlight flag
rp_next_lo:     .res 2          ; 16-bit scratch (repl.s: the save/load name ptr)
_info_mode:     .res 1          ; cmd_info / free_line mode flag

; ── screen ─────────────────────────────────────────────────────────── $78
; c64: scroll_up's source-row pointer (its destination pointer reuses
; cse_io's transient _io_scr).  Here, not at the C64's free $FB–$FE:
; CSE never writes the user's ZP $80–$FF (userland_contract.md § 2).
; m65: none (scroll_up copies by DMA).
.ifdef PLATFORM_C64
        .exportzp scr_src
scr_src:        .res 2          ; scroll_up source row pointer

; ── unallocated ───────────────────────────────────────────────────────── $7A
; c64: two bytes (disk.s's filename pointer until it read the name
; through disk_ptr), held so every later address stays put; a new ZP
; cell takes them.
                .res 2
.endif

; ── editor.s: the open prompt (editor.md § Find and go-to) ─────────── $7C
; Read by ed_handle_key and main.s's RUN/STOP on every key, so ZP on
; the c64; on m65 zp.s's BSS, as cur_project_name (the base page keeps
; its free bytes).
.ifdef PLATFORM_C64
        .exportzp ed_prompt
ed_prompt:      .res 1          ; 0 none, 1 find, 2 go-to
.else
        .export ed_prompt
.segment "BSS"
ed_prompt:      .res 1          ; 0 none, 1 find, 2 go-to
.segment "ZEROPAGE"
.endif

; ── main.s: the F1 / F2 key chain; editor.s: F3 (main.md § Layer 4) ── $7D
; fk_chain: the chain's next key, its offset into fk_keys + 1, 0 none —
; written by main.s, log_open (an error row) and query_user (a "no").
; ed_quote: nonzero while F3's quote mode is on.  m65:
; zp.s's BSS (the base page keeps its free bytes).
.ifdef PLATFORM_C64
        .exportzp fk_chain, ed_quote
fk_chain:       .res 1
ed_quote:       .res 1
.else
        .export fk_chain, ed_quote
.segment "BSS"
fk_chain:       .res 1
ed_quote:       .res 1
.segment "ZEROPAGE"
.endif

; ── editor.s: the undo (editor.md § Clipboard and line moves) ─────── $7F
; What C=+Z can undo: 0 / 1 nothing, 2 a cut, 3 a cut of the last
; lines, 4 a paste, 5 a move up, 6 a move down.  Every edit ends it:
; gap_buffer.s's gb_insert and gb_backspace store their ed_dirty 1
; here, gb_init its 0.  The last byte: CSE's zero page is full on the
; c64 (__ZP_LAST__, define=yes in cfg).  m65: zp.s's BSS.
.ifdef PLATFORM_C64
        .exportzp ed_undo
ed_undo:        .res 1
.else
        .export ed_undo
.segment "BSS"
ed_undo:        .res 1
.segment "ZEROPAGE"
.endif
