; debugger.s — Step state machine + kernel↔userland gates (L4)
; Owner: doc/modules/debugger.md
;                (ISR-kernel model)
;
; Owns:
;   * Step state machine: `step_state`, `step_remaining` (16-bit), `step_next_*`,
;     step_next_pc, arm_step_bp.
;   * `brk_pc`: the PC where the last break occurred (resume address).
;   * `save_userland_state` / `restore_userland_state`: the two
;     complementary gate primitives for kernel↔userland transitions.
;   * `run_user`: the one gate entry, the run mode in A — MODE_JUMP
;     a fresh start (`j`/`g`, and the first `t`/`o`/`c` after a cold
;     preview), which pushes a fresh brk_stub sentinel; MODE_RESUME a
;     resume, the existing sentinel from the session's fresh start
;     still valid.  `restore_userland_state` is its resume entry (the
;     handler chain).
;   * `dbg_init`: cold-init / warm-recovery entry point.  Zeros the
;     step-state block, the reg_* shadows, dbg_reason, and seeds the
;     CPU-port bytes in the ZP exchange buffer (c64).  Leaves bp_table alone
;     (main.s's cold init calls bp_init itself).
;
; Breakpoint-table CRUD + patching lives in breakpoints.s (L3) — a
; clean data-structure module that bundle-tests in isolation without
; needing any of the BRK/NMI/userland-transition machinery here.
; This module (L4) imports from breakpoints.s the entry points and
; BSS symbols it actually references.
;
; BRK/NMI dispatch itself (`cse_brk_handler`, `cse_nmi_handler`)
; lives in main.s; those handlers call `save_userland_state` after
; classification and either `restore_userland_state` (chain) or
; `handler_finalize` (longjmp to main_loop_top).
;
; References: doc/design_cse_as_kernel.md, doc/userland_contract.md,
;             doc/modules/debugger.md, doc/modules/breakpoints.md,
;             doc/memory_design.md § Stack contract.

        .setcpu "6502"
        .include "platform.inc"
        .include "bp.inc"               ; the breakpoint slot's layout
        .macpack longbranch

        .export dbg_init
        .export brk_pc
        .export save_userland_state, restore_userland_state
        .export run_user
.ifdef PLATFORM_M65
        .export run_bank, seed_bank_state, bank_state_swap
.endif
.ifdef PLATFORM_C64
        .export brk_stub
.else
        .import brk_stub                ; mem.s's resident stub
.endif
        .export step_next_pc
        .export arm_step_bp
        .export step_state
        .export step_remaining
        .export step_next_lo, step_next_hi

        .importzp rp_ptr, rp_ptr2
        .import reg_a, reg_x, reg_y, reg_sp, reg_p
.ifdef PLATFORM_C64
        .import userland_zp_buf
.else
        .import reg_z, reg_b, stub_user, vec_buf
        .importzp userland_zp_buf, um_map, um_d030
        .importzp lens_ptr                  ; zp.s (the CPU lens)
        .export swap_image, peek_far
        .importzp rp_tmp                    ; zp.s: peek_far keeps Y in it
        .import far_user                    ; mem.s
.endif
.ifdef PLATFORM_C64
        .import in_userland       ; zp.s's BSS (zp.md § What the handlers read)
.else
        .importzp in_userland     ; zp.s
.endif
        .importzp dbg_reason      ; zp.s
.ifdef CPU_6502
        .import oplen_tbl       ; the 6510 view's lengths (this build's
                                ;   views list no illegal opcode)
.else
        .import dasm_insn, _dasm_in     ; the step CPU's length, base opcode
  .ifdef MEGA_SUPPORT
        .import _dasm_pfx               ;   and prefixes
  .endif
        .importzp asm_cpu       ; saved, set to the step CPU and restored
        .include "cpu_set.inc"  ; ASM_CPU_*
  .ifdef MEGA_SUPPORT
STEP_CPU = ASM_CPU_45GS02       ; the CPU that runs the program (D-P4-3)
  .else
STEP_CPU = ASM_CPU_6510         ; the C64's NMOS CPU, illegal opcodes too
  .endif
.endif
.ifdef PLATFORM_C64
        .import zp_exchange
.endif

        ; From breakpoints.s (L3, strictly-downward):
        .import patch_all
        .import step_bp
        .import dbg_bp_hit              ; save_userland_state's $FF
        .import dbg_step_clear
.ifdef PLATFORM_M65
        .import step_bp_arm             ; breakpoints.s: a flat step slot
.endif

; Reason codes (DBG_NONE/DBG_RTS/DBG_BRK/DBG_NMI) are defined in
; dbg_reason.inc (included by main.s and repl.s, which assign and test
; dbg_reason); this module only zeroes it.

; The run modes (MODE_JUMP, MODE_RESUME) run_user takes in A.
        .include "run_state.inc"

; Step mode (stored in step_state)
STEP_NONE = 0
STEP_INTO = 1
STEP_OVER = 2

; ── BSS ────────────────────────────────────────────────────────────────
.segment "BSS"

; The step-state block, declared contiguously so dbg_init can zero it in
; one sweep: brk_pc ... _rtu_mode (10 bytes), on m65 also
; run_bank (11).  STEP_STATE_SIZE is taken from the labels.
brk_pc:        .res 2          ; PC where break occurred / resume address

; Handler-resident step-chain state.
step_state:    .res 1          ; STEP_NONE / STEP_INTO / STEP_OVER
step_remaining: .res 2         ; iterations left after current step (16-bit)

; step_next_pc output.
step_next_lo:  .res 2          ; first candidate next-PC (0 = stop)
step_next_hi:  .res 2          ; second candidate (branch alternative)

; run_user's mode: MODE_JUMP (bit 0: the sentinel) or MODE_RESUME.
_rtu_mode:     .res 1
.ifdef PLATFORM_M65
run_bank:       .res 1          ; a fresh start's bank: 0 plain, else the far
                                ;   start's (repl.md § Far starts);
                                ;   0 again on cse_recover (in the block)
.endif
_step_state_end:
STEP_STATE_SIZE = _step_state_end - brk_pc
        .assert STEP_STATE_SIZE <= 128, error, "dbg_init's sweep counts down with bpl"
.ifdef PLATFORM_M65
um_kmap:        .res 4          ; the program's KERNAL map record and
um_sysflags:    .res 1          ;   its SYSFLAGS: its bank state
um_vec:         .res 6          ; its IIRQ, IBRK and INMI (0.0314-0319)
um_vic:         .res 3          ; its $D020 $D021 $D070 (vic_sel)
.endif

; ── CODE ───────────────────────────────────────────────────────────────
.segment "CODE"

; ── dbg_init ──────────────────────────────────────────────────────────
; Cold-init and warm-recovery entry point (_main, hw_reinit_body).
; Zero the step-state block here, zero reg_* shadows + dbg_reason, set
; reg_sp = STACK_TOP, seed the CPU-port bytes in the ZP exchange buffer (c64).  The
; breakpoint table is NOT touched: _main zeroes it once (bp_init) and
; it survives cse_recover (memory_design.md § Breakpoint invariant).
; Clobbers: A, X (m65: and Y, seed_bank_state's).
;
.ifdef PLATFORM_M65
REG_SHADOWS = 7
        .assert reg_z = reg_a + 5 && reg_b = reg_a + 6, error, "dbg_init: the shadows are one block"
.else
REG_SHADOWS = 5
.endif
        .assert reg_x = reg_a + 1 && reg_y = reg_a + 2 && reg_sp = reg_a + 3 && reg_p = reg_a + 4, error, "dbg_init: the shadows are one block"
dbg_init:
        ; Zero the step-state block in one sweep (on m65 run_bank too:
        ; seed_bank_state below then seeds the plain premise).
        ldx #STEP_STATE_SIZE - 1
        lda #0
@z:     sta brk_pc,x
        dex
        bpl @z
        ; A = 0: the register shadows (asm_line.s: reg_a x y sp p, m65
        ; also z b, contiguous), then reg_sp's seed below
        ldx #REG_SHADOWS - 1
@r:     sta reg_a,x
        dex
        bpl @r
.ifdef PLATFORM_M65
        ldx #$20                ; P: E set, as a run starts on m65
        stx reg_p               ; (userland_contract.md § 3 On m65)
.endif
        sta dbg_reason
        lda #STACK_TOP
        sta reg_sp              ; user's stack begins empty

        ; Bootstrap seed for the CPU-port bytes in the ZP exchange
        ; buffer.  See the "CPU-port aware ZP exchange" note in mem.s
        ; for the full protocol.  Summary:
        ;
        ;   Without this seed, the first fresh start's zp_exchange
        ;   (userland_zp_buf → live ZP) writes $00=$00 to the DDR
        ;   register, setting all CPU-port pins to input.  Then
        ;   writes to $01 can't latch on bits 0-5 (banking, I/O),
        ;   the CPU port goes floating, and the next RTI/fetch sees
        ;   an undefined banking state — typically JAM at a random
        ;   stack-page address.
        ;
        ;   Seed the buffer with the CSE-kernel's default CPU port:
        ;     $00 = $2F (DDR: bits 0-5 output, 6-7 input — C64 default)
        ;     $01 = $36 (KERNAL in, BASIC out, I/O in — CSE state)
        ;
        ;   After the very first transition the exchange (in mem.s)
        ;   holds captured values only.
        ;
        ;   m65: reg_z / reg_b zeroed; the saved bank state seeded with
        ;   the run premise's (seed_bank_state).
.ifdef PLATFORM_C64
        lda #DDR_SEED
        sta userland_zp_buf + CPU_DDR
        lda #PORT_SEED
        sta userland_zp_buf + CPU_PORT
        rts
.endif                          ; m65: fall through

.ifdef PLATFORM_M65
; ── seed_bank_state (m65) ───────────────────────────────────────────
; The saved bank state := the run premise's (platform_layer.md § User
; transitions): the user map, the port $FF/$85, $D030 = $64, the user
; map in the KERNAL's map record, SYSFLAGS 0 — after bank_state_swap
; has put CSE's in place (what it captures, the seed overwrites).
; um_map, userland_zp_buf and um_d030 are contiguous in CSE's base page
; (zp.s); um_kmap and um_sysflags in debugger.s's BSS.  Clobbers: A, X, Y.
BANK_STATE_SIZE = 6 + ZP_SAVE_LEN + 1
seed_bank_state:
        jsr bank_state_swap     ; CSE's record and $D030 (the cold start's)
        ldx #BANK_STATE_SIZE - 1
@s:     lda bank_premise,x
        sta um_map,x
        dex
        bpl @s
        ldx #4                  ; the record: the user map; SYSFLAGS 0
@k:     lda kmap_user,x
        sta um_kmap,x
        dex
        bpl @k
        lda run_bank            ; a far start: $2000-$7FFF -> run_bank.2000,
        beq @r                  ;   in MAP and in the record, as JSRFAR
        ora #MAP_USER_X         ;   installs it (book I-31; recorded:
        sta um_map              ;   test_m65_map_record.py)
        sta um_kmap+1           ; the record is A X Y Z
@r:     rts
        .assert userland_zp_buf = um_map + 6 && um_d030 = userland_zp_buf + ZP_SAVE_LEN, error, "the bank state is one block"
        .assert um_sysflags = um_kmap + 4, error, "kmap_user's last byte is um_sysflags'"

.segment "RODATA"
bank_premise:
        .byte MAP_USER_X, MAP_USER_A, MAP_USER_Z, MAP_USER_Y, 0, 0
        .byte DDR_SEED, PORT_SEED
        .byte D030_SEED
kmap_user:                      ; um_kmap, um_sysflags
        .byte MAP_USER_A, MAP_USER_X, MAP_USER_Y, MAP_USER_Z, 0
kmap_cse_rec:
        .byte MAP_CSE_A, MAP_CSE_X, MAP_CSE_Y, MAP_CSE_Z
vic_sel:                        ; the display's selection, um_vic's order
        .byte $20, $21, $70     ;   (VIC_BASE offsets: border, background,
                                ;   palette banks)
.segment "CODE"

.endif

; ═══════════════════════════════════════════════════════════════════════
; Gate primitive — userland → kernel.
; ═══════════════════════════════════════════════════════════════════════

; ── save_userland_state ─────────────────────────────────────────────
; Invoked from cse_brk_handler and (after stack normalization) from
; cse_nmi_handler, once classification has decided the event is a
; userland-mode break.  Stack at entry (by convention — NMI path
; pre-pushes A/X/Y to match), counted from this routine's entry (the
; handler's jsr return address is SP+1..2):
;   SP+3: Y    (KERNAL $FF48 push, or NMI handler normalization)
;   SP+4: X
;   SP+5: A
;   SP+6: P    (CPU push)
;   SP+7: PClo (CPU push)
;   SP+8: PChi (CPU push)
;
; Effects:
;   * reg_y/reg_x/reg_a/reg_p populated from stack bytes (reg_p raw
;     but on c64 its bit 5, the transport bit, cleared — the caller
;     applies the B mask appropriate to BRK vs NMI).
;   * dbg_bp_hit = $FF (no slot; the BRK handler's lookup sets it).
;   * brk_pc populated with the raw stacked PC (caller adjusts −2
;     for BRK; leaves as-is for NMI).
;   * reg_sp = user's pre-interrupt SP = current SP + 8 (m65 + 10).
;   * c64: live ZP ⇄ userland_zp_buf (zp_exchange): the user's ZP into
;     the buffer, the kernel's live again (zone is now kernel-usable).
;
; Clobbers: A, X, Y (m65: and what SYSFLAGS clobbers, bank_state_swap).
; Stack contents preserved (caller may still need
; to reference them via tsx; save_userland_state only reads).
;
; The frame offsets derive from FRAME_DEPTH (platform_layer.md
; § Interrupt frame): the stacked P sits FRAME_DEPTH bytes above the
; frame's top, which is just past this routine's 2-byte return
; address; A X Y are 1 2 3 below P on every platform (m65's Z and B
; lie above them).
_SUS_RET  = 2                           ; jsr return address
_SUS_P    = $0100 + 1 + _SUS_RET + FRAME_DEPTH  ; stacked P, indexed by SP

        SEG_BORDER              ; to the step-chain helpers: the user's $01 is live
save_userland_state:
        ; 1. Extract CPU + KERNAL push frame.
        ; Called via jsr — 2 extra bytes (return addr) sit on top of
        ; the interrupt frame.  tsx gives SP at function entry (after
        ; the jsr push); on c64 the frame is at SP+3..SP+8.
        tsx
.ifdef PLATFORM_M65
        lda _SUS_P - 4,x        ; the KERNAL's frame: B Z above Y X A
        sta reg_z
        lda _SUS_P - 5,x
        sta reg_b
.endif
        ldy #2                  ; Y X A: reg_y reg_x reg_a (contiguous)
@yxa:   lda _SUS_P - 3,x
        sta reg_a,y
        inx
        dey
        bpl @yxa                ; X: SP + 3, past them
        lda _SUS_P - 3,x
.ifdef PLATFORM_C64
        and #%11011111          ; bit 5: transport (m65: E, kept)
.endif
        sta reg_p
        lda _SUS_P - 3 + 1,x
        sta brk_pc
        lda _SUS_P - 3 + 2,x
        sta brk_pc+1
        lda #$FF                ; no breakpoint slot yet
        sta dbg_bp_hit

        ; 2. reg_sp = user's pre-interrupt SP = current SP + the jsr
        ;    return address + the frame + the CPU's P PCL PCH (c64: 8);
        ;    X is SP + 3.
        txa
        clc
        adc #_SUS_RET + FRAME_DEPTH + 3 - 3
        sta reg_sp

        ; 3. Swap ZP: the user's live ZP into userland_zp_buf, the
        ;    kernel's (put there by the resume's exchange) live again,
        ;    CPU-port aware (see mem.s § CPU-port aware ZP exchange).
        ;    Post-exit invariant: live $00=$2F, $01=$36 (the kernel's,
        ;    captured by the previous k→u exchange).
        ;
        ; m65: no swap — the transitions switch B (§ Base page).  The
        ; stub captured the port and the map; the rest of the bank
        ; state is the kernel's to swap (bank_state_swap, below).
.ifdef PLATFORM_C64
        jmp zp_exchange             ; tail call
.else
        ; fall through

; ── bank_state_swap (m65) ───────────────────────────────────────────
; The bank state the kernel holds (platform_layer.md § User
; transitions; the order: debugger.md § save_userland_state), the
; program's captured and CSE's put in place (the stub knocked the I/O
; back to the VIC-IV personality before its trap: mem.md § stub_brk):
; in one loop the vectors IIRQ, IBRK and INMI (um_vec; vec_buf's: the
; KERNAL's IRQ handler, so a program's IRQ code does not run under the
; CSE map, CSE's BRK and NMI entries, so RESTORE at the prompt reaches
; CSE) and the KERNAL's map record (um_kmap; the CSE map, so a KERNAL
; far call — CBDOS's disk calls — MAPs back to CSE); then $D030
; (um_d030; the premise's, before the kernel uses the interface ROM);
; the display's selection ($D020 $D021 $D070, um_vic) before the
; hygiene writes CSE's; SYSFLAGS (um_sysflags).  CSE's SYSFLAGS bits come with the hygiene.  At every break, and
; first in seed_bank_state (the cold start's).  Clobbers: A, X, Y.
bank_state_swap:
        ldx #5                  ; the vectors 6 bytes, the record 4
@k:     cpx #4
        bcs @vec
        lda KMAP_REC,x
        sta um_kmap,x
        lda kmap_cse_rec,x
        sta KMAP_REC,x
@vec:   lda VEC_TABLE,x
        sta um_vec,x
        lda vec_buf,x
        sta VEC_TABLE,x
        dex
        bpl @k
        lda D030_ROMBANK
        sta um_d030
        lda #D030_SEED
        sta D030_ROMBANK
        ldx #2                  ; the display's selection
@v:     ldy vic_sel,x
        lda VIC_BASE,y
        sta um_vic,x
        dex
        bpl @v
        M45_EOM                 ; the break's hold ends here (the stub's MAP
                                ;   opened it): CSE's vectors, record and
                                ;   $D030 are in place; the KERNAL call
                                ;   below has NOPs, which end a hold too
        sec
        KCALL SYSFLAGS
        sta um_sysflags
        rts
.endif

; ═══════════════════════════════════════════════════════════════════════
; Gate primitive — kernel → userland.
; ═══════════════════════════════════════════════════════════════════════

; ── restore_userland_state / run_user ───────────────────────────────
; Complement of save_userland_state.  run_user is the gate's entry, the
; run mode in A (run_state.inc):
;   * MODE_JUMP — a fresh start (run_user_pending = MODE_JUMP: `j` /
;     `g`, the first `t` / `o` / `c` after a cold preview, no sentinel
;     on the user stack yet): a fresh (brk_stub - 1) sentinel is
;     pushed for the user's top-level RTS clean-exit path (m65: the
;     bank state seeded first, as RUN begins).
;   * MODE_RESUME — a resume (main_loop's MODE_RESUME, the handler's
;     step chain through restore_userland_state, its entry): the
;     existing sentinel from the prior fresh start is still valid;
;     pushing another would creep the stack by 2 bytes per resume.
; Complete userland reinstall:
;   * patch_all (breakpoints active while user runs).
;   * c64: live ZP ⇄ userland_zp_buf (zp_exchange): the kernel's ZP
;     into the buffer until the next save_userland_state, the user's
;     live.
;   * Switch SP to user's reg_sp.  On the main_loop path it drops
;     main_loop_top's `jsr main_loop` return address (SP is 2 below
;     reg_sp there: handler_finalize longjmps SP to reg_sp before
;     main_loop_top).  It also corrects:
;       (a) the step-chain path (SP was BRK-frame-deep);
;       (b) after the user edited reg_sp via `r sp:XX`.
;   * Push RTI frame (P, PChi, PClo).
;   * c64: sei; then, on both, in_userland = $40 (the transition), first.
;   * Load user A/X/Y from reg_*, then in_userland = $80 (bit 7 —
;     cse_nmi_handler tests it via `bit`, which is A-independent).
;   * RTI — CPU pops P/PClo/PChi, control transfers to user code.
;
; Reached from main_loop's dispatch (run_line) and from the
; cse_brk_handler step-chain body.  Does NOT return.
        .assert MODE_JUMP = 1 && MODE_RESUME = 2, error, "run_user: bit 0 is the sentinel"
restore_userland_state:
        lda #MODE_RESUME
run_user:
        sta _rtu_mode
.ifdef PLATFORM_M65
        lsr a                   ; C: MODE_JUMP
        bcc _rtu_body
        jsr seed_bank_state     ; a fresh start begins as RUN does
.endif
_rtu_body:
.ifdef PLATFORM_C64
        sei                     ; no IRQ into a half-made transition (the
                                ;   program's handler could hit a breakpoint:
                                ;   a kernel fault); the rti loads the user's I
.endif
        lda #IU_TRANSIT         ; to PLAT_TO_USER's asl (m65: its hold): an
        sta in_userland         ;   NMI is ignored (the patches; c64 the ZP
                                ;   swap, m65 the program's SYSFLAGS) — not
                                ;   cse_refresh with the breakpoints patched
        jsr patch_all
.ifdef PLATFORM_M65
        lda um_sysflags         ; the program's SYSFLAGS back, here:
        clc                     ;   a KERNAL call cannot run inside
        KCALL SYSFLAGS          ;   PLAT_TO_USER's MAP hold
.endif

        ; Swap ZP: the kernel's live ZP into userland_zp_buf, the
        ; user's live, CPU-port aware (see mem.s § CPU-port aware ZP
        ; exchange).  m65: no swap — the transitions switch B (§ Base page).
.ifdef PLATFORM_C64
        jsr zp_exchange
.endif

        ; Switch SP to user's reg_sp (see header).
        ldx reg_sp
        txs

        ; Optional sentinel push (fresh start only).
        lsr _rtu_mode           ; C: MODE_JUMP
        bcc @no_sent
        lda #>(brk_stub - 1)
        pha
        lda #<(brk_stub - 1)
        pha
@no_sent:

        ; Push RTI frame — RTI pops in order (P, PClo, PChi), so the
        ; push order must be the reverse: PChi first, PClo second, P
        ; last.  That lays the stack bytes out (bottom → top): PChi,
        ; PClo, P — which is exactly what RTI's pull sequence expects.
        lda brk_pc+1
        pha
        lda brk_pc
        pha
        lda reg_p
        pha

        ; in_userland := $80 inside PLAT_TO_USER: c64 by its asl once A
        ; X Y are the user's, m65 once MAP holds the NMI off.

        PLAT_TO_USER            ; platform_layer.md § User transitions

; ── brk_stub ────────────────────────────────────────────────────────
; Fixed code address where user's top-level RTS lands after popping
; the sentinel pushed by run_user (MODE_JUMP).  BRK + 1 signature byte.
; m65: in the resident stub (mem.s), which the user map shows.
.ifdef PLATFORM_C64
brk_stub:
        brk
        .byte $42               ; signature (arbitrary non-$00)
.endif
.segment "CODE"

; ═══════════════════════════════════════════════════════════════════════
; Step-chain helpers (shared between cmd_step seed and handler chain).
; ═══════════════════════════════════════════════════════════════════════

; LDP — A := the byte at rp_ptr2 + Y (step_next_pc's operand reads):
; c64 FAR_LDA's `lda (rp_ptr2),y`, m65 a call of its local @ld (one
; FAR_LDA body for the routine's sites).
.macro LDP
  .ifdef PLATFORM_M65
        jsr @ld
  .else
        FAR_LDA rp_ptr2
  .endif
.endmacro

; ── step_next_pc ────────────────────────────────────────────────────
; From the instruction at brk_pc, compute the next-PC(s) for stepping
; (debugger.md § Next-PC has the table).  Writes step_next_lo /
; step_next_hi (0 = unused; the two slots are alike).
;
;   Linear:        step_next_lo = brk_pc + length: the disassembler's 6510
;                  length (the 6502 build: oplen_tbl, the same lengths); on
;                  m65 its 45GS02 length, prefixes included
;   Cond branch:   STEP_INTO arms the taken target and the fall-through,
;                  STEP_OVER the fall-through; on m65 BBR / BBS and the
;                  16-bit branches likewise
;   BRA (m65):     the target (BRA $83 16-bit)
;   JMP abs / (ind) / (abs,X m65):  the operand / the vector, read
;                  through the user's ZP image for $00-$7F; JMP ($xxFF)
;                  takes its high byte from $xx00 on the C64 (NMOS)
;   JSR abs (m65 also BSR, JSR (ind), JSR (abs,X)):  STEP_INTO into a
;                  RAM target (below ROM_BASE_HI) — the target; else
;                  brk_pc + 3 (over)
;   RTS (m65 also RTN #n) / RTI:  the return address on the user stack
;   BRK:           both slots left 0 (caller stops)
;
; In:  brk_pc, step_state, reg_sp, reg_x, asm_cpu (but on the 6502
;      build saved, set to STEP_CPU for the disassembler, restored).
; Out: step_next_lo, step_next_hi.
; Clobbers: A, X, Y, rp_ptr, rp_ptr2; but on the 6502 build also what
;      dasm_insn clobbers.
;
.proc step_next_pc
        ldx #3                  ; both slots 0 (step_next_hi follows
        lda #0                  ;   step_next_lo)
@z:     sta step_next_lo,x
        dex
        bpl @z
        .assert step_next_hi = step_next_lo + 2, error, "step_next_pc: the slots are one block"

        lda brk_pc
        sta rp_ptr2
        lda brk_pc+1
        sta rp_ptr2+1
        FAR_USER rp_ptr2        ; brk_pc is a user address

.ifdef CPU_6502
        ldy #0
        LDP                     ; the opcode (Z for BRK)
.else
        ; The CPU that runs the program steps it, whatever `u` lists
        ; (D-P4-3): its length, prefixes included, and its base opcode
        ; from the disassembler's view of that CPU (dasm.md § Prefix
        ; peel).  A prefixed instruction is linear.
        lda asm_cpu
        pha
        lda #STEP_CPU
        sta asm_cpu
        lda brk_pc
        ldx brk_pc+1
        jsr dasm_insn           ; A = the length
        tax                     ; X = the length, kept to @linear
        pla
        sta asm_cpu
  .ifdef MEGA_SUPPORT
        lda #$EA                ; prefixed: linear, as NOP is (Z clear)
        ldy _dasm_pfx
        bne :+
  .endif
        lda _dasm_in            ; the opcode (Z for BRK)
:
.endif
        bne @dispatch
        rts                     ; BRK $00: both slots 0 (caller stops)

; (The targets of the dispatch below sit on both sides of it, within
; its branches' reach.)

; ── @rts / @rti — the return address from the user stack ────────
; User SP at trap is in reg_sp.  RTS pops PCL, PCH and goes to
; (PCH:PCL) + 1; RTI pops P, PCL, PCH and goes to (PCH:PCL) itself.
; We compute that lookahead and arm a step BRK there, so step-INTO
; can follow returns naturally instead of getting stuck at the rts.
; The stack page is RAM whatever the banking; the index wraps in it
; as the CPU's does.
@rti:   ldx reg_sp
        inx                     ; SP+1: P
        lda #0                  ; the address itself
        beq @peek               ; (always)
@rts:   ldx reg_sp
        lda #1                  ; the address + 1
@peek:  inx                     ; PCL
        clc
        adc $0100,x
        sta step_next_lo
        inx                     ; PCH
        lda $0100,x
        adc #0
        sta step_next_lo+1
        rts

@jmp_abs:
        jsr @word
        sta step_next_lo
        stx step_next_lo+1
        rts

.ifdef MEGA_SUPPORT
@jmp_aix:                       ; JMP (abs,X): the vector at the operand + X
        jsr @word
        clc
        adc reg_x
        bcc @ptr
        inx                     ; the 45GS02: no page wrap
        bcs @ptr                ; (always)
.endif
@jmp_ind:
        jsr @word
@ptr:   sta rp_ptr
        stx rp_ptr+1
        ; Read the vector at rp_ptr, a CPU address, as the CPU will:
        ; peek_user translates each byte (m65) and takes the user's ZP
        ; image for $00-$7F (c64) or the port's for $0000/$0001 (m65).
        ; High byte: the NMOS CPU only increments the low byte of the
        ; vector address, so JMP ($xxFF) reads its high byte from
        ; $xx00.  The 45GS02 carries into the page.
        jsr peek_user
        sta step_next_lo
        inc rp_ptr
.ifdef MEGA_SUPPORT
        bne @ind_hi
        inc rp_ptr+1            ; the 45GS02: no wrap
.endif
@ind_hi:
        jsr peek_user
        sta step_next_lo+1
        rts

.ifndef MEGA_SUPPORT
@jsr:
        lda step_state
        cmp #STEP_OVER
        beq @jsr_over
        ; INTO: step into only if target is RAM (<$E000).  KERNAL ROM
        ; can't be BRK-patched.
        ldy #2
        LDP
        cmp #ROM_BASE_HI
        bcc @jmp_abs            ; into: the target, as JMP abs
.endif
@jsr_over:
        lda #3                  ; step_next_lo = PC + 3
        bne @add                ; (always)

.ifdef MEGA_SUPPORT
; @op — the table's row Y.  Rows 0-3, the JSR family (JSR, JSR (ind),
; JSR (abs,X), BSR), as JSR: over it under STEP_OVER or into ROM;
; else into the target — row Y + 4's, the jump of the same operand.
@op:    cpy #4
        bcs @go
        lda step_state
        cmp #STEP_OVER
        beq @jsr_over
        tya
        ora #4
        tay
        jsr @go
        lda step_next_lo+1
        cmp #ROM_BASE_HI
        bcs @jsr_over
        rts
@go:    lda @step_hi - 4,y      ; RTS dispatch: the handler - 1
        pha
        lda @step_lo - 4,y
        pha
        rts
.endif

@dispatch:
.ifdef MEGA_SUPPORT
        ; The control-flow opcodes by table (@step_ops: the JSR family,
        ; the jumps that take their targets, the returns, BRA); Y = the
        ; row.
        ldy #12 - 1             ; the rows (asserted at the table)
@find:  cmp @step_ops,y
        beq @op
        dey
        bpl @find
        tay                     ; the opcode, kept
        ; BBR / BBS (opcode $xF): step_next_lo = PC + 3; INTO also
        ; arms step_next_hi = the taken target, PC + 3 + offset at +2.
        and #$0F
        cmp #$0F
        bne @not_bb
        jsr @pc3
        bne @r                  ; OVER
        ldx #2
        ldy #2
        lda #3
        bne @rel_x              ; (always)
@not_bb:
        ; Conditional branch: (opc & $1F) == $10; a 16-bit one $13
        tya
        and #$1F
        cmp #$13
        bne :+
        jsr @pc3                ; step_next_lo = PC + 3
        bne @r                  ; OVER
        ldx #2                  ; INTO: step_next_hi = the target
        bne @rel16_x            ; (always)
:
.else
        cmp #$60
        beq @rts                ; RTS — peek user stack
        cmp #$40
        beq @rti                ; RTI — peek user stack
        cmp #$4C
        beq @jmp_abs
        cmp #$6C
        beq @jmp_ind
        cmp #$20
        beq @jsr
  .ifdef CPU_6502
        tax                     ; the opcode, kept to @linear
  .endif
        ; Conditional branch: (opc & $1F) == $10
        and #$1F
.endif
        cmp #$10
        beq @branch

@linear:
.ifdef CPU_6502
        ; Linear insn: next = brk_pc + oplen(opc).
        ; Packed oplen_tbl: 2 bits/opcode, 4 opcodes/byte.
        txa
        and #$03                ; position 0–3
        tay
        txa
        lsr
        lsr
        tax
        lda oplen_tbl,x
@len_shift:
        dey
        bmi @len_done
        lsr
        lsr
        bpl @len_shift          ; (always: N=0 after the lsr)
@len_done:
        and #$03
.else
        txa                     ; next = brk_pc + the step CPU's length
.endif
@add:   ldx #0                  ; step_next_lo = brk_pc + A
; @add_x — step_next_lo,X := brk_pc + A.  Keeps X and Y.
@add_x: clc
        adc brk_pc
        sta step_next_lo,x
        lda brk_pc+1
        adc #0
        sta step_next_lo+1,x
        rts

        ; Branch: OVER arms the fall-through; INTO the taken target and
        ; the fall-through in step_next_hi.
@branch:
        lda step_state
        cmp #STEP_OVER
        beq @branch_over
        ldx #2
        lda #2
        jsr @add_x              ; step_next_hi = PC + 2
@bra:   ldx #0                  ; step_next_lo = PC + 2 + the offset at +1
        ldy #1
        lda #2
        ; fall through

; @rel_x — step_next_lo,X := brk_pc + A + the signed offset at +Y.
@rel_x: jsr @add_x
        LDP                     ; the offset
        bpl :+
        dec step_next_lo+1,x    ; negative: the high byte − 1
:       clc
        adc step_next_lo,x
        sta step_next_lo,x
        bcc @r
        inc step_next_lo+1,x
@r:     rts

@branch_over:
        lda #2                  ; step_next_lo = PC + 2
        bne @add                ; (always)

.ifdef MEGA_SUPPORT
@pc3:   lda #3                  ; step_next_lo = PC + 3 (a bit or 16-bit
        jsr @add                ; branch); out: Z=0 for STEP_OVER
        lda step_state
        cmp #STEP_INTO
        rts

; @rel16_x — step_next_lo,X := brk_pc + 2 + the 16-bit offset at +1
; (from the instruction's last byte; debugger.md § Next-PC, On m65).
@bra16: ldx #0
@rel16_x:
        lda #2
        jsr @add_x
        ldy #1
        LDP
        clc
        adc step_next_lo,x
        sta step_next_lo,x
        iny
        LDP
        adc step_next_lo+1,x
        sta step_next_lo+1,x
        rts

; @ld — LDP's m65 body: the byte at rp_ptr2 + Y.
@ld:    FAR_LDA rp_ptr2
        rts
.endif

; @word — A / X := the operand word at rp_ptr2 + 1 (lo / hi).
@word:  ldy #2
        LDP
        tax
        dey
        LDP
        rts

.ifdef MEGA_SUPPORT
.segment "RODATA"
; The control-flow rows: the JSR family (0-3) in the order of the jumps
; that take their targets (4-7), then the returns and BRA.  (Cheap
; labels: the handlers' are this scope's.)
@step_ops:
        .byte $20, $22, $23, $63        ; JSR, JSR (ind), JSR (abs,X), BSR
        .byte $4C, $6C, $7C, $83        ; JMP, JMP (ind), JMP (abs,X), BRA16
        .byte $60, $62, $40, $80        ; RTS, RTN #n (as RTS), RTI, BRA
        .assert * - @step_ops = 12, error, "step_next_pc: @find counts 12 rows"
@step_lo:
        .byte <(@jmp_abs-1), <(@jmp_ind-1), <(@jmp_aix-1), <(@bra16-1)
        .byte <(@rts-1), <(@rts-1), <(@rti-1), <(@bra-1)
@step_hi:
        .byte >(@jmp_abs-1), >(@jmp_ind-1), >(@jmp_aix-1), >(@bra16-1)
        .byte >(@rts-1), >(@rts-1), >(@rti-1), >(@bra-1)
.segment "CODE"
.endif
.endproc

; ── peek_user ───────────────────────────────────────────────────────
; A := the byte at CPU address rp_ptr as user code sees it: $00-$7F
; come from the user's ZP image (userland_zp_buf — the live ZP is the
; kernel's while CSE runs), everything else is read live.  Clobbers: Y
; (m65: X, Z, lens_ptr and rp_tmp too: far_user, peek_far).
;
; m65: the image is the CPU port's two bytes (platform_layer.md
; § Base page), tested on the CPU address; every other byte is
; translated by itself (far_user, into lens_ptr: rp_ptr stays the CPU
; address) and read through swap_image.
peek_user:
        ldy #0
        lda rp_ptr+1
        bne @live
        lda rp_ptr
.if ZP_SAVE_LEN = $80
        bmi @live               ; $80-$FF: not in the save range
.else
        cmp #ZP_SAVE_LO + ZP_SAVE_LEN
        bcs @live               ; m65: past the port's image
.endif
        tay
        lda BP_ABS(userland_zp_buf),y
        rts
@live:
.ifdef PLATFORM_M65
        lda rp_ptr              ; a copy: the step goes on from rp_ptr
        sta lens_ptr
        lda rp_ptr+1
        sta lens_ptr+1
        ; fall through

; ── peek_far (m65) ──────────────────────────────────────────────────
; A := the byte the program's CPU reads at the CPU address in lens_ptr:
; translated by itself (far_user) and read through swap_image (a
; swapped cell: the program's copy).  Y kept.  Clobbers X, Z, rp_tmp;
; lens_ptr becomes the far pointer.  peek_user's tail and repl.s's
; lens_peek's.
peek_far:
        ldx #lens_ptr
        jsr far_user
        sty rp_tmp
        jsr swap_image          ; a swapped cell: the program's copy
        ldy #0
        FAR_LDA lens_ptr
        ldy rp_tmp
        rts
.else
        FAR_LDA rp_ptr
        rts
.endif

.ifdef PLATFORM_M65
; ── swap_image (m65) ────────────────────────────────────────────────
; The far pointer at X, translated by far_user / far_user_w: C=1 when
; the address it holds — offset, bank and megabyte, so a MAPped alias
; counts as the cell it reaches — is a cell the bank state swaps; the
; pointer then addresses that cell's copy, which a break captured and
; the resume installs; else C=0, the pointer as it was (debugger.md
; § swap_image).  Clobbers: A, Y.
.segment "RODATA"
SI_RUNS = 5
si_bank: .byte 0, 0, BANK_IO, BANK_IO, BANK_IO     ; the pointer's bank
si_mb:   .byte 0, 0, MB_IO, MB_IO, MB_IO           ;   and megabyte
si_hi:   .byte $01, $03, IO_FLAT_HI, IO_FLAT_HI, IO_FLAT_HI
si_lo:   .byte $1C, $14, $20, $70, $30   ; 0.011C 0.0314 $D020 $D070 $D030
si_n:    .byte 4, 6, 2, 1, 1
si_img:  .byte <um_kmap, <um_vec, <um_vic, <(um_vic + 2), <BP_ABS(um_d030)
si_imh:  .byte >um_kmap, >um_vec, >um_vic, >(um_vic + 2), >BP_ABS(um_d030)
.segment "CODE"
swap_image:
        ldy #SI_RUNS - 1
@r:     lda 2,x
        cmp si_bank,y
        bne @n
        lda 3,x
        cmp si_mb,y
        bne @n
        lda 1,x
        cmp si_hi,y
        bne @n
        lda 0,x
        sec
        sbc si_lo,y
        cmp si_n,y
        bcs @n                  ; not in the run
        adc si_img,y            ; C=0: the copy's byte
        sta 0,x
        lda si_imh,y
        adc #0
        sta 1,x
        cmp #$20                ; below $2000: the base page's, bank 0;
        lda #0                  ;   else CSE's data, BANK_CSE
        sta 3,x
        bcc :+
        lda #BANK_CSE
:       sta 2,x
        sec
        rts
@n:     dey
        bpl @r
        clc
        rts
.endif

; ── arm_step_bp ─────────────────────────────────────────────────────
; Install step_next_lo / step_next_hi into the two step_bp slots.
; Zero entries (no target) leave slots un-armed.
; Clobbers: A, X, Y; on m65 also rp_ptr (step_bp_arm).
;
arm_step_bp:
        jsr dbg_step_clear
.ifdef PLATFORM_M65
        ; m65: each slot the next PC's physical byte under the program's
        ; bank state (breakpoints.md): step_next_lo into slot 0, then
        ; step_next_hi into slot 1.
        ldx #0
        ldy #0
        jsr @arm
        ldx #2
        ldy #SLOT_SIZE          ; the second step slot
@arm:   lda step_next_lo,x      ; X: its next PC, Y: its slot
        ora step_next_lo+1,x
        beq @r                  ; 0: the slot stays un-armed
        lda step_next_lo+1,x
        pha
        lda step_next_lo,x
        M45_PLX
        jmp step_bp_arm
@r:     rts
.else
        ldx #2                  ; step_next_hi, then step_next_lo
@arm:   txa
        asl
        tay                     ; Y = its step slot: X × 2 (SLOT_SIZE 4)
        lda step_next_lo,x      ; the address (0 stays 0: the slots are
        sta step_bp,y           ;   clear)
        ora step_next_lo+1,x
        beq @next               ; 0: the slot stays un-armed
        lda step_next_lo+1,x
        sta step_bp+1,y
        lda #1
        sta step_bp+BP_FLAGS,y  ; enabled
@next:  dex
        dex
        bpl @arm
        rts
        .assert SLOT_SIZE = 4, error, "arm_step_bp: slot = X × 2"
.endif

; The CPU-port aware ZP exchange, zp_exchange, lives in mem.s.  See
; the technical note above it there for the full design rationale
; (DDR masking, the kept DDR, backwards copy with DDR=$FF).
