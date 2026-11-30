; symtab.s — Symbol table: hash table with linear probing + name heap
; Owner: doc/modules/symtab.md
;
; Entry: hash(1) + value(2) + name_ptr(2) + scope(1) = 6 bytes;
; m65: + the value's upper word(2) at 6-7 = 8 bytes (32-bit values)
;   hash:      full 8-bit hash (all 256 values valid)
;   value:     16-bit symbol value
;   name_ptr:  pointer to name in heap ($0000 = empty slot)
;   scope:     bit 7 = ZP/ABS (0=ZP, 1=ABS)
;              bit 6 = pass stamp (sym_stamp at the define; sym_fwd)
;              bits 5-0 = reserved
;
; Names: PETSCII NUL-terminated strings copied into a heap on define,
; folded (shifted letters $C1-$DA stored as $41-$5A), so a lookup folds
; only its own name: compared case-insensitively.
; The heap persists until sym_clear — survives editing between assemblies.
;
; Interface (all via ZP):
;   sym_define:  in: sym_name (ptr), sym_val (16-bit; m65 32-bit), sym_wide (0=ZP, 1=ABS),
;                    sym_stamp
;                out: C=1 if table full or heap overflow; C=0: sym_fwd = 0 iff
;                     the name was defined before with this sym_stamp (a duplicate)
;   sym_lookup:  in: sym_name (ptr)
;                out: sym_val (16-bit; m65 32-bit), sym_wide (0/1), sym_fwd, C=1 if not found
;   Both save $01 on entry and restore it on every exit (nesting guard).
;   sym_clear:   (no args) — wipes all slots, resets heap

        .include "platform.inc"
        .export sym_define, sym_lookup, sym_clear
        .export sym_stamp, sym_fwd

        .import kernal_bank_out

        .importzp sym_name, sym_val, sym_wide

; ── Constants ────────────────────────────────────────────
SYM_SLOTS  = 256
SYM_MASK   = SYM_SLOTS - 1         ; $FF
.ifdef PLATFORM_M65
ENTRY_SIZE = 8              ; + the value's upper word (bytes 6-7)
.else
ENTRY_SIZE = 6              ; hash(1) + value(2) + name_ptr(2) + scope(1)
.endif
        .assert <SYM_TABLE = 0, error, "entry_ptr: SYM_TABLE page-aligned"

; Capacity = 256.  All slots are real entries: the empty marker is
; the value name_ptr=$0000 (unreachable since the heap lives at $E600+).
; Probe-wrap detection in sym_define / sym_lookup catches a full table.

; ── ZP scratch ───────────────────────────────────────────
.importzp _st_hash, _st_idx, _st_ptr, _st_nptr, _st_heap

; ── Banked RAM under KERNAL ROM ──────────────────────────
; $E000–$E5FF  sym_table   (256 slots × 6B = 1536 bytes)
; $E600–$EEFF  sym_heap    (2304 bytes, name heap; SYM_HEAP_END excl.)
; The rest of $E000–$FFFF: doc/memory_design.md § Banked layout.
SYM_P0       = $40              ; pass-0 stamp (scope bit 6)
        .assert >SYM_HEAP <> 0, error, "sym_define: a new name's sym_fwd is the heap's page"

.segment "BSS"
sym_stamp:   .res 1             ; in: stamp sym_define writes (asm_src)
sym_fwd:     .res 1             ; out of sym_lookup: entry stamp <> sym_stamp;
                                ;   of sym_define: 0 = defined before in this pass

sym_table    = SYM_TABLE

.segment "CODE"

; ═════════════════════════════════════════════════════════
; sym_clear — zero all 256 slots (6 pages; m65: 8), reset heap
;   Pure writer: stores under KERNAL pass through to RAM,
;   so no banking is required.
; ═════════════════════════════════════════════════════════
.proc sym_clear
        lda #0
        tax
@clr:   sta sym_table,x
        sta sym_table+$100,x
        sta sym_table+$200,x
        sta sym_table+$300,x
        sta sym_table+$400,x
        sta sym_table+$500,x
.ifdef PLATFORM_M65
        sta sym_table+$600,x
        sta sym_table+$700,x
.endif
        inx
        bne @clr
        ; Reset heap pointer to fixed base
        lda #<SYM_HEAP
        sta _st_heap
        lda #>SYM_HEAP
        sta _st_heap+1
        rts
.endproc

; ═════════════════════════════════════════════════════════
; compute_hash — hash the name at (sym_name), case-insensitive
;   Result in _st_hash. Full 8-bit range (0 is valid).
;   Clobbers A, Y.
; ═════════════════════════════════════════════════════════
.proc compute_hash
        lda #0
        sta _st_hash
        tay
@loop:  lda (sym_name),y
        beq @done
        jsr fold_char
        clc
        adc _st_hash            ; char + h
        asl _st_hash
        asl _st_hash            ; h × 4
        clc
        adc _st_hash
        sta _st_hash            ; h × 5 + char
        iny
        bne @loop
@done:  rts                     ; hash 0 is valid — no forcing
.endproc

; ═════════════════════════════════════════════════════════
; fold_char — fold a shifted letter ($C1-$DA) to the unshifted one ($41-$5A)
;   Input/output: A. Preserves Y.
; ═════════════════════════════════════════════════════════
.proc fold_char
        cmp #$C1
        bcc @done
        cmp #$DB
        bcs @done
        and #$7F
@done:  rts
.endproc

; ═════════════════════════════════════════════════════════
; entry_ptr — compute pointer to sym_table[_st_idx]
;   Sets _st_ptr. Clobbers A.
; ═════════════════════════════════════════════════════════
.proc entry_ptr
.ifdef PLATFORM_M65
        lda #0                  ; x8: three shifts into the high byte
        sta _st_ptr+1
        lda _st_idx
        asl
        rol _st_ptr+1
        asl
        rol _st_ptr+1
        asl
        rol _st_ptr+1           ; C=0: bits 7-5 of _st_idx went in
        sta _st_ptr             ; + sym_table base (lo base = $00)
        lda _st_ptr+1
        adc #>sym_table
        sta _st_ptr+1
        rts
.else
        lda _st_idx
        asl                     ; A = lo(×2)
        tax                     ; X = lo(×2)
        lda #0
        rol                     ; A = hi(×2)
        sta _st_ptr+1
        txa                     ; A = lo(×2)
        asl                     ; A = lo(×4), C = carry
        sta _st_nptr
        lda _st_ptr+1           ; A = hi(×2)
        rol                     ; A = hi(×4)
        sta _st_nptr+1
        ; ×6 = ×2 + ×4 + sym_table base (lo base = $00)
        clc
        txa                     ; A = lo(×2)
        adc _st_nptr            ; A = lo(×6)
        sta _st_ptr
        lda _st_ptr+1           ; A = hi(×2)
        adc _st_nptr+1          ; + hi(×4) + carry
        adc #>sym_table         ; + base hi
        sta _st_ptr+1
        rts
.endif
.endproc

; ═════════════════════════════════════════════════════════
; is_empty — check if current entry is empty
;   Returns Z=1 if name_ptr == $0000 (empty slot).
;   Clobbers A, Y.
; ═════════════════════════════════════════════════════════
.proc is_empty
        ldy #3
        lda (_st_ptr),y
        iny
        ora (_st_ptr),y
        rts                     ; Z=1 if both bytes zero
.endproc

; ═════════════════════════════════════════════════════════
; names_equal — compare (sym_name) with entry's name_ptr
;   Case-insensitive: the stored name is folded, (sym_name) is folded
;   here.  Returns Z=1 if equal.
;   Clobbers A, X, Y, _st_nptr.
; ═════════════════════════════════════════════════════════
.proc names_equal
        ldy #3
        lda (_st_ptr),y
        sta _st_nptr
        iny
        lda (_st_ptr),y
        sta _st_nptr+1
        ldy #0
@loop:  lda (sym_name),y
        jsr fold_char
        cmp (_st_nptr),y
        bne @rts                ; Z=0: differ
        tax
        beq @rts                ; Z=1: both ended
        iny
        bne @loop               ; (256 equal bytes: Z=1, equal)
@rts:   rts
.endproc

; ═════════════════════════════════════════════════════════
; heap_copy_name — copy string at (sym_name) into heap, folded
;   Measures the name first: if name + NUL would end past
;   SYM_HEAP_END, returns C=1 having written nothing and left
;   _st_heap unchanged.  Otherwise copies it, returns its heap
;   address in _st_nptr, advances _st_heap past the NUL, C=0.
;   Heap is under KERNAL — caller must have it banked out.
;   Clobbers A, X, Y.
; ═════════════════════════════════════════════════════════
.assert <SYM_HEAP_END <> $FF, error, "heap_copy_name bound compare"
.proc heap_copy_name
        ldy #0
@len:   lda (sym_name),y
        beq @fit
        iny
        bne @len
@fit:   ; new end = _st_heap + Y + 1 (exclusive) must be <= SYM_HEAP_END
        tya
        sec                     ; +1 for the NUL byte
        adc _st_heap
        tax                     ; X = new end lo
        lda _st_heap+1
        adc #0                  ; A = new end hi
        cmp #>SYM_HEAP_END
        bcc @ok                 ; hi < limit → fits
        bne @overflow           ; hi > limit → refuse
        cpx #<SYM_HEAP_END+1
        bcs @overflow           ; lo > limit lo → refuse
@ok:    pha                     ; new end hi
        lda _st_heap
        sta _st_nptr            ; name address = old heap top
        lda _st_heap+1
        sta _st_nptr+1
        stx _st_heap
        pla
        sta _st_heap+1
        ldy #0
@copy:  lda (sym_name),y
        jsr fold_char
        sta (_st_nptr),y
        tax
        beq @done               ; copied the NUL
        iny
        bne @copy
@done:  clc
        rts
@overflow:
        sec
        rts
.endproc

; ═════════════════════════════════════════════════════════
; sym_probe — hash (sym_name), bank the KERNAL out, probe linearly from
;   the hash's slot to the name's entry or an empty slot.
;   Out: _st_ptr = the slot; C=0 found (the name's entry);
;        C=1 Z=1 an empty slot (not found); C=1 Z=0 the table is full
;        (the probe wrapped).  Clobbers A, X, Y, _st_nptr.
;   The caller has pushed its banking (BANK_PUSH) and pops it on exit.
; ═════════════════════════════════════════════════════════
.proc sym_probe
        jsr compute_hash
        lda _st_hash
        sta _st_idx             ; SYM_MASK=$FF: no masking needed for 8-bit ZP
        jsr kernal_bank_out
@probe: jsr entry_ptr
        jsr is_empty
        beq @empty
        ldy #0                  ; occupied: the hash, then the name
        lda (_st_ptr),y
        cmp _st_hash
        bne @next
        jsr names_equal
        bne @next
        clc                     ; found
        rts
@next:  inc _st_idx             ; wraps 255→0 naturally (8-bit ZP)
        lda _st_idx
        cmp _st_hash
        bne @probe              ; haven't wrapped → keep probing
        lda #1                  ; full: C=1 (equal), Z=0
        rts
@empty: sec                     ; Z=1
        rts
.endproc

; ═════════════════════════════════════════════════════════
; sym_define
;   In:  sym_name (ptr), sym_val (16-bit; m65 32-bit), sym_wide (0/1),
;        sym_stamp (the pass stamp, stored in the scope byte)
;   Out: C=1 if table full or heap overflow; C=0: sym_fwd = 0 iff the name
;        was defined before with this sym_stamp (a duplicate: asm_src's
;        error), nonzero for a new name or an earlier pass's entry.  A
;        duplicate is stored too (update_workend redefines workend).
; ═════════════════════════════════════════════════════════
.proc sym_define
        BANK_PUSH               ; nesting guard: keep the caller's banking
                                ; (restored on every exit, never bank_in)
        jsr sym_probe
        bcs @new
        ldy #5                  ; same name: its stamp against this pass's
        lda (_st_ptr),y
        and #SYM_P0
        eor sym_stamp           ; 0: defined in this pass (a duplicate)
        bcc @fwd                ; (C=0 from the probe) always
@new:   bne @exit               ; table full (C=1)

        ; Empty slot found — copy name to heap (heap overflow: C=1)
        jsr heap_copy_name
        bcs @exit

        ; Store hash byte
        lda _st_hash
        ldy #0
        sta (_st_ptr),y

        ; Store name_ptr (from heap copy)
        lda _st_nptr
        ldy #3
        sta (_st_ptr),y
        lda _st_nptr+1          ; the heap's page: never 0 (a new name)
        iny
        sta (_st_ptr),y
@fwd:   sta sym_fwd
        lda sym_val
        ldy #1
        sta (_st_ptr),y
        lda sym_val+1
        iny
        sta (_st_ptr),y
.ifdef PLATFORM_M65
        ldy #6                  ; the upper word
        lda sym_val+2
        sta (_st_ptr),y
        iny
        lda sym_val+3
        sta (_st_ptr),y
.endif

        ; Store scope byte (bit 7 = ZP/ABS, bit 6 = pass stamp)
        lda sym_wide
        beq :+
        lda #$80
:       ora sym_stamp
        ldy #5
        sta (_st_ptr),y

        clc
@exit:  BANK_POP                ; caller's banking (C kept)
        rts
.endproc

; ═════════════════════════════════════════════════════════
; sym_lookup
;   In:  sym_name (ptr)
;   Out: sym_val (16-bit; m65 32-bit), sym_wide (0/1), sym_fwd (the
;        entry's stamp <> sym_stamp), C=0 found, C=1 not found
; ═════════════════════════════════════════════════════════
.proc sym_lookup
        BANK_PUSH               ; nesting guard (see sym_define)
        jsr sym_probe
        bcs @exit               ; not found (an empty slot, or full)

        ; Found — read value
        ldy #1
        lda (_st_ptr),y
        sta sym_val
        iny
        lda (_st_ptr),y
        sta sym_val+1
.ifdef PLATFORM_M65
        ldy #6                  ; the upper word
        lda (_st_ptr),y
        sta sym_val+2
        iny
        lda (_st_ptr),y
        sta sym_val+3
.endif

        ; Read scope → sym_fwd (stamp differs), sym_wide (bit 7 → 0 or 1)
        ldy #5
        lda (_st_ptr),y
        and #SYM_P0
        eor sym_stamp
        sta sym_fwd
        lda (_st_ptr),y
        asl
        lda #0
        rol
        sta sym_wide

        clc
@exit:  BANK_POP                ; caller's banking (C kept)
        rts
.endproc
