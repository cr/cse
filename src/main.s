; main.s — CSE application shell: cold init, warm start, main loop,
; Owner: doc/modules/main.md
;          permanent interrupt dispatch (ISR-kernel model).
;
; Four-layer architecture:
;   _main           — cold init, one-time setup (jumped to by loader.s)
;   setup_interrupts — vectors → CSE handlers (before any bank-out)
;   cse_recover    — internal CSE fault (unexpected BRK in kernel)
;   cse_end_debug  — user-initiated debug-session termination
;   cse_refresh    — screen recovery (NMI-in-kernel, R cmd; m65:
;                    ESC 4/5/8 after the mode switch)
;   main_loop_top   — iteration top (handler longjmp target)
;
; Interrupt handlers (c64: the vectors never change; m65: IBRK and INMI
; are the program's while it runs, swapped with the bank state):
;   cse_brk_handler  — $0316/$0317 (kernal-in) and $FFFE (kernal-out)
;                      via cse_brk_handler_early.  Unified BRK dispatch.
;   cse_nmi_handler  — $0318/$0319 (kernal-in) and $FFFA (kernal-out)
;                      direct (no early-entry stub).  The 6502 sets I=1
;                      as part of the NMI vector sequence, so no SEI
;                      shim is needed to suppress IRQ interleaving.
;   bank_out_stub    — second-RTI-frame target for IRQ early-entry:
;                      restores the interrupted $01, RTIs original frame.
;
; Gate primitives live in debugger.s:
;   save_userland_state    — called by handlers (userland → kernel).
;   run_user               — RTIs into userland (kernel → userland),
;                            the run mode in A: MODE_JUMP a fresh start
;                            (the sentinel), MODE_RESUME a resume.
;   restore_userland_state — run_user's resume entry (the step chain).
;
; Kernel→userland dispatch from main_loop happens AT TOP LEVEL after
; `jsr exec_line` rts's back: main_loop hands run_user_pending to
; `run_user`.  Commands never RTI while inside a jsr frame — they just
; stage state and rts normally.

        .setcpu "6502"
        .include "platform.inc"
        .macpack longbranch
        .include "macros.inc"

; ── Exports ──────────────────────────────────────────────────
        .export _main
        .importzp state, warm_cont                              ; zp.s
.ifdef PLATFORM_C64
        .import in_userland     ; zp.s's BSS: read with the user's ZP live
.else
        .importzp in_userland
.endif
.ifdef PLATFORM_C64
        .importzp ed_prompt, fk_chain, ed_quote                 ; zp.s
        .importzp warm_guard, stop_cooldown, main_key           ; zp.s: the
        .importzp run_user_pending                              ;   old holes
.else
        .import ed_prompt, fk_chain, ed_quote                   ; zp.s's BSS (zp.md)
        .import warm_guard, stop_cooldown, main_key
        .import run_user_pending
        .importzp esc_armed                                     ; zp.s
.endif
        .export cse_recover, cse_end_debug, cse_refresh
        .export end_debug_body
        .export main_loop_top
        .export cse_brk_handler, cse_nmi_handler
.ifdef PLATFORM_C64                     ; the IRQ early entry: c64 only
        .export cse_brk_handler_early
        .export bank_out_stub
.endif
        .export setup_interrupts

; ── Runtime ZP ───────────────────────────────────────────────
        .importzp rp_ptr

; ── Imports ──────────────────────────────────────────────────
        .import io_init, io_putc, io_sync, io_blip
        .import io_getc, io_clear_eol
        .import _io_scr_setup           ; cse_io.s: the cursor row's pointer
        .importzp _io_scr
        .import reset_screen, restore_colors, newline, theme_init
        .import cursor_row              ; screen.s: splash_row
.ifdef PLATFORM_M65
        .import set_charset             ; screen.s: vic_reset's tail
.endif
        .import disk_abort              ; disk.s (disk.md § disk_abort)
        .import asm_set_cpu, asm_abort  ; asm_src.s (asm_src.md)
        .import cursor_show, cursor_hide
.ifdef PLATFORM_M65
        .import io_cse_keys, screen_mode_set
        .import help_popup              ; help.s (help.md)
.endif
        .import scr_lo, scr_hi
        .import define_ws_syms
        .import cse_zp_end, cse_start
        .import sym_clear
        .import dbg_init, bp_init
        .import save_userland_state, restore_userland_state
        .import run_user
        .import brk_stub
        .import dbg_bp_find
        .import unpatch_all
        .import step_next_pc, arm_step_bp
        .import step_state, step_remaining
        .import step_bp
.ifdef PLATFORM_M65
        .import dbg_step_find           ; breakpoints.s: the step slots' bytes
        .import seed_bank_state         ; debugger.s: take_break's session end
        .import log_warn, str_stk_0, str_map_warn ; take_break's rows
        .importzp um_map                ; zp.s: the stub's miss marker
        .import expr_reset              ; expr.s: no bank, no 32-bit opt-in
.endif
        .importzp dbg_reason, cur_device    ; zp.s
.ifdef PLATFORM_C64
        .importzp kernal_out            ; zp.s (m65: no KERNAL to bank)
.endif
        .import brk_pc, dbg_bp_hit
        .import reg_p, reg_sp
        .import last_cmd, cold_preview_done, step_cleanup
        .import ed_ensure_init
        .import exec_line, read_line, show_prompt, cmd_info
        .import post_run_cleanup, hygiene_after_userland
        .import step_targets_check
        .import log_info                      ; log.s
        .import cur_addr, block_size
.ifdef PLATFORM_M65
        .import cur_flat
.endif
        .import ed_handle_key, enter_editor, leave_editor
        .import ed_render_status        ; F3: the status bar's marker

; ── Imports: strings.s ──────────────────────────────────────
        .import VERSION_STR, s_manual

; ── Constants ────────────────────────────────────────────────
        .include "log.inc"

P_B_FLAG     = $10            ; mask: bit 4 of stacked P

; Reason codes (dbg_reason) — one definition, shared with repl.s.
        .include "dbg_reason.inc"

; The run states (ST_*) and run_user_pending's modes (MODE_*).
        .include "run_state.inc"

; Key codes
CH_ENTER     = 13
CH_STOP      = 3
KEY_HELP     = 132             ; m65: the HELP key (platform_layer.md § Terminal)
KEY_F1       = 133             ; the same codes on both (m65_keys.json)
KEY_F2       = 137
KEY_F3       = 134
CH_DEL       = 20
CH_INS       = 148
CH_CURS_UP   = 145
CH_CURS_DOWN = 17
CH_CURS_LEFT = 157
CH_CURS_RIGHT = 29
CH_HOME      = 19
CH_CLR       = 147
CH_ESC       = $1B




; ── BSS ──────────────────────────────────────────────────────
.segment "BSS"

; warm_guard, run_user_pending, main_key and stop_cooldown are zp.s's
; (c64: the old ZP holes; m65: its BSS) — main.md § State.  The RUN/STOP
; edge filter, stop_cooldown: set to 1 when main_loop processes a STOP
; press (the same hold must not re-trigger through autorepeat) and by
; hygiene_after_userland on an NMI break (STOP was held to cause it; the
; stale CH_STOP in the buffer is swallowed); cleared by main_loop's
; @wait poll as soon as the STOP key is up, so the next press counts.
.ifdef PLATFORM_C64
_irq_saved_a:      .res 1      ; scratch for cse_brk_handler_early's
                                ; @irq_path: user A is saved here
                                ; while we clobber A with the
                                ; bank_out_stub address bytes, then
                                ; restored for the FF48-style push.
.endif

; ── PRG load address ─────────────────────────────────────────
.segment "LOADADDR"
        .word BASIC_START

; ── EXEHDR — BASIC stub ─────────────────────────────────────
; `2026 SYS 2061`: loader_entry is the LOADER segment's first byte.
.ifdef PLATFORM_C64
.segment "EXEHDR"
        .word @next
        .word 2026
        .byte $9E
        .byte "2061", 0
@next:  .word 0
.endif
; m65: `10 SYS 8205` — the loader at $200D (memory_design.md § Memory
; Map — m65).
.ifdef PLATFORM_M65
.segment "EXEHDR"
        .word @next
        .word 10
        .byte $9E
        .byte "8205", 0
@next:  .word 0

; _main's step 11: $00 over the program region, one F018B fill job.
.segment "RODATA"
prog_fill_job:
        .byte DMA_OPT_F018B, $00                ; options, end
        .byte DMA_FILL                          ; command
        .word PROG_HI - PROG_LO + 1             ; count
        .byte $00, $00, $00                     ; source: the fill byte
        .word PROG_LO                           ; target
        .byte BANK_USER
        .byte $00                               ; sub-command
        .word 0                                 ; modulo

; setup_interrupts: IBRK, INMI -> the stub; the stub's BRK, NMI
; targets -> the handlers.
        .import stub_brk, stub_nmi, stub_back
        .importzp stub_brk_target
vec_new:
        .word stub_brk, stub_nmi
        .word cse_brk_handler, cse_nmi_handler
        .import vec_buf         ; zp.s's BSS (debugger.s reads it too)
.endif

; The key chains (main.md § Layer 4): F1 and F2 type these keys, each
; chain ended by 0; fk_chain holds the next key's offset + 1 (0: none).
; Letters as PETSCII numbers (a $41, g $47, s $53): ca65's char literals
; follow the target.
.segment "RODATA"
fk_keys:
FK_F1 = * - fk_keys + 1
        .byte $41, CH_ENTER, $47, CH_ENTER, 0                   ; a, g
FK_F2 = * - fk_keys + 1
        .byte $41, CH_ENTER, CH_CURS_UP, CH_ENTER               ; a, the save line
        .byte $53, CH_ENTER, $47, CH_ENTER, 0                   ; s, g

; ── CODE ────────────────────────────────────────────────────
.segment "CODE"

; ═════════════════════════════════════════════════════════════
; Layer 1: _main (cold init)
; ═════════════════════════════════════════════════════════════
.proc _main
        ; ── 1. Keyboard / charset-switch setup ──
.ifdef PLATFORM_C64
        lda #$80                ; every key repeats (bit 7 set: the
        sta KEY_REPEAT          ;   KERNAL ignores bit 6 then)
        sta CHARSET_LOCK
.else
        M45_EOM                 ; the cold start's hold (stub_cold's MAPs)
        jsr io_cse_keys         ; SYSFLAGS: raw F-keys, Mega+Shift locked
.endif

        ; ── 2. Save $01-$7F to KBSS ──
        ; ── 3. Unmap BASIC ROM ──
        ; m65: both absent — Q is a Hypervisor reset, and the CSE map
        ; has no BASIC ROM in it (doc/modules/main.md § Layer 1).
.ifdef PLATFORM_C64
        ldx #$7E
@save_zp:
        lda CPU_PORT,x
        sta COLD_ZP,x
        dex
        bpl @save_zp
        ; CSE's ZP held BASIC's bytes (CHRGET at $73-$8A, the FP work
        ; area): every cell starts at 0, as BSS does (the m65 loader
        ; clears CSE's base page the same way).
        lda #0
        ldx #$7D
@zero_zp:
        sta $02,x               ; $7F down to $02
        dex
        bpl @zero_zp

        lda CPU_PORT
        and #$FE
        sta CPU_PORT
.endif

        ; ── 4. Install interrupt hooks BEFORE any bank-out ──
        jsr setup_interrupts

        ; ── 5. Init debugger: bp table (cold init only — it survives
        ;       cse_recover), then step state + reg_* ──
        jsr bp_init
        jsr dbg_init

        ; ── 6. Symbol table ──
        ; Must precede any sym_define caller (define_ws_syms, step 8).
        ; See doc/modules/main.md § Caveats — cold-init sequence
        ; prerequisite.
        jsr sym_clear

        ; ── 7. Init editor buffer ──
        jsr ed_ensure_init

        ; ── 8. Workspace symbols ──
        jsr define_ws_syms

        ; ── 9. CPU mode default ──
.ifndef DEFAULT_CPU
        .fatal "DEFAULT_CPU: the Makefile defines it (build_system.md)"
.endif
        lda #DEFAULT_CPU
        jsr asm_set_cpu         ; and the REPL's CPU asm_abort restores

        ; ── 10. Fill free ZP with $FF (m65: CSE's base page; c64:
        ;       none is free, zp.md) ──
.ifdef PLATFORM_M65
        jsr cse_zp_end
        tax
        lda #$FF
@zp:    cpx #ZP_FILL_END        ; compared first: the page may be full
        bcs @zp_done
        sta ZP_BASE,x
        inx
        bcc @zp                 ; (always: C=0 from the cpx)
@zp_done:
.else
        .import __ZP_LAST__
        .assert __ZP_LAST__ = ZP_FILL_END, error, "c64: a free ZP byte, which cold init would fill"
        .import __BORDER_RUN__, __BORDER_SIZE__
        .assert __BORDER_RUN__ + __BORDER_SIZE__ <= $A000, error, "c64: the border's code reaches BASIC ROM (build_system.md § Main build)"
.endif

        ; ── 11. Fill free workspace with $00 ──
.ifdef PLATFORM_M65
        ; the program region, by one DMA fill job (its list in RODATA,
        ; flat in bank 3); this wipes the PRG image and the loader
        lda #BANK_CSE
        sta DMA_LIST_BANK
        lda #>prog_fill_job
        sta DMA_LIST_HI
        lda #<prog_fill_job
        sta DMA_START_ENH
.else
        ; by pages, up to cse_start's
        jsr cse_start           ; X = its page
        ldy #<WORKSTART         ; (0: page-aligned)
        sty rp_ptr
        lda #>WORKSTART
        sta rp_ptr+1
        tya
@work:  sta (rp_ptr),y
        iny
        bne @work
        inc rp_ptr+1
        cpx rp_ptr+1
        bne @work
        .assert <WORKSTART = 0, error, "the workspace fill goes by pages"
.endif

        ; ── 12. I/O + screen ──
        jsr io_init
        jsr theme_init
        jsr reset_screen
        jsr set_charset

        ; ── 13. Global state ──
        jsr reset_globals

        ; ── 14. Splash ──
.ifdef PLATFORM_C64
        lda #SCREEN_HEIGHT - 10
.else
        lda scr_last_row
        sec
        sbc #12                 ; height − 13: the m65 rows are three more
.endif
        jsr splash_row
        lda #<VERSION_STR
        ldx #>VERSION_STR
        jsr log_info
        jsr newline
        sec                     ; splash mode
        jsr cmd_info
        jsr newline
        lda #<s_manual
        ldx #>s_manual
        jsr log_info
        jsr prompt_row

        ; ── 15. Enter the REPL (SP = STACK_TOP).  Splash is already
        ;       drawn; the prompt is drawn by main_loop_top's first
        ;       `jsr show_prompt`.
        jmp main_loop_top
.endproc

; ═════════════════════════════════════════════════════════════
; Layer 3: Reason-named warmstart entry points.
;
; Three composable entry points, each named after the reason it
; was reached.  They share three rts-returning body subroutines:
;   hw_reinit_body  — HW + software re-init ($01, vectors,
;                     dbg state, globals, I/O, theme, charset).
;   end_debug_body  — discard any active debug context; unpatch_all
;                     so the program as-written is what's in memory.
;   refresh_body    — reset screen, draw prompt row, position cursor.
;
; Order is load-bearing: cse_refresh sits immediately before
; main_loop_top so its tail falls through (saves the trailing
; `jmp main_loop_top`).  Body subroutines live further down in the
; file (after the BRK/NMI handlers).
;
; See doc/memory_design.md § Warmstart entry points for the
; invariants (editor and breakpoint-table survival).
; ═════════════════════════════════════════════════════════════

; ── cse_recover — internal CSE fault recovery ────────────────
; Reset SP first, then call the bodies as balanced jsr-subs.  The
; `ldx #STACK_TOP / txs` discards whatever kernel frames were on the
; stack when the fault struck.
cse_recover:
        lda warm_guard
        bne @hard_fail
        inc warm_guard

        ldx #STACK_TOP
        txs
        jsr hw_reinit_body
        jsr end_debug_body              ; fault → context is suspect
        jsr refresh_body

        dec warm_guard                  ; 1 → 0
        beq main_loop_top               ; (always: Z from the dec)

@hard_fail:
        PLAT_COLD_START         ; the machine's cold start — last resort

; ── cse_end_debug — explicit debug-session termination ──────
cse_end_debug:
        ldx #STACK_TOP
        txs
        jsr end_debug_body
        jmp main_loop_top

; ═════════════════════════════════════════════════════════════
; cse_exit_to_basic — `Q`: main_loop finds state = ST_STOP (it sits
; here, in main_loop's branch range)
; ═════════════════════════════════════════════════════════════
cse_exit_to_basic:
.ifdef PLATFORM_M65
        lda #QUIT_MARK0         ; the quit marker: the reset boots the D81
        sta QUIT_HANDOFF        ; again, whose stub ends at READY on it
        lda #QUIT_MARK1
        sta QUIT_HANDOFF + 1
        sei                     ; the Hypervisor reset: banks 2-3 reloaded,
        HYPPO HYPPO_RESET, HYPPO_TRAP   ; the KERNAL boots BASIC 65
.endif
.ifdef PLATFORM_C64
        sei
        lda #$00
        sta CHARSET_LOCK
        sta KEY_REPEAT          ; the KERNAL's 0 (CINT leaves it)
        KCALL RESTOR
        BANK_FORCE_OUT          ; COLD_ZP is under the KERNAL
        ldx #$7E
@rzp:   lda COLD_ZP,x           ; $7F down to $02, then $01 last
        sta CPU_PORT,x
        dex
        bpl @rzp
        cli
        lda #0
        sta BASIC_START - 1
        KCALL CINT             ; KERNAL CINT
        jmp (BASIC_WARM)
.endif

; ── run_line — line_buf through exec_line, then its run ─────
; RETURN in the REPL (main_loop) and a gate's replay (main_loop_top,
; warm_cont) alike: run_user_pending cleared first, so the dispatch
; after exec_line sees only what this command set — MODE_JUMP a fresh
; start (the sentinel), MODE_RESUME a resume; else the next prompt,
; and back to the caller (main_loop's, main_loop_top's loop).
run_line:
        lda #0
        sta run_user_pending
        jsr exec_line
        lda run_user_pending    ; MODE_JUMP: the sentinel; MODE_RESUME
        beq @no_run
        jmp run_user
@no_run:
        jmp show_prompt

; ── cse_refresh — user asked for the view back ──────────────
; Keeps the debug session, so SP goes to reg_sp (the user's SP at the
; break; $FF without a session): the user's stack above it — the
; brk_stub sentinel, the program's own pushes — must survive the
; kernel's calls.  Falls through into main_loop_top (saves the
; trailing `jmp`).
cse_refresh:
        ldx reg_sp
        txs
        jsr refresh_body

; ═════════════════════════════════════════════════════════════
; Layer 4: main_loop_top / main_loop
;
; main_loop_top is the target of:
;   * cse_brk_handler's longjmp (handler_finalize) — SP = reg_sp.
;   * cse_recover and cse_end_debug (both SP = STACK_TOP) — warmstart
;     `jmp`s; cse_refresh (SP = reg_sp) falls through directly above.
;   * `_main`'s final jmp (SP = STACK_TOP).
; All are valid entries.  Its loop calls main_loop, one iteration (a
; key, or a key chain's), whose stack use is balanced: every key's
; handler returns, most by a tail call.
; ═════════════════════════════════════════════════════════════
main_loop_top:
        cli                     ; (state = ST_STOP: main_loop leaves)
        ; Warmstart continuation dispatch.  A gate may have set
        ; warm_cont before jumping to a warmstart entry point; honour
        ; it by replaying line_buf as RETURN runs it (run_line), its
        ; run dispatched there: back here with run_user_pending set,
        ; @check_post_run would take it for "just returned from
        ; userland" and report a break at the program's start.  See
        ; doc/modules/main.md § Layer 4.
        lda warm_cont
        beq @check_post_run
        lda #0
        sta warm_cont           ; consume
        jsr run_line            ; replay the gated command
        jmp @loop

@check_post_run:
        ; Post-run cleanup if we just came back from userland.
        ; run_user_pending is non-zero iff a command (j/g/c/t/o) set
        ; it on this cycle — the "just returned from userland" signal,
        ; on clean brk_stub exits (DBG_RTS) as after a break or
        ; a step chain (its steps resume inside the handler, so the
        ; flag is still set at the chain's end).  A live session's
        ; dbg_reason is not the signal: cse_refresh (R, the
        ; prompt's NMI, m65 ESC 4 / 5 / 8) reaches this pass with the
        ; flag clear and shows the prompt alone, not the panel again
        ; (main.md § main_loop_top).
        lda run_user_pending
        beq @prompt
        jsr post_run_cleanup
        lda #0
        sta run_user_pending    ; consume
@prompt:
        jsr show_prompt
@loop:  jsr main_loop
        jmp @loop

; main_loop — one iteration, called by main_loop_top's loop: a key
; (or a key chain's) handled; every handler returns, most by a tail
; call (a command that runs the program leaves through run_user, a
; redraw through cse_refresh, Q through cse_exit_to_basic: each resets
; SP itself).
;
; RUN/STOP handling (STOP in REPL enters editor; STOP in editor leaves):
; a single `stop_cooldown` flag covers both the post-NMI stale-STOP
; case and the post-toggle bounce case.  Set to 1 whenever we ignore
; a STOP we've already consumed (or hygiene_after_userland on an NMI
; break).  Cleared by the poll at @wait as soon as KERNAL STOP ($FFE1)
; reports the key released (Z=0).  Any STOP received while the flag is
; set is silently swallowed; once the user releases, the next fresh
; press is honoured.  No wait loops, no buffer drain.
main_loop:
        lda state
        beq cse_exit_to_basic
        ldx fk_chain            ; a key chain (F1 / F2): its next key
        beq @read               ;   instead of the keyboard (main.md
        lda fk_keys - 1,x       ;   § Layer 4)
        beq @chain_end
        inc fk_chain
        sta main_key
        bne @key                ; (always: fk_chain ≠ 0 after the inc)
@chain_end:
        sta fk_chain            ; A = 0: the chain is over
@read:
        jsr cursor_show

@wait:  ; Poll for release (clears cooldown) or a buffered key.
        ;
        ; IO_STOP_DOWN (platform.inc): on c64 the KERNAL keyscan's
        ;   STOP-key shadow STKEY ($91: $7F = down) read directly — not
        ;   KERNAL STOP ($FFE1), whose $F6ED clears the key buffer's
        ;   count $C6 while STOP is down, which would swallow every
        ;   CH_STOP (and any typed-ahead keys) before we read them;
        ;   on m65 the KERNAL's SCANSTOPKEY.
        IO_STOP_DOWN
        beq @still_down
        lda #0
        sta stop_cooldown
@still_down:
        IO_KBHIT                ; kb buffer count (non-blocking kbhit)
        beq @wait
        jsr io_getc
        sta main_key
        jsr cursor_hide
@key:
.ifdef PLATFORM_M65
        lsr esc_armed           ; ESC 4 / 5 / 8: the mode switch; any
        bcc @no_esc             ; key ends the sequence (1 -> 0).  ESC
                                ; is armed in the REPL only, so the
                                ; editor never switches (D-P2-9)
        lda main_key
        cmp #'4'
        beq @mode
        cmp #'5'
        beq @mode
        cmp #'8'
        bne @no_esc
@mode:  jsr screen_mode_set
        jmp cse_refresh         ; (SP reset: this frame is dropped)
@no_esc:
        lda main_key            ; HELP: the help popup, in either state
        cmp #KEY_HELP           ;   (help.md); C = 1 when RUN/STOP closed
        bne @no_help            ;   it — the key still held must not
        jsr help_popup          ;   toggle the editor
        bcc @done
        lda #1
        sta stop_cooldown
        rts
@no_help:                       ; A = main_key
.else
        lda main_key            ; (cursor_hide took A)
.endif
        cmp #CH_STOP
        bne @not_stop
        lda stop_cooldown
        bne @read               ; cooldown active → swallow (a read key:
                                ;   no chain runs)
        inc stop_cooldown       ; 0 → 1: armed until the key is up
        lda state
        cmp #ST_REPL
        bne @stop_edit
        jmp enter_editor
@stop_edit:                     ; state = ST_EDIT (0 left in main_loop)
        lda ed_prompt           ; a prompt open: RUN/STOP is the editor's,
        bne @to_editor          ;   which ends it (editor.md § Find and go-to)
        jmp leave_editor
.ifdef PLATFORM_M65
@done:  rts                     ; (in the keys' branch range; c64: DEL's)
.endif
@not_stop:                      ; A = main_key
        ldx ed_prompt           ; a prompt open: every key is its own,
        bne @to_editor          ;   F1-F3 too (main.md § Keyboard)
        ldx #FK_F1
        cmp #KEY_F1
        beq @chain
        ldx #FK_F2
        cmp #KEY_F2
        beq @chain
        cmp #KEY_F3
        bne @no_fkey
        lda ed_quote            ; F3: quote mode on / off
        eor #1
        sta ed_quote
        lda state               ; the REPL: silent; the editor: the
        cmp #ST_EDIT            ;   status bar's marker
        bne @done
        jmp ed_render_status
@chain: stx fk_chain            ; F1 / F2: the chain's first key next
        lda state
        cmp #ST_EDIT
        bne :+
        jsr leave_editor        ; from the editor: to the REPL first
:       jsr show_prompt         ; a fresh prompt on the cursor's row
        jmp io_clear_eol
@no_fkey:
        lda state
        cmp #ST_EDIT
        bne @repl_mode
@to_editor:
        lda main_key
        jmp ed_handle_key

@repl_mode:
        lda main_key
.ifdef PLATFORM_M65
        cmp #$09                ; TAB: nothing in the REPL, not a printable
        beq @done               ; (main.md § REPL mode keys; the editor's tab)
.endif

        cmp #CH_ENTER
        bne @not_enter
        jsr read_line
        ; Cursor intentionally NOT homed to col 0 here.  exec_line
        ; receives the cursor wherever the user was when RETURN fired
        ; — typically mid-line at the end of their typed command.
        ; Command handlers reposition as needed:
        ;   - Display emitters (`.`, `m`, `d`) call io_addr_cmd which
        ;     explicitly sets IO_CX=0 to overwrite the prompt row.
        ;   - Log-emitting commands let log_open's auto-advance
        ;     (IO_CX != 0 → newline) move to a fresh row — the
        ;     "enter anywhere" half of log.md's Contract.
        ; Homing IO_CX=0 here would force log_open to see a
        ; "safe at col 0" state and skip its advance, overwriting
        ; the user's typed command line.
        jmp run_line
@not_enter:

        cmp #CH_DEL
        bne @not_del
        jsr prompt_col          ; X = the column after a prompt's ':', or 0
        cpx IO_CX
        bcs @reject
        dec IO_CX
        ldy IO_CX
@del_loop:
        iny
        FAR_LDA _io_scr
        dey
        FAR_STA _io_scr
        iny
        cpy LAST_COL
        bcc @del_loop
        bcs @blank_last         ; (always)
@not_del:

        cmp #CH_INS
        bne @not_ins
        jsr _io_scr_setup       ; _io_scr = the cursor's row
.ifdef PLATFORM_C64
        ldy #SCREEN_WIDTH - 2
.else
        ldy scr_last_col
        dey
.endif
        cpy IO_CX
        bcc @blank_last         ; cursor at the last column: nothing to shift
@ins_loop:                      ; move cols IO_CX..LAST_COL-1 one right
        FAR_LDA _io_scr
        iny
        FAR_STA _io_scr
        dey
        cpy IO_CX
        beq @ins_blank          ; ends at IO_CX, also when it is 0
        dey
        bpl @ins_loop           ; always (Y <= LAST_COL-2)
@ins_blank:
        lda #$20                ; Y = IO_CX: the opened space
        FAR_STA _io_scr
@blank_last:                    ; DEL and INS: the last column blank
        lda #$20
        ldy LAST_COL
        FAR_STA _io_scr
.ifdef PLATFORM_C64
@done:
.endif
        rts

@reject:                        ; (in every key's branch range)
        jmp io_blip
@not_ins:

        cmp #CH_CURS_UP
        bne @not_up
        lda IO_CY
        beq @reject
        dec IO_CY
        jmp io_sync
@not_up:

        cmp #CH_CURS_DOWN
        bne @not_down
        lda IO_CY
        cmp LAST_ROW
        bcs @reject
        inc IO_CY
        jmp io_sync
@not_down:

        cmp #CH_CURS_LEFT
        bne @not_left
        lda IO_CX
        beq @reject
        dec IO_CX
        rts
@not_left:

        cmp #CH_CURS_RIGHT
        bne @not_right
        lda IO_CX
        cmp LAST_COL
        bcs @reject
        inc IO_CX
        rts
@not_right:

        cmp #CH_HOME
        bne @not_home
        jsr prompt_col          ; after the row's prompt, else column 0
        stx IO_CX
        rts
@not_home:

.ifdef PLATFORM_M65
        cmp #CH_ESC             ; ESC only arms: the next key may pick a
        bne @not_esc            ;   mode; the screen is kept (main.md)
        inc esc_armed           ; 0 → 1
        rts
@not_esc:
.endif
        cmp #CH_CLR             ; CLR: the row becomes an empty prompt (the
        bne @default            ;   C64's $1B, CTRL+[, is typed as any
        jsr show_prompt         ;   control code; the redraw is the NMI's)
        jmp io_clear_eol
@default:
        lda IO_CX
        cmp LAST_COL
        bcs @reject
        lda main_key
        jmp io_putc

; ── prompt_col — the cursor row's address prompt: X = the column after
; its ':' (DEL stops there, HOME goes there), 0 on a row without one.
; _io_scr = the cursor's row on return.  Clobbers: A, Y.
prompt_col:
        jsr _io_scr_setup       ; _io_scr = the cursor's row
.ifdef PLATFORM_C64
        ldx #0                  ; a prompt: ':' in column 4 (`AAAA:`)
        ldy #4
        FAR_LDA _io_scr
        cmp #$3A
        bne :+
        ldx #5
:
.else
        ; the prompt found by its shape: hex digits and '.' from
        ; column 0, then ':' in columns 4-8 (`AAAA:`, `H.AAAA:` up to
        ; `HHH.AAAA:`; main.md § REPL mode keys)
        ldy #$FF
@pr:    iny
        cpy #9
        bcs @no_pr
        FAR_LDA _io_scr
        and #$7F                ; (the cursor's reverse bit)
        beq @no_pr              ; '@'
        cmp #$2E                ; '.'
        beq @pr
        cmp #$3A
        beq @colon
        cmp #$07                ; 'a'-'f' ($01-$06)
        bcc @pr
        cmp #$30                ; '0'-'9'
        bcc @no_pr
        cmp #$3A
        bcc @pr
@no_pr: ldy #0
@colon: cpy #4
        bcs :+
        ldy #0                  ; ':' before column 4: no prompt
:       tya
        tax                     ; X = the colon's column (or 0)
        beq :+
        inx
:
.endif
        rts

; ═════════════════════════════════════════════════════════════
; setup_interrupts — install all four vectors.
; Direct stores to $0316/$0318 (page-3) AND $FFFA/$FFFE (RAM shadows).
; Writes to $FFFA/$FFFE pass through to RAM regardless of $01 bit 1.
; MUST run before any bank-out in cold init.
; Clobbers: A.
; ═════════════════════════════════════════════════════════════
; m65 (main.md § setup_interrupts): the KERNAL's vector table through
; VECTOR, interrupts held off around it (book I-80); no RAM shadows.
; Clobbers: A, X, Y.
.proc setup_interrupts
.ifdef PLATFORM_C64
        lda #<cse_brk_handler
        sta IBRK_VEC
        lda #>cse_brk_handler
        sta IBRK_VEC + 1
        lda #<cse_nmi_handler
        sta INMI_VEC
        sta NMI_VEC_RAM
        lda #>cse_nmi_handler
        sta INMI_VEC + 1
        sta NMI_VEC_RAM + 1
        lda #<cse_brk_handler_early
        sta IRQ_VEC_RAM
        lda #>cse_brk_handler_early
        sta IRQ_VEC_RAM + 1
        rts
.else
        php
        sei
        sec                     ; read the table
        ldx #<vec_buf
        ldy #>vec_buf
        KCALL VECTOR
        ldx #3
@v:     lda vec_new,x
        sta vec_buf + VEC_IBRK,x
        lda vec_new + 4,x
        sta stub_brk_target,x   ; and stub_nmi_target
        dex
        bpl @v
        clc                     ; write it back
        ldx #<vec_buf
        ldy #>vec_buf
        KCALL VECTOR
        plp
        rts
        .assert VEC_INMI = VEC_IBRK + 2, error, "IBRK and INMI are adjacent"
.endif
.endproc

; ── reset_globals ────────────────────────────────────────────
reset_globals:
        lda #ST_REPL
        sta state
        lda #$10
        sta block_size
        lda #0
        sta block_size+1
        sta cur_addr
        sta run_user_pending
.ifdef PLATFORM_M65
        sta cur_flat            ; a CPU address (repl.md § Banks)
.endif
        lda #$08
        sta cur_device
.ifdef PLATFORM_M65
        lda #>WORKSTART
.endif
        sta cur_addr+1          ; cur_addr = workstart ($0800: the device
        rts                     ;   number's value too; m65 $2000)

.ifdef PLATFORM_C64                     ; m65: screen.s's ($0E through BSOUT)
set_charset:
        lda VIC_MEMCTL
        ora #$02
        sta VIC_MEMCTL
        rts
.endif

splash_row = cursor_row                 ; row A, column 0, io_sync

.ifdef PLATFORM_C64                     ; doc/platform_layer.md § IRQ early entry
; ═════════════════════════════════════════════════════════════
; cse_brk_handler_early — $FFFE RAM-shadow entry (kernal-out).
;
; Replicate KERNAL $FF48's Y/X/A push prologue, then test the B flag:
;   B=1 → BRK: fall into cse_brk_handler (banking doesn't matter;
;         handler longjmps anyway).
;   B=0 → real IRQ during kernal-out: synthesise a second RTI frame
;         pointing at bank_out_stub, bank KERNAL in, JMP $EA31.
;         The KERNAL IRQ body's RTI pops our second frame → lands at
;         bank_out_stub → banks KERNAL out → RTIs original frame.
; ═════════════════════════════════════════════════════════════
        SEG_BORDER              ; to hw_reinit_body: the user's $01 is live
cse_brk_handler_early:
        ; $FFFE RAM-shadow entry (CPU vectored here because KERNAL was
        ; banked out at the moment of interrupt).  Entry stack from
        ; CPU push: [PChi, PClo, P] (top = P).  A, X, Y are user's
        ; live values.  Classify BRK (B=1) vs IRQ (B=0) via stacked P
        ; while preserving A/X/Y.
        ;
        ; Two subtleties we have to honour:
        ;   a) `tsx` clobbers X — so we push user X BEFORE tsx to
        ;      preserve it.
        ;   b) `pla` resets N/Z from the pulled value — so we branch
        ;      on the B-flag result BEFORE any pla.
        ;
        ; BRK path: we've already pushed A and X in the right FF48
        ; order; pushing Y completes the FF48-style prologue and we
        ; jump straight into cse_brk_handler.
        ; IRQ path: unwind the A/X pushes back into registers and
        ; jump to @irq_path, which sees the untouched [PChi, PClo, P]
        ; stack layout it expects.
        pha                     ; save user A
        txa
        pha                     ; save user X
        tsx                     ; X = current SP (user X safely on stack)
        lda $0103,x             ; stacked P sits 3 bytes above current SP
        and #P_B_FLAG
        beq @to_irq_path        ; Z=1 → B=0 → real IRQ

        ; B=1 (BRK): finish the FF48-style prologue (push Y), go.
        tya
        pha
        jmp cse_brk_handler

@to_irq_path:
        ; Unwind A/X so the stack is back to CPU-push state
        ; [PChi, PClo, P] and A/X are in registers as entry.
        pla
        tax
        pla                     ; on into @irq_path

        ; B=0 (real IRQ during kernal-out): surgery plan
        ;
        ;   Current stack (top → bottom): P, PClo, PChi.
        ;
        ;   Insert a second frame *above* the existing one so
        ;   $EA81's concluding RTI pops OUR frame (→ bank_out_stub),
        ;   then bank_out_stub's RTI pops the original frame (→
        ;   interrupted PC).  Then push Y/X/A so $EA81's opening
        ;   PLA/TAY/PLA/TAX/PLA sequence finds user's regs where it
        ;   expects them.
        ;
        ;   Final stack layout for `jmp $EA31`:
        ;     Y  X  A  (our P, PClo, PChi = bank_out_stub)  $01  orig P PCL PCH
        ;
        ;   RTI-expected push order is PChi, PClo, P (so P ends up
        ;   on top of the 3).
@irq_path:
        ; User A/X/Y are still in registers (@to_irq_path restored them
        ; from the early-classification pushes).  We need user A for the
        ; FF48-style push below, but loading the bank_out_stub address
        ; bytes will clobber A.  Stash user A in a dedicated BSS byte
        ; first (rather than a shared ZP scratch — the interrupted code
        ; may be mid-use of ZP temps).
        sta _irq_saved_a
        lda CPU_PORT
        pha                     ; the interrupted $01, for bank_out_stub
        lda #>bank_out_stub
        pha
        lda #<bank_out_stub
        pha
        php                     ; clean P for bank_out_stub's RTI target
        ; Replicate $FF48's A/X/Y push so $EA81's pla/tay/pla/tax/pla
        ; gets user's real registers.
        lda _irq_saved_a
        pha                     ; user A
        txa
        pha                     ; user X
        tya
        pha                     ; user Y
        lda #BANK_IN
        sta CPU_PORT
        jmp KERNAL_IRQ_BODY

; bank_out_stub — RTI target for the IRQ surgery above.  Restores
; $01 to the interrupted code's value (pushed by @irq_path under the
; second frame: $35, $34, ... exactly as it was), then RTIs the
; original (outer) frame.  _irq_saved_a is free again by now.
bank_out_stub:
        sta _irq_saved_a        ; preserve A across the $01 restore
        pla
        sta CPU_PORT
        lda _irq_saved_a
        rti
.endif ; PLATFORM_C64

; ═════════════════════════════════════════════════════════════
; cse_brk_handler — unified BRK dispatcher.
; Entered via $0316 (kernal-in, after $FF48 pushed Y/X/A) OR from
; cse_brk_handler_early (same stack shape after its prologue).
; ═════════════════════════════════════════════════════════════
cse_brk_handler:
        cld                     ; user code may have left D set; every
                                ; adc/sbc below and in the kernel is binary
        bit in_userland
        bmi @userland_brk
        ; Kernel fault — BRK in kernel code (or in a transition, $40,
        ; where no user code runs).
.ifdef PLATFORM_M65
        M45_EOM                 ; the stub's MAPs opened a hold: not for CSE
.endif
        jmp cse_recover
.ifdef PLATFORM_M65
@off:   jmp take_break_off      ; the stack outside page 1: no jsr onto it
.endif

@userland_brk:
        lda #IU_TRANSIT         ; until handler_finalize: an NMI is ignored
        sta in_userland         ;   (m65: the one the hold delivers at its EOM)
.ifdef PLATFORM_M65
        M45_TSY                 ; the stack's page first: a jsr with SPH
        dey                     ;   outside page 1 would write CSE's bank 3
        bne @off
        tsx                     ; and its depth: the program's SP at $28 or
        cpx #STACK_FLOOR - 7    ;   below puts CSE's calls on the KERNAL's
        bcc @off                ;   map record, which it must write (contract § 4)
.endif

        ; Capture user state (Y/X/A/P/PC into reg_*/brk_pc, c64: the
        ; ZP exchange; m65: E set first, take_break — the stack's page
        ; was checked above).
        jsr take_break

        ; BRK-specific fixup (reg_p's bit 4, the B=1 marker, is kept;
        ; c64: its bit 5 cleared by the capture, m65: bit 5 is the
        ; 45GS02's E, kept — debugger.md § `r`):
        ;   brk_pc: subtract 2 (CPU pushed brk_addr + 2), kept in Y / X.
        lda brk_pc
        sec
        sbc #2
        sta brk_pc
        tay
        lda brk_pc+1
        sbc #0
        sta brk_pc+1
        tax

        ; Default classification: DBG_BRK (dbg_bp_hit: the capture's $FF).
        lda #DBG_BRK
        sta dbg_reason

        ; Clean exit via brk_stub?  User's top-level RTS popped the
        ; sentinel, landing at brk_stub where this BRK fired.  Promote
        ; to DBG_RTS (alive-but-terminal) and reset brk_pc := cur_addr
        ; so the display layer shows a user-meaningful address.
        cpy #<brk_stub
        bne @not_clean
        cpx #>brk_stub
        bne @not_clean
        lda cur_addr
        sta brk_pc
        lda cur_addr+1
        sta brk_pc+1
        lda #DBG_RTS
        sta dbg_reason
@fin:   jmp handler_finalize

@not_clean:
        ; User-visible bp hit?  (A = its slot, $FF on a miss.)
        tya
        jsr dbg_bp_find
        sta dbg_bp_hit
        bcc @fin

@not_bp:
        ; Step BRK match?  (c64: step_bp = bp_table + 32; last 2 slots.)
        lda step_state
        beq handler_finalize    ; not stepping — unplanned user BRK
        lda step_remaining
        ora step_remaining+1
        beq handler_finalize    ; stepping done, finalise

.ifdef PLATFORM_M65
        lda brk_pc              ; the break's physical byte against the
        ldx brk_pc+1            ;   step slots' (breakpoints.md)
        jsr dbg_step_find
        bcs @fin                ; not a step slot's
.else
        ldx #4                  ; the two step slots, 4 bytes apart
@slot:  lda step_bp,x
        cmp brk_pc
        bne @next
        lda step_bp+1,x
        cmp brk_pc+1
        beq @chain
@next:  dex
        dex
        dex
        dex
        bpl @slot
        bmi handler_finalize    ; (always)
.endif

@chain:
        ; Step chain iteration.  Sequence:
        ;   1. Unpatch current step_bp so step_next_pc sees the
        ;      original opcode at brk_pc.
        ;   2. step_next_pc computes the new targets; step_targets_check
        ;      applies cmd_step's ;!range gate (out of range → stop
        ;      the chain, @chain_oor); arm_step_bp writes them.
        ;   3. dec step_remaining.
        ;   4. jmp restore_userland_state — same door as main_loop's
        ;      resume path; its txs reg_sp releases the BRK+KERNAL
        ;      frame and pushes a fresh RTI frame.  Zero SP creep
        ;      by construction.  restore_userland_state re-patches
        ;      via its internal patch_all.
        jsr unpatch_all
        jsr step_next_pc
        jsr step_targets_check  ; same ;!range gate as cmd_step's
        bcs @chain_oor          ;   first step
        jsr arm_step_bp
        lda step_remaining      ; 16-bit decrement
        bne :+
        dec step_remaining+1
:       dec step_remaining
        jmp restore_userland_state
@chain_oor:
        ; A target is outside the workspace: end the chain here, at
        ; the instruction that would have run (brk_pc), session kept.
        ; step_state bit 7 tells post_run_cleanup to print ";!range"
        ; with the panel (step_cleanup clears it).
        sec
        ror step_state
        jmp handler_finalize

; ── take_break — the handlers' userland path into save_userland_state
; (jsr'd: the frame lies above one return address, as save_userland_state
; expects; it is tail-called).  m65: the handlers have checked the
; stack's page before the jsr (a frame outside page 1 cannot be read,
; nor a return address pushed onto it: take_break_off); then E set
; (CSE runs on the 8-bit stack whatever the program left; the program's
; E is in the frame's P); then the capture: block 6's mask bit still
; set in um_map + 2, the stub's miss marker, means the program's MAP
; hid the I/O and hyppo_get_mapping did not run.  Either break ends
; the session — SP back to STACK_TOP in page 1, CSE's bank state, the
; hygiene, ";!stk 0" or ";!map" (userland_contract.md § 4, § 5.4).
; c64: the same label as save_userland_state.
.ifdef PLATFORM_M65
take_break:
        M45_SEE
        bit um_map + 2          ; V: block 6's bit, the stub's marker
        bvs @no_map
        jmp save_userland_state
@no_map:
        lda #VIC4_KEY0          ; the stub's knock missed too: CSE's
        sta VIC_KEY             ;   registers are the VIC-IV's
        lda #VIC4_KEY1
        sta VIC_KEY
        lda #<str_map_warn      ; ";!map"
        .byte $2C               ; BIT abs: skip the lda (reads $xxA9, xx
                                ;   = <str_stk_0: not I/O, asserted)
take_break_off:                 ; from the handlers: SPH not 1 (E as the
        lda #<str_stk_0         ;   program left it) ";!stk 0"
        M45_SEE                 ; (the ;!map path's SEE again: idempotent)
        ldy #1                  ; the stack back in page 1, at the top
        M45_TYS
        ldx #STACK_TOP
        txs
        pha                     ; the row
        jsr seed_bank_state     ; CSE's map record, $D030, vectors in place
                                ;   (its bank_state_swap), the saved bank
                                ;   state the premise's: not the aborted
                                ;   capture's (m, the lens, the next c)
        jsr end_debug_body      ; the session is over
        inc stop_cooldown       ; (0 from end_debug_body) the STOP still
                                ;   held is not a new press: the hygiene's
                                ;   arming needs DBG_NMI, never stored here
        jsr hygiene_after_userland
        pla
        ldx #>str_map_warn
        jsr log_warn
        jmp main_loop_top
        .assert <str_stk_0 < $D0 || <str_stk_0 > $DF, error, "take_break's BIT reads I/O"
.else
take_break = save_userland_state
.endif

; ── handler_finalize ─────────────────────────────────────────
; All non-chain userland-exit paths converge here.  Unpatch BRKs,
; run KERNAL/VIC hygiene (color/border/$D018/sprites/IRQs/kbd/$CC),
; longjmp SP to reg_sp, jump to main_loop_top.  The longjmp to
; reg_sp is the setjmp/longjmp equivalent — it releases the BRK
; frame + handler's own (balanced) jsr chain in one store.
;
; Hygiene runs BEFORE txs because after txs the stack pointer is
; at user's reg_sp — any jsr would push its return address into
; the slot the user's top-level RTS would have popped.  It runs
; HERE, on every return from user code, before main_loop_top's
; post_run_cleanup.  save_userland_state has already put the kernel's
; ZP back by this point, so hygiene's reads of theme_* /
; scr_lo/hi all hit the kernel's ZP view as intended.
; ═════════════════════════════════════════════════════════════
handler_finalize:
        jsr unpatch_all
        jsr hygiene_after_userland
        lda #0                  ; the transition is over: an NMI until here
        sta in_userland         ;   is ignored (the bytes unpatched, the
        ldx reg_sp              ;   hygiene done)
        txs
        jmp main_loop_top

; ═════════════════════════════════════════════════════════════
; cse_nmi_handler — NMI dispatcher.  Reached from both:
;   * $0318 (kernal-in): KERNAL's $FE43 dispatch does SEI + JMP
;     ($0318) and we land here.
;   * $FFFA (kernal-out): CPU fetches the RAM-shadow vector and
;     jumps directly here.
; No SEI needed in either path — the 6502 sets I=1 as part of the
; NMI vector sequence (push PC/P, set I, fetch $FFFA), so IRQs are
; already masked on entry.
;
; At NMI entry A holds the user's live register value.  We can't
; clobber it with `lda in_userland` before deciding the dispatch:
; the userland path must still push it.  Use `bit in_userland`
; instead: bit 7 goes to N, bit 6 to V, independent of A — $80
; userland, 0 kernel, $40 a transition (main.md § NMI dispatch).
; ═════════════════════════════════════════════════════════════
cse_nmi_handler:
        cld                     ; as cse_brk_handler: kernel runs binary
.ifdef PLATFORM_C64
        ; Normalize stack to match $FF48-BRK shape (Y/X/A/P/PClo/PChi)
        ; so save_userland_state can be shared.  The CPU didn't push
        ; A/X/Y on NMI; they're the interrupted code's live values.
        pha                     ; A
        txa
        pha                     ; X
        tya
        pha                     ; Y (top of frame after these three)
        ; RESTORE alone does nothing (main.md § NMI dispatch): RUN/STOP
        ; read from the keyboard, I/O shown for it (a `$34` batch hides
        ; it), `$01` put back as it was.
        lda CPU_PORT
        pha
        ora #%00000111
        sta CPU_PORT
        STOP_KEY_UP
        pla
        sta CPU_PORT            ; (C kept)
        bcc @stop
@back:  pla
        tay
        pla
        tax
        pla
        rti
@stop:
.endif
        bit in_userland
.ifdef PLATFORM_C64
        bvs @back               ; a transition: as RESTORE alone
.else
        bvs @held               ; a transition (the hold delivered it at
.endif                          ;   its EOM, or the tail): as RESTORE alone
        bmi @userland_nmi
        ; Kernel mode: RUN/STOP+RESTORE wants the view back (m65: the
        ; resident stub's stub_nmi read STOP for every NMI already).
        ; The NMI frame on stack is discarded by cse_refresh's
        ; `ldx reg_sp / txs`; debug context (if any) is preserved.
.ifdef PLATFORM_M65
        M45_EOM                 ; the stub's MAPs opened a hold: not for CSE
.endif
        jmp cse_refresh

.ifdef PLATFORM_M65
@held:  M45_EOM                 ; the stub's MAPs opened a hold: not for CSE
        jmp stub_back           ; the KERNAL's frame pulled, rti (the stub
                                ;   is in both maps)
.endif
@userland_nmi:
        ; m65: the KERNAL's NMI entry pushed A X Y Z B — the BRK shape;
        ; c64: pushed above.
        lda #IU_TRANSIT         ; until handler_finalize: an NMI is ignored
        sta in_userland
.ifdef PLATFORM_M65
        M45_TSY                 ; the stack's page first (as the BRK's)
        dey
        bne take_break_off      ; outside page 1: no jsr onto it
        tsx                     ; and its depth (as the BRK's)
        cpx #STACK_FLOOR - 7
        bcc take_break_off
.endif

        jsr take_break

        ; NMI-specific fixup:
        ;   reg_p: clear bit 4 (transport; no BRK semantics; c64: bit 5
        ;   cleared by the capture, m65: bit 5 is E, kept).
        ;   brk_pc: unchanged (NMI pushes exact PC).
        ;   dbg_bp_hit: the capture's $FF.
        lda reg_p
        and #%11101111
        sta reg_p

        lda #DBG_NMI
        sta dbg_reason
        jmp handler_finalize

; ═════════════════════════════════════════════════════════════
; Body subroutines (called by the warmstart entry points above —
; cse_recover / cse_end_debug / cse_refresh, located just before
; main_loop_top).  Balanced jsr-subs — SP discipline is the
; caller's responsibility.  Entry points do the SP reset once
; before jsr'ing in.
; ═════════════════════════════════════════════════════════════

.segment "CODE"

; hw_reinit_body — full HW + software re-init.  Idempotent.
hw_reinit_body:
        BANK_KERNEL
        jsr setup_interrupts
        jsr dbg_init
        jsr reset_globals
        jsr io_init
        jsr theme_init
        jsr restore_colors
        jmp set_charset                 ; tail-call

; end_debug_body — discard any active debug context.  Preserves
; editor state and bp_table; unpatches live breakpoints so the
; user's program memory reflects what they actually wrote.
end_debug_body:
        jsr unpatch_all                 ; first: step_cleanup zeroes the
                                        ; step slots it would restore
        lda #0
        sta dbg_reason
        sta run_user_pending
        sta in_userland
        sta stop_cooldown
        sta last_cmd
        sta cold_preview_done
        lda #STACK_TOP
        sta reg_sp                      ; userland SP reset
.if STACK_TOP <> $FF
        lda #$FF
.endif
        sta dbg_bp_hit
        jmp step_cleanup                ; tail-call (re-enables a bp a
                                        ; step disabled, rp_dis_bp=$FF)

; refresh_body — back to the REPL view: state := ST_REPL (RESTORE in
; the editor lands in the REPL it draws; the source is kept), reset
; screen, draw prompt row, position cursor.
refresh_body:
        lda #ST_REPL
        sta state
        ; KERNAL in: an NMI can land inside a bank-out window (`a`'s
        ; passes hold kernal_out = 1, $01 = $34); reset_screen needs
        ; the ROM.  The interrupted batch is abandoned.
        BANK_KERNEL
        lda #0
.ifdef PLATFORM_C64
        sta kernal_out
.endif
        sta run_user_pending    ; a command's dispatch the NMI pre-empted is
                                ;   dropped: the redraw is no return from
                                ;   userland (main.md § main_loop_top; the
                                ;   flag's micro-race, closed 2026-11-29)
        sta ed_prompt           ; a prompt does not outlive the editor's view
        sta fk_chain            ; a key chain ends (main.md § Layer 4)
.ifdef PLATFORM_M65
        sta esc_armed           ; an ESC before the RESTORE arms nothing
        jsr expr_reset          ; nor its bank or a `?`'s 32-bit opt-in
        jsr io_cse_keys         ; CSE's SYSFLAGS: an NMI may have found
                                ;   the program's (_rtu_body, before the hold)
.endif
        jsr asm_abort           ; nor an abandoned assembly's .cpu
        jsr disk_abort          ; nor a transfer's channel or file
        jsr reset_screen
; prompt_row — the cursor to the last row, column 0, that row cleared
; (_main's splash too).  Clobbers A, X, Y.
prompt_row:
        lda LAST_ROW
        jsr splash_row
        jmp io_clear_eol                ; tail-call
