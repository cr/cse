; loader.s — Discardable bootstrap for PRG builds
; Owner: doc/modules/loader.md
;
; Runs once at startup from the LOADER segment ($080D).
; Copies CODE+RODATA from their load position to the runtime
; position in high memory, zeros BSS, copies KDATA + KCODE (the cold
; code) as one block to $EF93+ under the KERNAL, then jumps to _main
; (now at its runtime address).
; After the jump, the loader's memory is reclaimed as workspace.
;
; Copy direction: **top-down** (backward memcpy — highest byte
; first).  CSE always has dst > src for both copies (CODE+RODATA,
; KDATA+KCODE: payload lives low, runtime lives high), so backward
; copy is always safe.  See doc/build_system.md § The ld65
; load/run split.

        .setcpu "6502"
        .include "platform.inc"

; One entry, a body per platform (doc/platform_layer.md § Loader):
; the C64's copy loop below; the m65's gate and install
; (doc/modules/loader.md § Design).
.ifdef PLATFORM_C64

; ── Imports ──────────────────────────────────────────────────
        .import _main

        .import __BORDER_LOAD__, __BORDER_RUN__, __BORDER_SIZE__
        .import __CODE_SIZE__, __RODATA_SIZE__
        .import __BSS_RUN__, __BSS_SIZE__
        .import __KDATA_LOAD__, __KDATA_RUN__, __KDATA_SIZE__
        .import __KCODE_LOAD__, __KCODE_RUN__, __KCODE_SIZE__

; ── ZP (borrowed — only used during loader, before _main) ────
; Same addresses as zp.s's rp_ptr/rp_ptr2, but the
; loader runs before _main so there is no conflict.
ptr1     = $02                  ; 2 bytes — source pointer
ptr2     = $04                  ; 2 bytes — destination pointer

; ── LOADER segment (discardable, load = run = $080D) ─────────
.segment "LOADER"

loader_entry:
        ; ── 1. Reset the 6502 hardware stack ─────────────────
        ldx #STACK_TOP
        txs

        ; ── 2. Copy BORDER+CODE+RODATA to runtime address ───
        lda #<__BORDER_LOAD__
        sta ptr1
        lda #>__BORDER_LOAD__
        sta ptr1+1
        lda #<__BORDER_RUN__
        sta ptr2
        lda #>__BORDER_RUN__
        sta ptr2+1
        ldx #>(__BORDER_SIZE__ + __CODE_SIZE__ + __RODATA_SIZE__)
        lda #<(__BORDER_SIZE__ + __CODE_SIZE__ + __RODATA_SIZE__)
        jsr copy_pages_back

        ; ── 3. Zero BSS ─────────────────────────────────────
        lda #<__BSS_RUN__
        sta ptr1
        lda #>__BSS_RUN__
        sta ptr1+1
        ldx #>__BSS_SIZE__
        lda #<__BSS_SIZE__
        jsr zero_pages

        ; ── 4. Copy KDATA + KCODE to $EF93+, one block ───────
        ; Pure writer: stores under KERNAL pass through to RAM
        ; regardless of $01 bit 1, so no banking is needed.
        .assert __KDATA_LOAD__ + __KDATA_SIZE__ = __KCODE_LOAD__, error, "KCODE loads right after KDATA"
        .assert __KDATA_RUN__ + __KDATA_SIZE__ = __KCODE_RUN__, error, "KCODE runs right after KDATA"
        lda #<__KDATA_LOAD__
        sta ptr1
        lda #>__KDATA_LOAD__
        sta ptr1+1
        lda #<__KDATA_RUN__
        sta ptr2
        lda #>__KDATA_RUN__
        sta ptr2+1
        ldx #>(__KDATA_SIZE__ + __KCODE_SIZE__)
        lda #<(__KDATA_SIZE__ + __KCODE_SIZE__)
        jsr copy_pages_back

        ; ── 5. Jump to _main (now at runtime address) ────────
        jmp _main

; ── copy_pages_back — backward copy A + X*256 bytes ──────────
; Copies from (ptr1 .. ptr1+size-1) to (ptr2 .. ptr2+size-1)
; in reverse — highest byte first.  Safe whenever dst >= src,
; which is always true for CSE's two copies (CODE+RODATA,
; KDATA+KCODE).
; In:  ptr1 = src base, ptr2 = dst base,
;      X = page count (hi), A = remainder (lo).
; Handles size = 0 (A=0 and X=0) as a no-op.
copy_pages_back:
        tay                     ; Y = remainder (A preserved in Y)
        txa                     ; advance ptr1/ptr2 hi by X pages
        clc
        adc ptr1+1
        sta ptr1+1
        txa                     ; (C = 0: no copy wraps past $FFFF)
        adc ptr2+1
        sta ptr2+1
        tya                     ; remainder == 0?
        beq @pages
@rlp:   dey
        lda (ptr1),y
        sta (ptr2),y
        tya
        bne @rlp                ; falls through with Y=0
@pages: txa
        beq @done
@p:     dec ptr1+1              ; step back to the next page below
        dec ptr2+1
@pl:    dey                     ; Y=0 → $FF (top of page)
        lda (ptr1),y
        sta (ptr2),y
        tya
        bne @pl                 ; exits with Y=0, ready for next page
        dex
        bne @p
@done:  rts

; ── zero_pages — fill A + X*256 bytes at ptr1 with $00 ───────
; In:  ptr1 = dst, X = page count (hi), A = remainder (lo).
; Out: ptr1 advanced past the filled region, Y = 0, A = 0.
zero_pages:
        pha                     ; save remainder
        ldy #0
        txa
        beq @rem                ; no whole page
        tya                     ; A = 0 — the fill value
@page:  sta (ptr1),y
        iny
        bne @page
        inc ptr1+1
        dex
        bne @page
@rem:   pla
        beq @done
        tax
        tya                     ; A = 0 (Y = 0)
@rlp:   sta (ptr1),y
        iny
        dex
        bne @rlp
@done:  rts

.endif ; PLATFORM_C64

; ═════════════════════════════════════════════════════════════
; m65 — the gate and the install (doc/modules/loader.md § Design,
; *The m65 sequence*).  Entered by `10 SYS 8205` with the run premise:
; the user map, B = 0, interrupts on.  Nothing is written before the
; gate has passed, so a refusal returns to BASIC with nothing changed.
; ═════════════════════════════════════════════════════════════
.ifdef PLATFORM_M65

        .import _main
        .import stub_cold
        .import theme_defaults                  ; screen.s (RODATA)
        .importzp stub_cold_target              ; CSE's base page (zp.s)
        .import __STUB_LOAD__, __STUB_RUN__, __STUB_SIZE__
        .import __CODE_LOAD__, __CODE_RUN__, __CODE_SIZE__
        .import __RODATA_SIZE__
        .import __KDATA_SIZE__, __KCODE_SIZE__
        .import __HELP_LOAD__, __HELP_RUN__, __HELP_SIZE__
        .import __BSS_RUN__, __BSS_SIZE__

.segment "LOADER"

loader_entry:
        ; ── 1. The gate: Hyppo 1.2+, and every jump-table entry CSE
        ;       calls is a JMP or JMP () — no store before it passes
        HYPPO HYPPO_GETVERSION, HYPPO_TRAP      ; A.X = Hyppo major.minor
        cmp #1
        bcc @refuse
        bne @entries                            ; 2.x or later
        cpx #2
        bcc @refuse
@entries:
        ldy #entries_end - entries - 1
@entry: ldx entries,y
        lda KERNAL_JUMP_PAGE,x
        cmp #$4C                                ; JMP abs
        beq @next
        cmp #$6C                                ; JMP (abs)
        bne @refuse
@next:  dey
        bpl @entry

        ; ── 2. Interrupts off; the stack from its top ──
        sei
        ldx #STACK_TOP
        txs
        ; the boot stub's theme: with the marker at THEME_HANDOFF, its
        ; twelve colours over theme_defaults in the load image (RODATA,
        ; which step 5 moves with CODE as one block)
        lda THEME_HANDOFF
        cmp #THEME_MARK
        bne @no_theme
        ldx #12 - 1
@theme: lda THEME_HANDOFF + 1,x
        sta theme_defaults - __CODE_RUN__ + __CODE_LOAD__,x
        dex
        bpl @theme
@no_theme:

        ; ── 3. The stub to STUB_BASE, CSE's base page cleared, the
        ;       stub's cold target = _main
        ldx #<__STUB_SIZE__
@stub:  lda __STUB_LOAD__ - 1,x
        sta __STUB_RUN__ - 1,x
        dex
        bne @stub
        lda #0
        sta QUIT_HANDOFF        ; a quit marker cannot stop a later boot
        ldx #ZP_FILL_END
@bp:    sta CSE_BP * 256 - 1,x
        dex
        bne @bp
        lda #<_main                             ; B = 0: CSE's page absolutely
        sta a:BP_ABS(stub_cold_target)
        lda #>_main
        sta a:BP_ABS(stub_cold_target) + 1

        ; ── 4. Banks 2-3 writable ──
        HYPPO HYPPO_ROM_WRITEENABLE, HYPPO_TRAP_ROM

        ; ── 5. The images to bank 3, BSS cleared: one job list ──
        lda #BANK_USER
        sta DMA_LIST_BANK
        lda #>install_jobs
        sta DMA_LIST_HI
        lda #<install_jobs
        sta DMA_START_ENH

        ; ── 6. Into _main through the stub, which MAPs the CSE map ──
        ldx #4                                  ; the cold target
        jmp stub_cold

@refuse:
        ldy #0
@msg:   lda refusal,y
        beq @done
        jsr CHROUT                              ; B = 0 here: no KCALL
        iny
        bne @msg
@done:  rts

; The low bytes of the jump-table entries CSE calls: each one asserted
; to lie in KERNAL_JUMP_PAGE, or the gate would test a stray byte.
.macro ENTRY e
        .assert >(e) = >KERNAL_JUMP_PAGE, error, "a jump-table entry outside $FFxx"
        .byte <(e)
.endmacro
entries:
        ENTRY GETIN
        ENTRY PLOT
        ENTRY SETLFS
        ENTRY SETNAM
        ENTRY OPEN
        ENTRY CLOSE
        ENTRY CHKIN
        ENTRY CHKOUT
        ENTRY CLRCHN
        ENTRY CHRIN
        ENTRY CHROUT
        ENTRY LOAD
        ENTRY READST
        ENTRY LISTEN
        ENTRY UNLSN
        ENTRY VECTOR
        ENTRY SETBNK
        ENTRY SCRORG
        ENTRY SYSFLAGS
        ENTRY SCANSTOPKEY
entries_end:

refusal:
        .byte "cse needs MEGA65 ROM 920413+ (Hyppo 1.2+)", $0D, 0

; The install: CODE + RODATA + KDATA + KCODE (one block, in the image
; and in CSE's window) and HELP (to the reserve 3.C000) from the PRG image
; (bank 0) to bank 3, then BSS cleared — three chained F018B jobs.
install_jobs:
        .byte DMA_OPT_F018B, $00
        .byte DMA_COPY | DMA_CHAIN
        .word __CODE_SIZE__ + __RODATA_SIZE__ + __KDATA_SIZE__ + __KCODE_SIZE__
        .word __CODE_LOAD__
        .byte BANK_USER
        .word __CODE_RUN__
        .byte BANK_CSE
        .byte $00
        .word 0
        .byte $00                               ; options: none
        .byte DMA_COPY | DMA_CHAIN
        .word __HELP_SIZE__
        .word __HELP_LOAD__
        .byte BANK_USER
        .word __HELP_RUN__
        .byte BANK_CSE
        .byte $00
        .word 0
        .byte $00
        .byte DMA_FILL
        .word __BSS_SIZE__
        .byte $00, $00, $00                     ; the fill byte
        .word __BSS_RUN__
        .byte BANK_CSE
        .byte $00
        .word 0

.endif ; PLATFORM_M65
