; dasm.s — table-driven disassembler (6502 / 6510 / 4510 / 45GS02; the
; CMOS mode's 65C02)
; Owner: doc/modules/dasm.md
;
; Interface:
;   dasm_insn (A/X = addr lo/hi)
;     Output: NUL-terminated PETSCII string in dasm_buf
;     Returns instruction length in A (1 to INSN_MAX: 3, m65 5)
;
; CPU view: asm_cpu (build_system.md § Builds and CPU sets) selects one of
; the build's CPU views.  Every opcode fact comes from the generated
; dasm_tables.s (one block per CPU set); this file holds none:
;
;   dasm_cpu_map_lo/hi[asm_cpu]  → the view's map block:
;       +0    256 B  mnemonic index per opcode (0 = MNE_UNK, "...")
;       +256  128 B  mode per opcode, two 4-bit modes per byte (even = low;
;                    m65: one byte per opcode, 256 B — DASM_BYTE_MODES)
;   DASM_SUBSET_CPU              → the asm_cpu whose view is the subset
;       bitmap dasm_view_bm over its map (sets with one only); an opcode
;       outside it lists as "..."
;   dasm_mode_len / dasm_mode_fmt[mode]  → length and operand format
;   dasm_mne_str[index]          → 3 chars packed into 2 bytes (5 bits/char)
;
; A bit-digit key (MNE_DIGIT_LO..HI) is listed with the opcode's bits 6:4
; as its digit (RMB3).

        .include "platform.inc"
        .include "dasm_mne_idx.s"   ; MNE_UNK, MNE_DIGIT_*, DASM_SUBSET_CPU,
                                    ; DASM_BYTE_MODES, MNE_QSFX_*, MNE_QNAME_*
        .include "cpu_set.inc"      ; MODE_*, ASM_CPU_*, INSN_MAX

        .export dasm_insn, dasm_insn_pre, _dasm_in
.ifdef MEGA_SUPPORT
        .export _dasm_pfx               ; the debugger's step reads it
.endif
        .export dasm_buf

        .importzp asm_cpu
        .import dasm_mne_str, dasm_mode_len, dasm_mode_fmt
        .import dasm_cpu_map_lo, dasm_cpu_map_hi
.ifdef DASM_SUBSET_CPU
        .import dasm_view_bm
.endif
.ifdef MEGA_SUPPORT
        .import dasm_q_map
PFX_Q     = %00000001           ; _dasm_pfx: $42 $42 peeled
PFX_FAR   = %00000010           ;            $EA peeled: [ ] for ( )
PFX_ASZPI = %00000100           ;            ZPIZ printed ($nn): a Q-map 2 form
.endif
        .import kernal_bank_out, kernal_bank_in

; ── ZP usage ─────────────────────────────────────────────
.importzp _dasm_ptr, _dasm_mne, _dasm_wptr, _dasm_midx, _dasm_mode

; ── BSS ──────────────────────────────────────────────────
.segment "BSS"
dasm_buf:      .res 24         ; output buffer (NUL-terminated PETSCII)
_dasm_in:      .res INSN_MAX ; input snapshot (the longest insn) read from
                               ; the user's address with the caller's bank
                               ; state still in force, so KERNAL ROM at
                               ; $E000+ is captured BEFORE dasm_insn banks
                               ; out for its internal table reads.  See the
                               ; rationale in dasm_insn's docstring.
.ifdef MEGA_SUPPORT
_dasm_pfx:     .res 1          ; the peeled prefixes (PFX_*), dasm.md § Prefix peel
.endif

; ── CODE ─────────────────────────────────────────────────
.segment "CODE"

; ════════════════════════════════════════════════════════════
; Entry point: dasm_insn
;   A = addr lo, X = addr hi
;   Returns length in A.  dasm_buf filled with PETSCII + NUL.
;
; dasm_insn owns its own KERNAL banking — callers don't manage
; it.  dasm_mne_str lives under KERNAL ROM (KDATA), so the decoder
; runs with KERNAL banked out.  Inside an asm_assemble batch
; (kernal_out=1) the bank helpers short-circuit, so this wrapper
; costs only the flag check on each call from inside the batch.
;
; KERNAL-ROM read fix: snapshot the longest instruction's bytes
; (INSN_MAX) from the user's address into _dasm_in BEFORE banking out — otherwise
; disassembly of `$E000+` would read the RAM under KERNAL (mostly
; $00 / $FF) and produce a stream of "brk" / "..." instead of the
; real KERNAL instructions.  The snapshot uses whatever bank state
; the caller had in force: at the REPL prompt that's KERNAL-in
; (so `d $E000` gets ROM); inside an asm_assemble batch that's
; KERNAL-out (so user RAM under KERNAL is what the user wrote).
; Either way, the user's "current view" of memory is what gets
; disassembled.
;
; The decoder has one exit (finish); its length survives the
; bank_in through pha / pla.
; ════════════════════════════════════════════════════════════
.proc dasm_insn
        sta _dasm_ptr
        stx _dasm_ptr+1
.ifdef MEGA_SUPPORT
        pha                     ; FAR_USER may rewrite the offset (the
        txa                     ; I/O row): keep the user address
        pha
        FAR_USER _dasm_ptr
.endif
        ; Snapshot the bytes from the user address while the caller's
        ; bank state is still in force.
        ldy #INSN_MAX - 1
@cp:    FAR_LDA _dasm_ptr
        sta _dasm_in,y
        dey
        bpl @cp
.ifdef MEGA_SUPPORT
        pla                     ; _dasm_ptr = the user address again:
        sta _dasm_ptr+1         ; format_operand's branch targets
        pla
        sta _dasm_ptr
.endif
; dasm_insn_pre — entry for a caller that has filled _dasm_in (INSN_MAX B)
; and _dasm_ptr (the bytes' real PC, for branch targets) itself:
; the REPL's user-ZP staged view.  A label only, so the decoder's
; layout and cycle counts are unchanged.
::dasm_insn_pre:
        jsr kernal_bank_out
        jsr dasm_decode         ; A = length on return
        pha                     ; save length before bank_in clobbers A
        jsr kernal_bank_in
        pla
        rts
.endproc

; ── dasm_decode — map lookup, runs with KERNAL banked out ────
; Returns the instruction length in A (via finish).
.proc dasm_decode
        lda #0
        sta _dasm_wptr          ; reset buffer write position

        ; The view's map block → _dasm_mne (free until print_mne).
        ldx asm_cpu
        lda dasm_cpu_map_lo,x
        sta _dasm_mne
        lda dasm_cpu_map_hi,x
        sta _dasm_mne+1
.ifdef MEGA_SUPPORT
        lda #0
        sta _dasm_pfx
        cpx #ASM_CPU_45GS02     ; peel its prefixes
        bne :+
        jsr _dasm_peel
        ldx asm_cpu
:
.endif
        ldy _dasm_in            ; the opcode (after the peel)

.ifdef DASM_SUBSET_CPU
        ; The subset view: an opcode outside its bitmap lists as "...".
        cpx #DASM_SUBSET_CPU
        bne @mapped
        tya
        lsr
        lsr
        lsr
        tax                     ; X = opcode >> 3
        tya
        and #$07
        tay
        lda _bit_tab,y
        and dasm_view_bm,x
        bne @in_view
        lda #MNE_UNK
.ifdef DASM_SUBSET_RENAME_OP
@imp:   sta _dasm_midx
        lda #0
.else
        sta _dasm_midx
.endif
        sta _dasm_mode          ; MODE_IMP = 0: length 1, no operand
        jmp finish
@in_view:
        ldy _dasm_in
.ifdef DASM_SUBSET_RENAME_OP
        ; The one opcode the subset view names apart from its map (m65:
        ; $EA lists as NOP in the 6502 view, as EOM in the 4510's: D3).
        cpy #DASM_SUBSET_RENAME_OP
        bne @mapped
        lda #DASM_SUBSET_RENAME_MNE
        bne @imp                ; (index > 0: always)
.endif
@mapped:
.endif
        lda (_dasm_mne),y       ; mnemonic index
        sta _dasm_midx
.ifdef DASM_BYTE_MODES
        inc _dasm_mne+1         ; → the mode bytes (block + 256)
        lda (_dasm_mne),y
.else
        inc _dasm_mne+1         ; → the mode nibbles (block + 256)
        tya
        lsr                     ; C = opcode bit 0
        tay
        lda (_dasm_mne),y
        bcc @even
        lsr
        lsr
        lsr
        lsr
@even:  and #$0F
.endif
        sta _dasm_mode
        ; fall through
.endproc

; ════════════════════════════════════════════════════════════
; finish — print mnemonic + operand, return length
;   _dasm_midx = mnemonic index
;   _dasm_mode = mode index
;   Returns instruction length in A.
; ════════════════════════════════════════════════════════════
.proc finish
        jsr print_mne           ; name (+ digit) + space
        jsr format_operand      ; mode-driven operand output + the NUL
        ; Return instruction length from mode
        ldx _dasm_mode
.ifdef MEGA_SUPPORT
        lda _dasm_pfx           ; + the prefixes' length: Q 2, far 1
        and #PFX_Q | PFX_FAR
        tay
        lda dasm_mode_len,x
        clc
        adc @pfx_len,y
        rts
@pfx_len: .byte 0, 2, 1, 3
.else
        lda dasm_mode_len,x
        rts
.endif
.endproc

; ════════════════════════════════════════════════════════════
; print_mne — write the mnemonic (+ bit digit) + space to buffer
; ════════════════════════════════════════════════════════════
.proc print_mne
        lda _dasm_midx
.ifdef MEGA_SUPPORT
        ; Under a Q prefix a Q-name stem (LDA STA ORA DEC INC) lists by the
        ; name after it (ldq) — dasm.md § Design, *Mnemonic strings*.
        tay
        lda _dasm_pfx
        and #PFX_Q
        beq :+
        cpy #MNE_QNAME_LO
        bcc :+
        cpy #MNE_QNAME_HI + 1
        bcs :+
        iny
:       tya
.endif
        asl                     ; ×2
        tax
        lda dasm_mne_str,x
        sta _dasm_mne
        lda dasm_mne_str+1,x
        sta _dasm_mne+1

        ; char 1: hi >> 2
        lda _dasm_mne
        lsr
        lsr
        jsr emit_alpha

        ; char 2: ((hi & 3) << 3) | (lo >> 5) — lo's top three bits
        ; shifted into hi (dead after char 1), its low five bits
        lda _dasm_mne+1
        asl
        rol _dasm_mne
        asl
        rol _dasm_mne
        asl
        rol _dasm_mne
        lda _dasm_mne
        and #$1F
        jsr emit_alpha

        ; char 3: lo & $1F
        lda _dasm_mne+1
        and #$1F
        jsr emit_alpha

        ; The fourth column (dasm.md § Design, *The mnemonic column*):
        ; where the CPU set has four-letter names it is always written
        ; — a bit digit, a `q`, or a blank after a three-letter name —
        ; so the operands of a listing line up.  One .ifdef, before the
        ; proc's first use of the symbol: a later .ifdef in the same
        ; scope finds the use's local entry and reads undefined (ca65).
.ifdef MNE_DIGIT_LO
        ; bit-digit key: append the opcode's bits 6:4 (RMB3, BBS7)
        lda _dasm_midx
        cmp #MNE_DIGIT_LO
        bcc pm_nodigit
        cmp #MNE_DIGIT_HI+1
        bcs pm_nodigit
        lda _dasm_in
        lsr
        lsr
        lsr
        lsr
        and #$07
        ora #$30                ; '0'..'7'
        bne pm_fourth           ; always
pm_nodigit:
  .ifdef MEGA_SUPPORT
        ; Under a Q prefix a Q-suffix stem lists with its `q` (adcq).
        lda _dasm_pfx
        and #PFX_Q
        beq pm_pad
        lda _dasm_midx
        cmp #MNE_QSFX_LO
        bcc pm_pad
        cmp #MNE_QSFX_HI + 1
        bcs pm_pad
        lda #$51                ; 'Q'
        bne pm_fourth           ; always
pm_pad:
  .endif
        lda #$20                ; a three-letter name: the column blank
pm_fourth:
        jsr buf_putc
.endif
        lda #$20                ; the space before the operand
        jmp buf_putc
.endproc

; ════════════════════════════════════════════════════════════
; format_operand — write operand based on _dasm_mode, then the NUL
;   The format byte (dasm.md § Design, *Mode formatting*): high nybble
;   the operand type, low nybble the suffix.  Every exit writes its
;   suffix string with its NUL (0: the NUL alone); _dasm_wptr is not
;   advanced past the operand's last buf_putc.
; ════════════════════════════════════════════════════════════
.proc format_operand
        ldx _dasm_mode
        lda dasm_mode_fmt,x
        bne @operand            ; mode 0 = IMP → the NUL alone (A = 0)
@sfx:   tay                     ; A = the suffix (0-7)
        ldx _sfx_off,y
@putx:  ldy _dasm_wptr
@puts:  lda _sfx_str,x          ; the suffix string, its NUL included
        sta dasm_buf,y
        beq @done
        iny
        inx
        bne @puts               ; (always)
@done:  rts

@operand:
        pha                     ; the format byte: its suffix at the end
        lsr
        lsr
        lsr
        lsr
        tax                     ; X = the operand type (buf_putc keeps X)
.ifdef MEGA_SUPPORT
        cpx #$06                ; Accumulator mode: bare (after a Q form `a`
        beq @suffix             ;   would read back as a label; asm_line.md
.else                           ;   § Mnemonic word)
        cpx #$06
        beq @acc
.endif
        ; The prefix: '#' (3, m65 9 IMM16), '(' (4, 5), then '$' for
        ; every operand (a branch's: its target's)
        lda #$23                ; '#'
        cpx #$03
        beq @pfx
.ifdef MEGA_SUPPORT
        cpx #$09
        beq @pfx
.endif
        cpx #$04
        bcc @dollar
        cpx #$06
        bcs @dollar
.ifdef MEGA_SUPPORT
        jsr _dasm_open          ; '(' or, far, '['
        jmp @dollar
.else
        lda #$28                ; '('
.endif
@pfx:   jsr buf_putc
@dollar:
        lda #$24                ; '$'
        jsr buf_putc
        cpx #$07
        beq @rel
        cpx #$08
        beq @zprel
.ifdef MEGA_SUPPORT
        cpx #$0A
        beq @rel16
        cpx #$09
        beq @op16               ; IMM16
.endif
        cpx #$02
        beq @op16
        cpx #$05
        bne @op8
@op16:  lda _dasm_in+2          ; 16-bit: hi, then lo as the 8-bit one
        jsr buf_hex2
@op8:   lda _dasm_in+1
        bcc @hex                ; (always: C = 0 from cpx #$05, or buf_hex2's)

.ifndef MEGA_SUPPORT
@acc:   lda #$41                ; Accumulator mode: 'a' (PETSCII)
        jsr buf_putc
        bne @suffix             ; (always: _dasm_wptr > 0)
.endif

@zprel: ; ZPREL: $XX,$XXXX (BBR/BBS) — the ZP byte, then the branch
        ; target from PC+3 + signed offset at op+2.
        lda _dasm_in+1
        jsr buf_hex2
        lda #$2C                ; ','
        jsr buf_putc
        lda #$24                ; '$'
        jsr buf_putc
        ldy #2
        .byte $2C               ; BIT abs: skip @rel's ldy
@rel:   ; Relative branch: target = PC + 2 + signed offset at op+1.
        ldy #1
        jsr _compute_branch_target
@target:                        ; A/X = the target: "XXXX"
        pha
        txa
        jsr buf_hex2            ; hi
        pla
@hex:   jsr buf_hex2

@suffix:
        pla                     ; format byte
        and #$0F                ; its suffix
.ifdef MEGA_SUPPORT
        cmp #$06
        beq @paren_z
        jmp @sfx

@rel16: ; REL16: target = the instruction's last byte (PC + 2) + offset16
        clc
        lda _dasm_ptr
        adc _dasm_in+1
        tay
        lda _dasm_ptr+1
        adc _dasm_in+2
        tax
        tya
        clc
        adc #2
        bcc @target
        inx
        bcs @target             ; (always: C = 1)

@paren_z:                       ; ),z — or ($nn) for a Q-map 2 form
        jsr _dasm_close         ;   (dasm.md § Design)
        ldx #_SX_Z
        lda _dasm_pfx
        and #PFX_ASZPI
        beq :+
        ldx #_SX_Z + 2          ; its NUL: no ,z
:       jmp @putx
.else
        bpl @sfx                ; (always)
.endif
.endproc

.ifdef MEGA_SUPPORT
; ════════════════════════════════════════════════════════════
; _dasm_peel — the 45GS02's prefixes (dasm.md § Prefix peel), asm_cpu 4:
;   $42 $42 op      Q, when op has a Q form
;   $42 $42 $EA op  Q + far, when op is far-capable with a Q form
;   $EA op          far, when op is far-capable (its mode ZPIZ)
; The snapshot is shifted left by the prefixes' length; _dasm_pfx says
; which.  In: _dasm_mne = the map block.  Clobbers A, X, Y.
; ════════════════════════════════════════════════════════════
.proc _dasm_peel
        lda _dasm_in
        cmp #$EA
        beq @far
        cmp #$42
        bne @none
        cmp _dasm_in+1
        bne @none
        ldy _dasm_in+2
        cpy #$EA
        bne @q
        ldy _dasm_in+3          ; $42 $42 $EA op
        jsr @farcap
        bne @none
        jsr @qform
        beq @none
        cmp #2
        lda #PFX_Q | PFX_FAR
        ldx #3
        bne @qpfx
@q:     jsr @qform              ; $42 $42 op
        beq @none
        cmp #2                  ; C = 1: Q map 2, its ZPIZ written ($nn)
        lda #PFX_Q
        ldx #2
@qpfx:  bcc @shift
        ora #PFX_ASZPI
        bne @shift
@far:   ldy _dasm_in+1          ; $EA op
        jsr @farcap
        bne @none
        lda #PFX_FAR
        ldx #1
@shift: sta _dasm_pfx
        ldy #0
:       lda _dasm_in,x
        sta _dasm_in,y
        iny
        inx
        cpx #INSN_MAX
        bcc :-
@none:  rts

; @qform — A = the Q-map value of opcode Y (0 none, 1, 2); Z = 1: none.
@qform: tya
        lsr
        lsr
        tax
        tya
        and #3
        tay
        lda dasm_q_map,x
:       dey
        bmi :+
        lsr
        lsr
        bpl :-                  ; (always)
:       and #3
        rts

; @farcap — Z = 1 when opcode Y's mode in the map is ZPIZ (far-capable).
@farcap:
        inc _dasm_mne+1         ; the mode bytes (block + 256)
        lda (_dasm_mne),y
        dec _dasm_mne+1
        cmp #MODE_ZPIZ
        rts
.endproc

; _dasm_open / _dasm_close — '(' / ')', or '[' / ']' under a far prefix.
; Keep X.
_dasm_close:
        ldy #1
        .byte $2C               ; BIT abs: skip the ldy #0
_dasm_open:
        ldy #0
        lda _dasm_pfx
        and #PFX_FAR
        beq :+
        iny                     ; far: the brackets
        iny
:       lda _dasm_paren,y
        jmp buf_putc
.endif

; ════════════════════════════════════════════════════════════
; Branch-target helpers — shared between format_operand's
; @rel and @zprel paths.  Both compute target = PC + adj +
; signed_offset, where adj = 2 for REL (one-byte operand) or
; 3 for ZPREL (two-byte operand).  Adjustment = Y + 1, so
; callers just pass Y = 1 or 2.
; ════════════════════════════════════════════════════════════

.proc _compute_branch_target
        ; In: Y = offset byte index (1 for REL, 2 for ZPREL).
        ; Out: A/X = target = PC + (Y + 1) + sign-extended offset.
        ; No scratch byte: CODE stays read-only (ROM/CRT-ready).
        ldx _dasm_ptr+1         ; user PC hi
        lda _dasm_in,y          ; signed offset (from snapshot)
        bpl :+
        dex                     ; negative: pre-decrement hi
:       tya
        sec                     ; + 1: PC past this insn = Y + 1
        adc _dasm_ptr
        bcc :+
        inx
:       clc
        adc _dasm_in,y          ; + offset
        bcc :+
        inx
:       rts
.endproc

; ════════════════════════════════════════════════════════════
; Buffer write helpers
; ════════════════════════════════════════════════════════════

; emit_alpha: A = 5-bit char code (1-26=A-Z, 27='.'), write PETSCII;
; falls into buf_putc
.proc emit_alpha
        cmp #27                 ; C = 0 for a letter
        bcc :+
        lda #<($2E - $40 - 1)   ; '.': + $40 and the carry
:       adc #$40                ; 1→$41='A', etc. (PETSCII uppercase)
.endproc

; buf_putc: write A to dasm_buf at current position, advance.
; Clobbers Y; keeps A and X.
.proc buf_putc
        ldy _dasm_wptr
        sta dasm_buf,y
        inc _dasm_wptr
        rts
.endproc

; buf_hex2: write A as 2 hex digits to buffer
.proc buf_hex2
        pha
        lsr
        lsr
        lsr
        lsr
        jsr @nybble
        pla
        and #$0F
@nybble:
        cmp #$0A
        bcc @digit
        adc #$06                ; carry set from bcc: A + 7 = $41+'a'-10
@digit: adc #$30                ; '0'
        jmp buf_putc
.endproc


.segment "RODATA"

; The operand suffixes (format byte low nybble 0-5, m65 also 7; 6 is
; @paren_z's), NUL-terminated, the shorter ones inside the longer:
; _sfx_off[n] is suffix n's offset in _sfx_str (0: the NUL alone).
_sfx_str:
.ifdef MEGA_SUPPORT
_SX_SP = * - _sfx_str
        .byte $2C, $53, $50     ; ",sp" (and its "),y")
.endif
_SX_PY = * - _sfx_str
        .byte $29               ; "),y"
_SX_Y  = * - _sfx_str
        .byte $2C, $59          ; ",y"
_SX_0  = * - _sfx_str
        .byte 0                 ;   (and the NUL alone)
_SX_XP = * - _sfx_str
        .byte $2C, $58          ; ",x)"
_SX_P  = * - _sfx_str
        .byte $29, 0            ; ")"
_SX_X  = * - _sfx_str
        .byte $2C, $58, 0       ; ",x"
.ifdef MEGA_SUPPORT
_SX_Z  = * - _sfx_str
        .byte $2C, $5A, 0       ; ",z"
.endif
_sfx_off:
        .byte _SX_0, _SX_X, _SX_Y, _SX_P, _SX_XP, _SX_PY
.ifdef MEGA_SUPPORT
        .byte 0, _SX_SP         ; 6: @paren_z's; 7: ",sp),y"
.endif
.ifdef MEGA_SUPPORT
_dasm_paren:
        .byte $28, $29, $5B, $5D        ; ( ) [ ]
.endif

.ifdef DASM_SUBSET_CPU
; Bit masks for an opcode's bit within its bitmap byte (opcode & 7).
_bit_tab:
        .byte $01, $02, $04, $08, $10, $20, $40, $80
.endif
