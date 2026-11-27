; disk.s — CBM file I/O via direct KERNAL calls
; Owner: doc/modules/disk.md
;
; KERNAL SETLFS/SETNAM/OPEN/CLOSE/CHKIN/CHKOUT/CHRIN/CHROUT/
; LOAD/CLRCHN/READST.  SAVE is not used: PRG save writes the
; header and payload through CHROUT.

        .include "platform.inc"
        .macpack longbranch
        .include "log.inc"
.include "macros.inc"

        .export floppy_read_status, fl_buf
        .export list_directory, disk_abort
        .export disk_load_prg, disk_save_prg
        .export disk_load_seq, disk_save_seq
        .export disk_seq_bytes, disk_seq_lines

        .import puts_imm, log_open, log_close   ; log.s
        .import io_putc, io_putdec
        .import io_getc, io_kbhit
        .import newline
        .importzp cur_device                    ; zp.s
        .importzp disk_ptr
        .import str_dname, str_dir_brk, str_dir_l, str_semi_sp, str_blk_suf
        .import str_free_suf

CH_STOP = 3

; ── ZP temporaries ──────────────────────────────────────
        .importzp _io_tmp, _io_scr      ; shared with cse_io (zp.s)

; ── BSS ──────────────────────────────────────────────────
        .segment "BSS"
; callback first, on an even address: `jmp (callback)` must not read
; its vector across a page, which the NMOS CPUs take from the page's
; own start ($xxFF, $xx00)
        .align 2
callback:        .res 2     ; function pointer for SEQ I/O
disk_seq_bytes: .res 2
disk_seq_lines: .res 2
fl_buf:          .res 32
open_buf:        .res 28    ; filename build buffer
eof_flag:        .res 1     ; READST EOF flag for SEQ read loop

        .segment "CODE"

; ═════════════════════════════════════════════════════════
; _disk_open_name — the CBM open string in open_buf, from the name at
; disk_ptr, then opened on LFN 2 / SA 2 (falls into _disk_open_buf).
;   In:  A = mode ('r'/'w'), X = type ('s' or 'p'); disk_ptr = the
;        NUL-terminated name (CSE's view).
;   Write mode prepends "@:" (save-with-replace).  Appends
;   ",<type>,<mode>" — only ",<mode>" if the name already ends with
;   ",s" / ",p", nothing if it ends with ",r" / ",w".  NUL-terminated.
;   Out, Clobbers: as _disk_open_buf.
; ═════════════════════════════════════════════════════════
.proc _disk_open_name
        sta @mode
        stx @type
        ldx #0
        cmp #'w'
        bne @copy
        lda #'@'
        sta open_buf
        lda #':'
        sta open_buf+1
        ldx #2
@copy:  ldy #0
@cp:    lda (disk_ptr),y
        beq @suffix
        sta open_buf,x
        inx
        iny
        bne @cp

@suffix:
        ; What the name already ends with:
        ;   ,s or ,p → append ,<mode> (type already set)
        ;   ,r or ,w → already complete, done
        ;   other → append ,<type>,<mode>
        cpx #2
        bcc @add_full
        lda open_buf-2,x        ; the comma candidate
        cmp #','
        bne @add_full           ; no comma → full suffix needed
        lda open_buf-1,x        ; the last char
        cmp #'r'
        beq @done
        cmp #'w'
        beq @done
        cmp #'s'
        beq @add_mode
        cmp #'p'
        beq @add_mode

@add_full:                      ; ,<type> — then ,<mode> below
        lda #','
        sta open_buf,x
        inx
        lda @type
        sta open_buf,x
        inx
@add_mode:
        lda #','
        sta open_buf,x
        inx
        lda @mode
        sta open_buf,x
        inx

@done:  lda #0
        sta open_buf,x          ; NUL terminate (for debug)
        txa                     ; A = total length
        ; fall through to _disk_open_buf

        .segment "BSS"      ; CODE stays read-only
@mode:  .res 1
@type:  .res 1
        .segment "CODE"
.endproc

; ═════════════════════════════════════════════════════════
; _disk_open_buf — SETNAM(open_buf) + SETLFS(2,cur_device,2) + OPEN.
; The SEQ load / save and the PRG save open the file built in open_buf
; on LFN 2 / SA 2 (through _disk_open_name).
;   In:  A = name length.
;   Out: C = 0: open; the transfer counters cleared (disk_seq_bytes
;        0, disk_seq_lines 1: N CRs are N + 1 lines).
;        C = 1 on OPEN error; LFN 2 is then closed again — the
;        KERNAL keeps the file-table entry when the device fails
;        (device not present), so a later OPEN 2 would be refused.
; Clobbers: A, X, Y.
; ═════════════════════════════════════════════════════════
.proc _disk_open_buf
        ldx #<open_buf
        ldy #>open_buf
        KCALL SETNAM
        lda #2
        tay
        jsr _open_lfn
        bcs @fail
        lda #0
        sta disk_seq_bytes
        sta disk_seq_bytes+1
        sta disk_seq_lines+1
        lda #1
        sta disk_seq_lines
        rts                     ; C = 0
@fail:  jsr _close2
        sec
        rts
.endproc

; ═════════════════════════════════════════════════════════
; _open_lfn — SETLFS A, cur_device, Y, the banks (m65), OPEN.
;   Out: C = 1 on an OPEN error.  Clobbers A, X, Y.
; _setlfs — the same without the OPEN (the PRG LOAD).
; _close2 — CLOSE 2.  Clobbers A, X, Y.
; ═════════════════════════════════════════════════════════
_open_lfn:
        jsr _setlfs
        KJMP  OPEN
_setlfs:
        ldx cur_device
        KCALL SETLFS
        PLAT_SETBNK             ; m65: the data the user's, the name CSE's
        rts
; ═════════════════════════════════════════════════════════
; disk_abort — the end of a transfer a warm start abandons (main.s
; refresh_body: RUN/STOP+RESTORE or a kernel fault during l, s or $):
; the default channels back, CSE's files closed — 14 (status), 3
; (the c64's listing), 2 (SEQ), falling into _close2.  A CLOSE of a file not
; open does nothing.  Clobbers A, X, Y.
; ═════════════════════════════════════════════════════════
disk_abort:
        KCALL CLRCHN
        lda #14
        KCALL CLOSE
.ifdef PLATFORM_C64
        lda #DIR_LFN            ; (the m65's listing LOADs: no file)
        KCALL CLOSE
.endif
_close2:
        lda #2
        KJMP  CLOSE

; ═════════════════════════════════════════════════════════
; floppy_read_status — read drive error channel into fl_buf
; ═════════════════════════════════════════════════════════
.proc floppy_read_status
        ; Probe the drive first: OPEN with an empty name sends nothing,
        ; and CHKIN on a missing device hangs in the KERNAL's talk
        ; turnaround (TKSA waits for a talker to pull CLK).
        ; m65: no KERNAL cell is written: LISTEN starts a new operation
        ; and READSS reports it.
        lda #0
        sta fl_buf              ; empty status if no drive answers
.ifdef PLATFORM_C64
        sta ST
.endif
        lda cur_device
        KCALL LISTEN
        KCALL UNLSN
.ifdef PLATFORM_C64
        lda ST
.else
        KCALL READST
.endif
        KC_BRANCH bmi, bpl, @done       ; device not present

        ; OPEN 14,8,15,""
        lda #0
        KCALL SETNAM            ; empty filename
        lda #14                 ; lfn
        ldy #15                 ; secondary (command channel)
        jsr _open_lfn
        bcs @done

        ; CHKIN 14
        ldx #14
        KCALL CHKIN

        ; read bytes into fl_buf, the line's CR dropped
        ldy #0
@read:  KCALL READST
        bne @close              ; any status = done
        KCALL CHRIN
        cpy #30                 ; buffer limit
        bcs @close
        cmp #$0D
        beq @read
        sta fl_buf,y
        iny
        bne @read

@close:
        ; NUL-terminate
        lda #0
        sta fl_buf,y

        KCALL CLRCHN
        lda #14
        KJMP  CLOSE
@done:  rts
.endproc

; ═════════════════════════════════════════════════════════
; list_directory(device) — the directory listing
;   A = device
;
; c64: streams the listing — OPEN "$" (SA 0) on DIR_LFN, CHKIN, CHRIN
; — and prints each entry as it arrives: no buffer, so nothing of the
; user's memory is written (the workspace from $0801 and the source
; text above it stay; disk.md § list_directory).  The device is probed
; first (LISTEN / UNLSN): CHKIN on a missing one hangs in the KERNAL.
; The KERNAL's channel I/O is what MEGA65/open-roms#116 and #117 break,
; so on the Open ROMs' C64 build the listing is empty (TODO § OR1).
; m65: KERNAL LOAD into DIR_BUF (CSE's reserve 2.D000, DIR_BANK), then
; the same walk over the buffer — the user's memory untouched too.
; Both read the BASIC-style lines through @rd.
;
; Output format:
;   ; "disk name" id
;   l "filename,p"; 83 blocks
;   l "test,s"; 1 blocks
;   ; 520 blocks free.
; ═════════════════════════════════════════════════════════
.ifdef PLATFORM_C64
DIR_LFN = 3                     ; the listing's file (SEQ uses 2, status 14)
.endif
.proc list_directory
        sta @dev                ; save device number

        ; SETNAM "$"
        lda #1
        ldx #<str_dname
        ldy #>str_dname
        KCALL SETNAM

.ifdef PLATFORM_C64
        lda #0                  ; probe: CHKIN on a missing device hangs
        sta ST
        lda @dev
        KCALL LISTEN
        KCALL UNLSN
        lda ST
        jmi @err                ; device not present: nothing printed
        lda #DIR_LFN            ; SETLFS DIR_LFN,device,0 — the listing
        ldx @dev
        ldy #0
        KCALL SETLFS
        KCALL OPEN
        jcs @close
        ldx #DIR_LFN
        KCALL CHKIN
        jcs @close
        lda #0
        sta @eof
        jsr @rd                 ; the load address: skipped
        jsr @rd
        jcs @done
.else
        ; SETLFS 0,device,0  (SA=0 → load to given address)
        lda #0
        ldx @dev
        ldy #0
        KCALL SETLFS

        ; LOAD the directory to DIR_BUF, CSE's reserve 2.D000
        PLAT_SETBNK DIR_BANK
        lda #0                  ; 0 = LOAD (not VERIFY)
        ldx #<DIR_BUF
        ldy #>DIR_BUF
        KCALL LOAD
        jcs @err                ; carry set = error

        ; X/Y = end address after LOAD; save as limit
        stx @end_lo
        sty @end_hi

        ; disk_ptr = the read pointer into the loaded data (DIR_BUF)
        ; (disk_ptr is free here: list_directory takes no filename)
        lda #<DIR_BUF
        sta disk_ptr
        lda #>DIR_BUF
        sta disk_ptr+1
        FAR_BANK disk_ptr, DIR_BANK
.endif

        lda #0
        sta @is_first           ; first entry = header

@entry:
        ; A line: the link (0: the end), the block count, the text
        jsr @rd
        jcs @done
        sta @blocks             ; (the link's low byte, for the test)
        jsr @rd
        jcs @done
        ora @blocks
        jeq @done               ; link = 0: no more lines
        jsr @rd
        jcs @done
        sta @blocks
        jsr @rd
        jcs @done
        sta @blocks+1

        ; Read line text into fl_buf (terminated by $00), at most 30
        lda #0
        sta @textlen
@rdtxt: jsr @rd
        jcs @done
        beq @got_line           ; $00 = line end
        ldy @textlen
        cpy #30
        bcs @skip_char          ; truncate: skip but keep reading
        sta fl_buf,y
        iny
        sty @textlen
@skip_char:
        jmp @rdtxt
@got_line:
        ldy @textlen
        lda #0
        sta fl_buf,y            ; NUL-terminate

        ; ── Header (first entry) ──────────────────────────────
        lda @is_first
        bne @not_header
        inc @is_first

        ; A log info line: "; " (log_open), then everything from the first
        ; " on inverted.  Filter $12/$92 control chars, convert $A0→$20
        ; (shifted space).
        ldy #LOG_INFO
        jsr log_open

        ; Scan to first " in fl_buf
        ldx #0
@hdr_skip_pre:
        lda fl_buf,x
        beq @hdr_done
        cmp #'"'
        beq @hdr_inv
        inx
        bne @hdr_skip_pre

        ; Print from first " to end of text, all inverted
@hdr_inv:
        lda fl_buf,x
        beq @hdr_done
        cmp #$12                ; RVS ON — skip
        beq @hdr_next
        cmp #$92                ; RVS OFF — skip
        beq @hdr_next
        cmp #$A0                ; shifted space → regular space
        bne :+
        lda #' '
:       jsr @putc_inv
@hdr_next:
        inx
        bne @hdr_inv

@hdr_done:
        jsr log_close
        jmp @check_stop

        ; ── File entry or blocks-free ─────────────────────────
@not_header:
        ; Scan for opening quote to distinguish file from "blocks free"
        ldy #0
@find_q:
        lda fl_buf,y
        beq @no_quote
        cmp #'"'
        beq @found_q
        iny
        bne @find_q

@no_quote:
        ; "; N blocks free." — always the last entry, a log info line
        ldy #LOG_INFO
        jsr log_open
        jsr @blocks_num
        puts str_free_suf       ; " free"
        lda #'.'
        jsr io_putc
        jsr log_close
        jmp @done

        ; ── File entry: l "name,t"  ; NNN ─────────────────────
@found_q:
        ; Y = opening quote position. Find closing quote, trim spaces.
        iny                     ; skip opening quote
        sty @fn_start
@scan_q:
        lda fl_buf,y
        beq @fn_found_end
        cmp #'"'
        beq @fn_found_end
        iny
        bne @scan_q
@fn_found_end:
        sty @fn_close

        ; Trim trailing spaces from filename
        dey
@trim:  cpy @fn_start
        bcc @trim_done
        lda fl_buf,y
        cmp #' '
        bne @trim_done
        dey
        bne @trim
@trim_done:
        iny
        sty @fn_trimmed_end

        ; Output: l "filename
        puts str_dir_l          ; "l "
        lda #'"'
        jsr io_putc

        ldx @fn_start
@fname: cpx @fn_trimmed_end
        bcs @fname_done
        lda fl_buf,x
        jsr @putc_x
        inx
        bne @fname
@fname_done:

        ; Find type after closing quote
        ldy @fn_close
        lda fl_buf,y
        beq @close_q
        iny
@skip_spc:
        lda fl_buf,y
        beq @close_q
        cmp #' '
        bne @got_type
        iny
        bne @skip_spc

@got_type:
        ; A = first char of type (PETSCII)
        pha
        lda #','
        jsr io_putc
        pla
        jsr io_putc

@close_q:
        lda #'"'
        jsr io_putc

        jsr @blocks_out         ; "; N blocks"
        jsr log_close

@check_stop:
        jsr io_kbhit            ; A = keys waiting (Z is ldx #0's)
        tay
        jeq @entry
.ifdef PLATFORM_C64
        KCALL CLRCHN            ; GETIN reads the keyboard again
.endif
        jsr io_getc
        cmp #CH_STOP
        beq @user_stop
.ifdef PLATFORM_C64
        ldx #DIR_LFN            ; any other key is dropped: on with the
        KCALL CHKIN             ; listing (the drive resumes on TALK)
.endif
        jmp @entry
@user_stop:

        puts str_dir_brk
        jsr newline

@done:
.ifdef PLATFORM_C64
        KCALL CLRCHN
@close: lda #DIR_LFN            ; no file left open (an OPEN or CHKIN
        KCALL CLOSE             ; error too: the KERNAL keeps the entry)
.endif
@err:
        rts

; Helper: A := the listing's next byte (Z from it), C=0; C=1 at its
; end (or a read error).  Clobbers X, Y.
.ifdef PLATFORM_C64
@rd:    lda @eof                ; the last byte came with EOI (or an
        bne @rd_end             ; error): the end
        KCALL CHRIN
        pha
        KCALL READST
        sta @eof
        and #$BF                ; an error bit (not EOI): no byte
        bne @rd_err
        pla
        clc
        rts
@rd_err:
        pla
@rd_end:
        sec
        rts
.else
@rd:    lda disk_ptr+1          ; the end of the loaded data?
        cmp @end_hi
        bcc @rd_ok
        bne @rd_end
        lda disk_ptr
        cmp @end_lo
        bcs @rd_end
@rd_ok: ldy #0
        FAR_LDA disk_ptr
        pha
        inc disk_ptr
        bne :+
        inc disk_ptr+1
:       pla
        clc
        rts
@rd_end:
        sec
        rts
.endif

; Helper: print char in A inverted: io_putc, then bit 7 set on the
; cell it wrote — io_putc leaves _io_scr on the row and Y = IO_CX.
; Both helpers keep X.
@putc_inv:
        jsr @putc_x
        dey
        FAR_LDA _io_scr
        ora #$80
        FAR_STA _io_scr
        rts

@putc_x:
        stx @fn_tmp
        jsr io_putc
        ldx @fn_tmp
        rts

; Helper: "; N blocks", N = @blocks.
@blocks_out:
        puts str_semi_sp
@blocks_num:
        lda @blocks
        ldx @blocks+1
        jsr io_putdec
        puts str_blk_suf
        rts

        .segment "BSS"          ; CODE stays read-only
@is_first:       .res 1
@blocks:         .res 2
@textlen:        .res 1
.ifdef PLATFORM_C64
@eof:            .res 1         ; READST after the last CHRIN
.else
@end_lo:         .res 1
@end_hi:         .res 1
.endif
@dev:            .res 1
@fn_start:       .res 1
@fn_close:       .res 1
@fn_trimmed_end: .res 1
@fn_tmp:         .res 1
        .segment "CODE"

.endproc

; ═════════════════════════════════════════════════════════
; disk_load_prg
;   A/X = addr (0: the file's own header address), disk_ptr = name
;   Returns end address in A/X (0 on error), _io_tmp = start address
;
;   With addr = 0 the header is read first (OPEN 2 + two CHRINs on
;   the same name), so the start is known; then KERNAL LOAD with
;   SA=0 puts the file there.  A file with no byte after its header
;   is an error (LOAD would wait for data forever).
; ═════════════════════════════════════════════════════════
.proc disk_load_prg
        sta _io_tmp             ; save addr lo
        stx _io_tmp+1           ; save addr hi

        ; SETNAM disk_ptr's name (kept for both the header OPEN and
        ; the LOAD)
        ldy #0
@len:   lda (disk_ptr),y
        beq :+
        iny
        bne @len
:       tya                     ; A = length
        ldx disk_ptr
        ldy disk_ptr+1
        KCALL SETNAM

        lda _io_tmp
        ora _io_tmp+1
        KC_BRANCH bne, beq, @set_lfs
        ; No address: read the header.  OPEN 2,dev,2,name
        lda #2
        tay
        jsr _open_lfn
        bcs @hdr_close          ; device not present
        ldx #2
        KCALL CHKIN
        KCALL CHRIN
        sta _io_tmp
        KCALL CHRIN
        sta _io_tmp+1
        KCALL READST            ; 0 = more data follows
        pha
        KCALL CLRCHN
        pla                     ; Z from READST
        clc
@hdr_close:
        php                     ; Z=0 / C=1: no usable header
        jsr _close2
        plp
        bcs @error
        bne @error

@set_lfs:
        ; SETLFS 1,dev,0 — load to the X/Y address
        lda #1
        ldy #0
        jsr _setlfs
        lda #0                  ; 0 = LOAD (not VERIFY)
        ldx _io_tmp             ; dest lo
        ldy _io_tmp+1           ; dest hi
        KCALL LOAD
        bcc @ok
@error: ldx #0                  ; error: end = 0
        ldy #0
@ok:    ; X/Y = end address (0 on error)
        txa
        pha
        tya
        pha
        lda #1
        KCALL CLOSE
        jsr floppy_read_status  ; the drive's word into fl_buf
        pla
        tax                     ; end hi
        pla                     ; end lo
        rts
.endproc

; ═════════════════════════════════════════════════════════
; _seq_open — the SEQ entries' start: the callback (A/X) saved, then
; "<name>,s,<mode>" opened on LFN 2 (_disk_open_name).
;   In:  A/X = callback, Y = mode ('r'/'w').  Out: C = 1 on an OPEN
;        error (LFN 2 closed again).  Clobbers A, X, Y.
; _callback — call it with A as its argument.
; _seq_count — count the byte in A: disk_seq_bytes + 1, and
;        disk_seq_lines + 1 for a CR.  Keeps A, X, Y.
; ═════════════════════════════════════════════════════════
_seq_open:
        sta callback
        stx callback+1
        tya
        ldx #'s'
        jmp _disk_open_name

_callback:
        jmp (callback)

_seq_count:
        inc disk_seq_bytes
        bne :+
        inc disk_seq_bytes+1
:       cmp #$0D
        bne @r
        inc disk_seq_lines
        bne @r
        inc disk_seq_lines+1
@r:     rts

; ═════════════════════════════════════════════════════════
; disk_load_seq(name, insert_fn)
;   A/X = insert_fn, disk_ptr = name (ZP, set by caller)
;   Returns A = 0 on success, A = 1 on error or empty file; X = 0
; ═════════════════════════════════════════════════════════
.proc disk_load_seq
        ; Open "<name>,s,r" on LFN 2/SA 2; the counters cleared.
        ldy #'r'
        jsr _seq_open
        KC_BRANCH bcs, bcc, _disk_fail  ; (_disk_open_buf closed LFN 2)

        ; CHKIN 2 — no drive error check here; opening channel 15
        ; between OPEN and CHKIN disrupts the serial bus channel.
        ; Errors are caught by READST during the read loop.
        ldx #2
        KCALL CHKIN

@read:
        KCALL CHRIN
        pha                     ; save byte

        ; Check KERNAL status IMMEDIATELY after CHRIN,
        ; before the callback (which may clobber $90).
        KCALL READST
        sta eof_flag            ; save full READST

        ; Call callback(byte), then count it
        pla                     ; byte → A
        pha                     ; keep byte on stack for the count
        jsr _callback
        pla
        jsr _seq_count

        ; EOF check (bit 6)
        lda eof_flag
        and #$40
        beq @read

        jsr _close2_status      ; the drive's word into fl_buf

        ; Check for read errors (timeout/device not present).
        ; For non-existent files the drive returns a garbage byte
        ; with READST error bits set — catch that here.
        lda eof_flag
        and #$83                ; bits 0,1,7 = error indicators
        bne _fail_ret

        ; Check if anything was read: an empty file is an error
        lda disk_seq_bytes
        ora disk_seq_bytes+1
        beq _fail_ret

        lda #0                  ; success
        tax
        rts
.endproc

; ═════════════════════════════════════════════════════════
; _close2_status — end of a transfer on LFN 2: CLRCHN, CLOSE 2,
; then the drive's status into fl_buf (the drive may refuse a file
; it accepted at OPEN: write protect, disk full).
;   Out: A = 0, Z = 1 if the status code is 0x (no error);
;        else A = 1, Z = 0.  X = 0.  fl_buf = the status.
; _disk_fail — a failed OPEN's end: the status into fl_buf, A = 1,
; Z = 0, X = 0.  _fail_ret — just the return values.
; ═════════════════════════════════════════════════════════
_close2_status:
        KCALL CLRCHN
        jsr _close2
        jsr floppy_read_status
        ldx #0
        lda fl_buf
        eor #'0'                ; "0x,..." → 0
        bne _fail_ret
        rts
_disk_fail:
        jsr floppy_read_status
_fail_ret:
        ldx #0
        lda #1
        rts

; ═════════════════════════════════════════════════════════
; disk_save_seq(name, read_fn)
;   A/X = read_fn, disk_ptr = name (ZP, set by caller)
;   read_fn returns byte in A with X = 0, or X = $FF for EOF
;   Returns A = 0 on success, A = 1 if the OPEN failed or the drive
;   refused the file; X = 0
; ═════════════════════════════════════════════════════════
.proc disk_save_seq
        ; Open "@:<name>,s,w" on LFN 2/SA 2; the counters cleared.
        ldy #'w'
        jsr _seq_open
        bcs _disk_fail          ; (_disk_open_buf closed LFN 2)

        ; CHKOUT 2
        ldx #2
        KCALL CHKOUT

@write:
        ; Call read_fn — returns int: 0-255 = byte (A=lo, X=0),
        ; -1 = EOF (A=$FF, X=$FF).  Check X for hi byte.
        jsr _callback
        cpx #$FF
        beq _close2_status      ; EOF: A = 0 unless the drive refused

        pha                     ; save byte for the count
        KCALL CHROUT            ; write it
        pla
        jsr _seq_count
        jmp @write
.endproc

; ═════════════════════════════════════════════════════════
; disk_save_prg
;   A/X = size
;   disk_ptr = filename ptr (ZP, set by caller)
;   _io_tmp  = start address (ZP, set by caller)
;   Returns A=0 on success, A=1 on error
;
;   Uses OPEN+CHKOUT+CHROUT+CLOSE like disk_save_seq, with a
;   ",p,w" suffix so DOS creates a PRG file.  Prepends "@:" for
;   save-with-replace.  Writes the 2-byte load address header
;   (little-endian) manually, then the payload.
; ═════════════════════════════════════════════════════════
.proc disk_save_prg
        sta @size_lo
        stx @size_hi

        ; Open "@:<name>,p,w" on LFN 2/SA 2
        lda #'w'
        ldx #'p'
        jsr _disk_open_name
        bcs _disk_fail          ; (_disk_open_buf closed LFN 2): fl_buf = status

        ldx #2
        KCALL CHKOUT

        ; Write 2-byte load address header
        lda _io_tmp
        KCALL CHROUT
        lda _io_tmp+1
        KCALL CHROUT

        ; Write payload: size bytes from _io_tmp (a user address)
        FAR_USER _io_tmp
        ldy #0
        beq @test               ; always
@lp:    FAR_LDA _io_tmp
        KCALL CHROUT
        ; advance _io_tmp
        inc _io_tmp
        bne :+
        inc _io_tmp+1
:       ; decrement size
        lda @size_lo
        bne :+
        dec @size_hi
:       dec @size_lo
@test:  lda @size_lo
        ora @size_hi
        bne @lp
        jmp _close2_status      ; A = 0 unless the drive refused


        .segment "BSS"      ; CODE stays read-only
@size_lo: .res 1
@size_hi: .res 1
        .segment "CODE"
.endproc
