; asm_line.s — single-line instruction assembler
; Owner: doc/modules/asm_line.md
;
; Assembles one instruction from a PETSCII string and writes the resulting
; bytes to the output buffer.
;
; Format: MNEMONIC [OPERAND]
;   - MNEMONIC: 3 letters (PETSCII $41–$5A, $61–$7A or $C1–$DA; AND #$5F
;               folds them, the key loop maps them to 1–26 for the hash
;               classifier), then a bit digit (RMB/SMB/BBR/BBS) or, on
;               m65, a `q` suffix (asm_line.md § Mnemonic word);
;               whitespace, end of line or ';' must follow
;   - OPERAND:  addressing-mode argument, same syntax as mode_parse accepts
;               (expressions and symbols via expr_eval_nb).
;               Zone B (REL): the operand is the target (narrow or wide);
;               the signed PC-relative offset is computed.
;
; Public entry point: asm_line (A/X = PETSCII text pointer)
;   Manages KERNAL banking, error recovery, SP save/restore.
;   Calls _asm_line_core internally.
;
; Internal entry point: _asm_line_core (KERNAL banked out)
;   asm_ptr   — ZP word pointing to the instruction string (PETSCII, null-terminated)
;   asm_pc    — current PC (lo, hi); required for REL offset computation
;   asm_out   — output buffer pointer (lo, hi)
;   asm_cpu   — 0 = 6502, 1 = 6510, 2 = 65C02, 3 = 4510, 4 = 45GS02
;               (global enumeration; the build's CPU set)
;   (sets Y = 0 itself)
;
; Exit (success):
;   asm_len — number of bytes written to [asm_out]
;   C = 0
;
; Error: jmp asm_error / asm_expr_error / asm_cpu_error (asm_err.s; does
;   not return — unwinds to _asm_saved_sp).  See asm_line.md § Design.

        .setcpu "6502"
        .include "platform.inc"

        .export asm_line
        .export _asm_line_core
        .import io_is_blank                ; cse_io.s
        .import asm_error, asm_cpu_error   ; asm_err.s
        .import asm_expr_error, last_err, expr_fwd           ; asm_err.s, expr.s
        .export reg_a, reg_x, reg_y, reg_sp, reg_p
.ifdef PLATFORM_M65
        .export reg_z, reg_b
.endif

        ; zero-page variables (zp.s)
        .importzp asm_pc, asm_out, asm_len
        .importzp asm_prof, asm_pidx, asm_base, asm_mode, asm_cpu
        .importzp asm_tmp

        ; addr_mode.s interface
        .importzp asm_ptr, asm_opr
        .import   mode_parse, asm_skip_ws, _au_commit
        .import   _au_no_acc            ; we set this before mode_parse

        ; mnemonic classifier
        .importzp mn_c1, mn_c2, mn_c3
        .import   mn_classify
        .import   mn_base_op, mn_profile

        ; opcode tables and helpers (opcode_lookup.s, mn_asm_tables.s)
        .import   asm_opcode_lookup
        .import   mn_modes_lo           ; ACC-bit test for IMP→ACC promotion
        .import   asm_oplen             ; operand bytes per mode (generated)
        .importzp ASM_ZONE_G            ; first multi-mode pidx (generated constant)

        .include "cpu_set.inc"          ; MODE_*, ASM_CPU_*, the set's switches
                                        ; (SET_EXT, HAS_ZONE_D)

; The digit zones D/E (RMB SMB BBR BBS, HAS_ZONE_D) exist in the CMOS mode
; and the 4510 set; only they read a digit suffix (asm_line.md § Mnemonic word).
.ifdef HAS_ZONE_D
        .importzp ASM_ZONE_D            ; zone D's pidx, E = D + 1 (generated)
        .importzp asm_tmp2              ; ZPREL's zero-page byte (mode_parse)
.endif

        ; banking
        .import kernal_bank_out, kernal_bank_in

.ifdef MEGA_SUPPORT
PFX_Q      = %00000001      ; asm_pfx: emit $42 $42
PFX_FAR    = %00000010      ;          emit $EA
PFX_QSFX   = %01000000      ;          the word had the `q` suffix
PFX_W16    = %10000000      ;          the caller's REL16 request
        .importzp ASM_ZONE_Q, ASM_ZONE_H
        .import   _au_far
SINK_SIZE  = 4                  ; a 5-byte instruction may overrun by 4
.else
SINK_SIZE  = 3
.endif

.ifdef PLATFORM_M65
        .import _asm_saved_sp           ; m65: zp.s's BSS
.else
        .importzp _asm_saved_sp
.endif

; ── BSS ───────────────────────────────────────────────────────────────────────
.segment "BSS"
; Saved user-code register state — populated by debugger.s on BRK/NMI
; entry, displayed by repl.s's cmd_reg (emit_reg), and reloaded into the CPU by
; debugger.s before continuing.
reg_a:         .res 1          ; saved A
reg_x:         .res 1          ; saved X
reg_y:         .res 1          ; saved Y
reg_sp:        .res 1          ; saved SP
reg_p:         .res 1          ; saved P (status flags)
.ifdef PLATFORM_M65
reg_z:         .res 1          ; saved Z  } the KERNAL's frame carries them on
reg_b:         .res 1          ; saved B  } m65; reg_a + 5 / + 6 for `r` (repl.s)
.endif
_asm_sink:     .res SINK_SIZE  ; bytes past a $FFFF wrap land here (refused)
.ifdef MEGA_SUPPORT
        .export asm_rel16
asm_pfx:       .res 1          ; this instruction's prefixes (PFX_*)
asm_rel16:     .res 1          ; caller: $80 = a branch takes REL16 (cleared here)
.endif

; (userland_zp_buf — the ZP exchange buffer of the kernel↔userland
; transitions, c64 — lives in mem.s beside zp_exchange, which swaps it
; with the live zero page.)

.segment "CODE"

; ── asm_line ─────────────────────────────────────────────────────────────────
; asm_line(text)
;
; Single shared entry point for both call paths:
;   - asm_src.s::process_line (inside asm_assemble's batched bank-out;
;     the inner bank helpers below short-circuit because kernal_out=1)
;   - repl.s::dot_assemble (single-line REPL `.` command; the inner
;     bank helpers do the actual KERNAL bank for KDATA-table reads)
;
; Input is PETSCII.  No encoding conversion.
;
; On entry:
;   A/X = text pointer (lo/hi, PETSCII)
;   Caller has already set asm_pc and asm_out.
;
asm_line:
        ; ── save text pointer ───────────────────────────────────────────
        sta asm_ptr
        stx asm_ptr+1

        ; ── save 6502 SP for error recovery ─────────────────────────────
        ; asm_cpu is set by the caller (main.s init, repl.s `u`, asm_src.s `.cpu`)
        tsx
        stx _asm_saved_sp

        ; ── bank out KERNAL for KDATA reads (no-op inside an asm_assemble
        ; batch — kernal_out=1 short-circuits both bank helpers)
        jsr kernal_bank_out

        ; ── call assembler ──────────────────────────────────────────────
        jsr _asm_line_core

        ; ── output wrapped past $FFFF with bytes to spare? _asm_emit
        ; parked them in _asm_sink: refuse as an expression overflow.
        lda asm_out
        sec
        sbc #<(_asm_sink+1)
        tax
        lda asm_out+1
        sbc #>(_asm_sink+1)
        bne @fits
        cpx #SINK_SIZE          ; asm_out in _asm_sink+1 .. +SINK_SIZE ?
        bcc _asm_ovfl
@fits:

        ; ── bank back in.  bank_in clobbers A, so reload asm_len after.
        jsr kernal_bank_in
        lda asm_len             ; success: return byte count
        ldx #0                  ; hi byte = 0
        rts

; ── _asm_imm_chk — an IMM operand must fit a byte ───────────────────────────
; $00xx, or -128..-1 ($FF80..$FFFF); else expression overflow (asm_line.md
; § Immediate range).  Skipped when the operand read an undefined symbol
; (pass 0 sizes it with a dummy value).  Preserves A, Y.
_asm_imm_chk:
        bit expr_fwd
        bmi @ok                 ; undefined: pass-0 dummy, not checked
        ldx asm_opr+1
        beq @ok
        inx
        bne _asm_ovfl           ; hi neither $00 nor $FF
        bit asm_opr
        bpl _asm_ovfl           ; $FF80..$FFFF: -128..-1
@ok:    rts
_asm_ovfl:                      ; (asm_line's wrap refusal too)
        lda #3                  ; ERR_OVERFLOW (expr.md)
        sta last_err
        jmp asm_expr_error

; ── _asm_emit ────────────────────────────────────────────────────────────────
; Write A to [asm_out]; advance asm_out; increment asm_len.  Out: C = 0
; (every zone's success exit is a tail call here).  X kept.
_asm_emit:
        ldy #0
        FAR_STA asm_out
        inc asm_out             ; advance the output pointer
        bne @len
        inc asm_out+1
        bne @len                ; $FFFF → $0000: never write the CPU port
        ldy #<_asm_sink         ; park any further byte (asm_line refuses)
        sty asm_out
        ldy #>_asm_sink
        sty asm_out+1
        FAR_BANK asm_out, BANK_CSE
@len:   inc asm_len
        clc
        rts

.ifndef MEGA_SUPPORT
; ── _asm_rel8 — an 8-bit branch offset ───────────────────────────────────────
; In: A = the instruction's length, asm_opr = the target, asm_pc.
; Out: X = target − (asm_pc + A), which must be −128..127 (its high
; byte the low byte's sign extension, as _asm_fits8 tests it), else
; asm_error (`;?syntax`).  Clobbers A, Y, asm_tmp.
_asm_rel8:
        clc
        adc asm_pc
        sta asm_tmp
        lda asm_pc+1
        adc #0
        tay                     ; Y:asm_tmp = asm_pc + A
        sec
        lda asm_opr
        sbc asm_tmp
        tax                     ; X = the offset's low byte
        sty asm_tmp
        lda asm_opr+1
        sbc asm_tmp             ; A = its high byte
        cpx #$80                ; C = the low byte's sign
        adc #0                  ; 0 exactly when A is its extension
        bne @range
        rts
@range: jmp asm_error

.else
; ── _asm_reld — a branch offset, 16 bits ──────────────────────────────────────
; In: A = the instruction's length, asm_opr = the target, asm_pc.
; Out: asm_opr = d = target − (asm_pc + A); C = 0 when d fits a byte
; (−128..127; REL16 counts from the same last byte).  Clobbers A, X,
; asm_tmp.
_asm_reld:
        clc
        adc asm_pc
        sta asm_tmp
        lda asm_pc+1
        adc #0
        tax                     ; X:asm_tmp = asm_pc + A
        sec
        lda asm_opr
        sbc asm_tmp
        sta asm_opr
        stx asm_tmp
        lda asm_opr+1
        sbc asm_tmp
        sta asm_opr+1
        ; fall through
; ── _asm_fits8 — C = 0 when asm_opr (16 bits) is −128..127 ────────────────────
_asm_fits8:
        clc
        lda asm_opr
        adc #$80                ; C = 1 from $80..$FF
        lda asm_opr+1
        adc #0                  ; 0 exactly for $FF80..$007F
        cmp #1
        rts

; ── _asm_m65_mode — the m65 rules on a parsed mode ────────────────────────────
; In: asm_mode.  Out: asm_mode, A = it; asm_pfx gains PFX_FAR.
; Far ([e], [e],z) on the 45GS02 only (;?cpu); `#e` on a profile without
; IMM but with IMM16 is IMM16 (asm_line.md § Prefixes, § IMM16 promotion).
_asm_m65_mode:
        lda _au_far
        beq @not_far
        lda asm_cpu
        cmp #ASM_CPU_45GS02
        bne @cpu
        lda asm_pfx
        ora #PFX_FAR
        sta asm_pfx
@not_far:
        lda asm_mode
        cmp #MODE_IMM
        bne @done
        jsr asm_opcode_lookup   ; C = 0: IMM
        bcc @done
        lda #MODE_IMM16
        sta asm_mode
@done:  lda asm_mode
        rts
@cpu:   jmp asm_cpu_error

; ── _asm_prefixes — emit the instruction's prefixes; A kept ──────────────────
_asm_prefixes:
        pha
        lda asm_pfx
        and #PFX_Q
        beq :+
        lda #$42
        jsr _asm_emit
        lda #$42
        jsr _asm_emit
:       lda asm_pfx
        and #PFX_FAR
        beq :+
        lda #$EA
        jsr _asm_emit
:       pla
        rts
.endif

; ═════════════════════════════════════════════════════════════════════════════
; _asm_line_core  —  assembler core
; ═════════════════════════════════════════════════════════════════════════════
_asm_line_core:
.ifdef MEGA_SUPPORT
        lda asm_rel16           ; the caller's width request starts asm_pfx;
        sta asm_pfx             ;   cleared now, so no exit leaves it set
        lda #0
        sta asm_rel16
.else
        lda #0
.endif
        sta asm_len             ; initialise byte counter

        ldy #0
        jsr asm_skip_ws         ; leading white space (space, $A0, $09)

        ; ── the key: 3 letters → mn_c1, mn_c2, mn_c3 (1–26) ──────────────────
        ; Letters only: AND #$5F folds PETSCII lowercase $61–$7A, shifted
        ; $C1–$DA (and $E1–$FA) onto $41–$5A; anything else — digit,
        ; punctuation, NUL, screen code — is `;?syntax` here, so
        ; mn_classify only ever sees 1–26 (asm_line.md § asm_line).
        ldx #0
@key:   lda (asm_ptr),y
        iny
        and #$5F
        sec
        sbc #$41                ; 'A' → 0
        cmp #26
        bcs @bad                ; not a letter
        adc #1                  ; C=0: A = 1..26
        sta mn_c1,x
        inx
        cpx #3
        bne @key
        .assert mn_c2 = mn_c1 + 1 && mn_c3 = mn_c1 + 2, error, "mn_c1..mn_c3 not contiguous"

.ifdef HAS_ZONE_D
        ; An optional digit suffix 0-7: asm_tmp = bit << 4 | 1, else 0
        ; (bit 0 is set in every digit-zone opcode, so `ora` keeps it).
        ldx #0
        lda (asm_ptr),y
        sec
        sbc #$30                ; '0'
        cmp #8
        bcs :+
        asl
        asl
        asl
        asl
        ora #1
        tax
        iny
:       stx asm_tmp
.endif
.ifdef MEGA_SUPPORT
        ; Or the `q` suffix: the Q form of a quad stem (judged after the gate).
        txa
        bne @no_q               ; a digit already
        lda (asm_ptr),y
        and #$5F
        cmp #$51                ; 'Q'
        bne @no_q
        iny
        lda asm_pfx
        ora #PFX_QSFX
        sta asm_pfx
@no_q:
.endif

        ; The word ends here: whitespace, end of line or ';' must follow
        ; (asm_line.md § Mnemonic word).
        lda (asm_ptr),y
        beq @word_ok
        jsr io_is_blank         ; space, $A0, $09
        beq @word_ok
        cmp #';'
        beq @word_ok
@bad:   jmp asm_error
@word_ok:
        ; Skip the whitespace after the word; asm_ptr to the operand's
        ; start (mode_parse reads from Y = 0).
        jsr asm_skip_ws
        jsr _au_commit          ; asm_ptr += Y; Y = 0

        ; ── classify mnemonic ─────────────────────────────────────────────────
        jsr mn_classify
        bcs @bad                ; unknown mnemonic
        tax
        lda mn_base_op,x
        sta asm_base
        lda mn_profile,x
.if .defined(SET_EXT) .or .defined(CPU_6510) .or .defined(MEGA_SUPPORT)
        sta asm_prof            ; (read by the CPU-mode gate's sets below;
.endif                          ;   the plain 6502 reads it on no path)
        and #$3F
        sta asm_pidx            ; raw profile index (bits 5:0; 7:6 = cat)

        ; ── CPU-mode gate ─────────────────────────────────────────────────
        ;
        ; asm_prof bits 7:6 are the key's category; a set holds only its
        ; own keys, so each set's gate sees only its own categories
        ; (asm_line.md § asm_cpu × category gate matrix):
        ;   c64-6502              cat 00 only — no gate
        ;   c64-6510              00 accept; 10 (illegal) on the 6510 only
        ;   the CMOS mode, m65    00 accept; 01 the extension profile on
        ;   (SET_EXT)             the set's upper CPUs, the NMOS one on the
        ;                         6502; 11 on the upper CPUs only; m65 also
        ;                         10, a Q name, on the 45GS02 (its Q prefix)
.ifdef SET_EXT
        lda asm_prof
        and #$C0
        beq @no_upgrade         ; cat 00
        ldx asm_cpu
        beq @cpu_err            ; the 6502: cat 01's NMOS profile only
.ifdef MEGA_SUPPORT
        cmp #$80
        beq @qname
.endif
        cmp #$40
        bne @no_upgrade         ; cat 11: accept
        inc asm_pidx            ; cat 01: the extension profile
        bne @no_upgrade         ; (always)
@cpu_err:
        cmp #$40                ; (A = cat) cat 01: its NMOS profile
        beq @no_upgrade
        jmp asm_cpu_error
.ifdef MEGA_SUPPORT
@qname: cpx #ASM_CPU_45GS02
        bne @cpu_err
        lda asm_pfx
        ora #PFX_Q
        sta asm_pfx
.endif
.elseif .defined(CPU_6510)
        lda asm_prof
        and #$C0
        beq @no_upgrade         ; cat 00
        lda asm_cpu             ; cat 10 (illegal): the 6510 only
        bne @no_upgrade
        jmp asm_cpu_error
.endif
@no_upgrade:

.ifdef MEGA_SUPPORT
        ; ── the `q` suffix: a quad stem's Q form, on the 45GS02 ────────────
        ; Accepted iff the key is no Q name and its effective profile lies in
        ; zone Q; the Q profile is the next.  Else ;?cpu for a quad stem off
        ; the 45GS02, ;?syntax for any other key (asm_line.md § gate matrix).
        bit asm_pfx
        bvc @q_done             ; no `q`
        lda asm_prof
        and #$C0
        cmp #$80
        beq @q_bad              ; a Q name takes no suffix
        lda asm_pidx
        cmp #ASM_ZONE_Q
        bcc @q_bad
        cmp #ASM_ZONE_H
        bcs @q_bad              ; no quad stem
        ldx asm_cpu
        cpx #ASM_CPU_45GS02
        beq :+
        jmp asm_cpu_error
:       inc asm_pidx            ; the Q profile
        lda asm_pfx
        ora #PFX_Q
        sta asm_pfx
        bne @q_done             ; (always)
@q_bad: jmp asm_error
@q_done:
.endif

        ; ── ACC-vs-label disambiguation flag ──────────────────────────────────
        ; Tell mode_parse whether the literal `A` operand is the ACC token
        ; (profile accepts ACC → flag = 0) or a single-letter label
        ; (profile rejects ACC → flag nonzero).  See
        ; doc/modules/asm_line.md § ACC mode handling.
        ldx asm_pidx
        lda mn_modes_lo,x
        and #$02                ; isolate MODE_ACC bit: $02 if accepted, $00 if not
        eor #$02                ; invert: $00 if accepted, $02 if not
        sta _au_no_acc
.ifdef MEGA_SUPPORT
        lda asm_pfx             ; after a Q form `a` is a label: bare only
        and #PFX_Q              ;   (asm_line.md § Mnemonic word)
        beq :+
        sta _au_no_acc
:
.endif

        ; ── reset Y=0 before zone dispatch ────────────────────────────────────
        ; mn7_classify clobbers Y (sets Y=mn_c2 for the hash table lookup).
        ; All zone paths that call mode_parse require Y=0 on entry.
        ldy #0

        ; ── zone dispatch ─────────────────────────────────────────────────────
        ; pidx < ASM_ZONE_G is a fixed zone, numbered A B D E (a CPU set
        ; has only the zones it needs: the C64 sets A B; on m65 zone B is
        ; three profiles, REL, REL + REL16, REL16: pidx 1-3); the rest is
        ; multi-mode (asm_line.md § Design).
.ifdef HAS_ZONE_D
        ; The digit zones first, with the digit suffix: exactly on them.
        lda asm_pidx
        sec
        sbc #ASM_ZONE_D
        cmp #2                  ; C = 0: zone D (A = 0) or E (A = 1)
        ldx asm_tmp             ; Z = 1: no digit (C kept)
        bcs @not_de
        beq @de_err             ; a digit zone without its digit
        lsr                     ; C = 1: zone E
        bcs @zone_e

; ── Zone D/E: bit-ops — the digit (asm_tmp) is the bit ────────────────────────
                                ; zone D: RMB / SMB zp
        jsr mode_parse
        cpx #MODE_ZP
        bne @de_err
        lda asm_base
        ora asm_tmp
        jsr _asm_emit
        lda asm_opr
        jmp _asm_emit           ; tail call: C = 0
@zone_e:                        ; BBR / BBS zp,target
        jsr mode_parse          ; ZPREL: asm_opr = target, asm_tmp2 = zp
        cpx #MODE_ZPREL
        bne @de_err
        lda asm_base
        ora asm_tmp             ; the opcode, before the offset takes asm_tmp
        pha
        lda #3                  ; the instruction's length
.ifdef MEGA_SUPPORT
        jsr _asm_reld
        bcs @de_err
        ldx asm_opr             ; X = offset
.else
        jsr _asm_rel8           ; X = offset
.endif
        pla
        jsr _asm_emit           ; preserves X
        lda asm_tmp2
        jsr _asm_emit
        txa
        jmp _asm_emit
@not_de:
        beq @no_digit           ; no digit on another key
@de_err:
        jmp asm_error
@no_digit:
.endif
        lda asm_pidx
        cmp #ASM_ZONE_G
        bcc @fixed

; ── Zone G/H: multi-mode (pidx >= ASM_ZONE_G) ────────────────────────────────
        ; Parse the addressing-mode argument.
        jsr mode_parse          ; X = the mode
        stx asm_mode
.ifdef MEGA_SUPPORT
        jsr _asm_m65_mode       ; far, IMM16; A = asm_mode
.else
        txa
.endif
        cmp #MODE_IMM
        bne :+
        jsr _asm_imm_chk        ; A = MODE_IMM kept (≠ 0)
:
        ; ── IMP → ACC promotion for ACC-accepting profiles ────────────────
        ; A bare mnemonic on an ACC-accepting profile (ASL, LSR, ROL,
        ; ROR; CMOS DEC, INC) means accumulator mode.  mode_parse
        ; returns MODE_IMP for an empty operand; promote to MODE_ACC here
        ; when the profile accepts ACC.  We reuse `_au_no_acc` (set above
        ; from the same `mn_modes_lo[asm_pidx] & (1 << MODE_ACC)` test that
        ; gates the SC_A path in mode_parse) instead of re-reading the
        ; table — same signal, half the bytes.  Profiles that reject ACC
        ; keep MODE_IMP and fall to asm_opcode_lookup, which rejects (the
        ; documented "bare implied is invalid for non-ACC multi-mode"
        ; path).  See doc/modules/asm_line.md § ACC mode handling.
        cmp #0                  ; MODE_IMP = 0
        bne @lookup
.ifndef MEGA_SUPPORT
        lda _au_no_acc
        bne @lookup             ; nonzero → ACC rejected → keep IMP
.endif                          ; m65: ACC always — after a Q form `a` is a
        lda #MODE_ACC           ;   label, but bare is ACC; no multi-mode
        sta asm_mode            ;   profile takes IMP, so the lookup judges
@lookup:
        ; Validate the mode against the effective profile and compute the
        ; opcode: base ^ delta[row[pidx] + mode] (opcode_lookup.s).
        jsr asm_opcode_lookup   ; C=0: A = opcode; C=1: mode not accepted
        bcs @err
.ifdef MEGA_SUPPORT
        jsr _asm_prefixes       ; $42 $42 if Q, $EA if far (A kept)
.endif
        jsr _asm_emit           ; emit opcode byte

        ; Emit operand bytes: 0, 1, or 2 depending on the mode.
        ldx asm_mode
        lda asm_oplen,x         ; operand byte count for this mode
        beq @gh_done            ; 0 bytes → done
        tax                     ; X = oplen (1 or 2)

        ; Emit asm_opr[0]  (always present for 1- and 2-byte operands)
        lda asm_opr
        jsr _asm_emit           ; clobbers A, Y — X preserved

        dex
        beq @gh_done            ; oplen was 1 → done

        ; Emit asm_opr[1]  (hi byte for 2-byte operands)
        lda asm_opr+1
        jmp _asm_emit           ; tail call: C = 0

@gh_done:
        rts                     ; C = 0 from _asm_emit

; ── the fixed zones ──────────────────────────────────────────────────────────
@fixed: tax
        bne @not_a

; ── Zone A: implied — the operand must be empty ──────────────────────────────
; End of line or a ';' comment (whitespace already skipped, Y=0).
        lda (asm_ptr),y
        beq @a_ok
        cmp #';'
        bne @err
@a_ok:  lda asm_base
        jmp _asm_emit           ; tail call: C = 0
@err:   jmp asm_error

@not_a:
; ── Zone B: REL — branch target ──────────────────────────────────────────────
@zone_b:
        jsr mode_parse
        ; The operand is the target, wide (MODE_ABS) or narrow (MODE_ZP —
        ; a zero-page target; asm_opr[1] is already 0 for a narrow value).
        cpx #MODE_ABS
        beq @rel_abs
        cpx #MODE_ZP
        bne @err                ; neither ABS nor ZP
@rel_abs:
.ifdef MEGA_SUPPORT
        ; asm_opr := d = target − (asm_pc + 2), 16 bits: REL's offset if
        ; it fits a byte, REL16's in any case (from the last byte).
        lda #2
        jsr _asm_reld
        ; The width (asm_line.md § Branches): the caller's REL16 request
        ; where the profile has REL16; else REL for a forward target or
        ; one in reach; else REL16; else out of range.
        bit asm_pfx
        bpl @b_auto
        jsr @b_try16
        bcc @b_emit16
@b_auto:
        lda #MODE_REL
        sta asm_mode
        jsr asm_opcode_lookup   ; C = 1: no REL (BSR)
        bcs @b_16
        pha                     ; the REL opcode
        jsr _asm_fits8          ; C = 0: in reach
        lda expr_fwd
        bne @b_8                ; a forward target takes REL
        bcc @b_8
        pla
@b_16:  jsr @b_try16
        bcs @b_err
@b_emit16:
        jsr _asm_emit
        lda asm_opr
        jsr _asm_emit
        lda asm_opr+1
        jmp _asm_emit
@b_8:   pla                     ; (keeps C)
        bcs @b_err              ; a forward REL out of reach
        jsr _asm_emit
        lda asm_opr
        jmp _asm_emit
@b_try16:                       ; C = 0, A = the REL16 opcode
        lda #MODE_REL16
        sta asm_mode
        jmp asm_opcode_lookup
@b_err: jmp asm_error
.else
        lda #2                  ; the instruction's length
        jsr _asm_rel8           ; X = offset
        lda asm_base
        jsr _asm_emit           ; preserves X
        txa
        jmp _asm_emit           ; tail call: C = 0
.endif
