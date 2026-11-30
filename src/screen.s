; screen.s — Screen management (scroll, newline, cursor, color)
; Owner: doc/modules/screen.md
;
; Requires $CC=1 (KERNAL cursor disabled).

        .include "platform.inc"
        .export restore_colors, reset_screen
        .export scroll_up, newline
        .export cursor_show, cursor_hide
        .export theme_border, theme_bg, theme_fg
        .export theme_init
.ifdef PLATFORM_M65
        .export hl_user, theme_defaults
.endif
        .export vic_reset
        .export kernal_screen_reset
        .export cursor_row
.ifdef PLATFORM_M65
        .export screen_mode_set, screen_save, screen_restore, set_charset
        .export screen_stash, screen_unstash
        .export colour_fill, hl_pal, row_copy, strip_copy, theme_apply
        .importzp io_colour             ; zp.s (cse_io.md § Colour on m65)
        .import io_geometry, io_kbd_flush, _io_row_x
        .importzp _io_col
.endif
        .import io_sync
        .import scr_lo, scr_hi
        .import _io_scr_setup
        .importzp _io_scr

.ifdef PLATFORM_C64
        .importzp scr_src
; ── ZP pointers (CSE's own ZP — never the user's $80–$FF) ─
; c64 scroll_up's.  dst_ptr reuses cse_io's _io_scr: it is transient
; (every reader re-derives it via _io_scr_setup right before use), and
; scroll_up's only caller, newline, moves the cursor anyway.
src_ptr = scr_src       ; zp.s
dst_ptr = _io_scr       ; zp.s, cse_io
.endif


; ── Screen geometry ──────────────────────────────────────
.ifdef PLATFORM_C64                     ; m65: the geometry is run-time state
SCR_W     = SCREEN_WIDTH
SCR_H     = SCREEN_HEIGHT
.endif

; ── Theme (BSS — defaults applied by theme_init at startup) ─
; Build-time selection: -DTHEME_BOR=x -DTHEME_BG=x -DTHEME_FG=x
; where x is a C64 color index 0-F.  The Makefile always passes them
; (default THEME=CLOUDY, fc1; m65 CONCRETE, fbf); the fallback below (RADIOACTIVITY,
; cb5) applies only to a build without the flags.
;
; BSS (not RODATA) because the `C BFS` REPL command rewrites
; these at runtime — on the planned CRT target RODATA lives in
; ROM.
.ifndef THEME_BOR
  THEME_BOR = 12
.endif
.ifndef THEME_BG
  THEME_BG = 11
.endif
.ifndef THEME_FG
  THEME_FG = 5
.endif

        .segment "BSS"
theme_border: .res 1
theme_bg:     .res 1
theme_fg:     .res 1
.ifdef PLATFORM_M65
hl_user:      .res 9            ; m65: classes 1-9 as C set them, a palette
                                ;   index 0-31, $FF = by the rules (screen.md
                                ;   § The highlighting palette); after the
                                ;   theme, C's and theme_init's twelve bytes
.endif

.ifdef PLATFORM_M65
; The display's DMA job (F018B with both megabytes): one at a time — a
; fill or a copy of the screen or of the colour RAM.
scr_job:
sj_opt:   .res 6                ; DMA_OPT_F018B, DMA_OPT_SRC_MB, MB,
                                ;   DMA_OPT_DST_MB, MB, end
sj_cmd:   .res 1
sj_count: .res 2
sj_src:   .res 3                ; a fill's byte in sj_src
sj_dst:   .res 3
sj_sub:   .res 1
sj_mod:   .res 2
sj_tmp:   .res 1                ; vic_reset's table offset, the saves'
                                ;   colour-buffer page, the palette's
                                ;   background bit
hl_pal:   .res 10               ; a colour per highlighting class (§ The
                                ;   highlighting palette); 0 the default

        .segment "RODATA"
; the highlighting palette (screen.md § The highlighting palette): per
; class its accent (colours 16-31 as bold + (the colour - 16); never 0),
; and the backgrounds it is taken on, a bit each: the RGB rule applied
; ahead of time (test_m65_theme.py checks them against the generator's
; colours()).  0: the foreground.
HL_CLASSES = 10
HL_BOLD    = $40
hl_colour: .byte 0, 14, HL_BOLD | 8, HL_BOLD | 2, HL_BOLD | 4, 0, 14
           .byte 10, HL_BOLD | 2, 0
                                ; labels 14, 24 turquoise, 18 amber, 20 lime,
                                ;   comments 0 (a grey chosen at run time), symbols 14 (light
                                ;   blue); the log's ;? 10, ;! 18, ; the grey (log.md)
hl_reads:  .byte $00, $FF, $F7, $7F, $FF, $00, $FF, $FF, $7F, $00   ; bg 0-7
           .byte $00, $3F, $FF, $FE, $FF, $00, $3F, $FB, $FE, $00   ; bg 8-15
           .byte $00, $FF, $7F, $F3, $EF, $00, $FF, $FF, $F3, $00   ; bg 16-23
           .byte $00, $FF, $FC, $FF, $FF, $00, $FF, $7F, $FF, $00   ; bg 24-31
hl_grp:    .byte HL_CLASSES - 1, 2 * HL_CLASSES - 1      ; each group's last
           .byte 3 * HL_CLASSES - 1, 4 * HL_CLASSES - 1  ;   hl_reads index
; the comments' and info lines' grey (classes 5, 9): a foreground at
; least as bright as the background tries 15, 12, 11 (from 0), a darker
; one 11, 12, 15 (from 2); the first that is not the foreground and does
; not clash with the background.  hl_luma: each colour's brightness, 0-32
; (Rec. 601 of the MEGA65 palette's RGB)
hl_greys:  .byte 15, 12, 11, 12, 15
hl_luma:   .byte 0, 32, 10, 22, 13, 19, 4, 28, 17, 11, 20, 11, 17, 27, 21, 23
           .byte 9, 16, 23, 26, 23, 23, 18, 21, 19, 15, 7, 3, 8, 11, 12, 15
; theme colour index -> the PETSCII code BSOUT takes for it
pet_colour:
        .byte $90, $05, $1C, $9F, $9C, $1E, $1F, $9E
        .byte $81, $95, $96, $97, $98, $99, $9A, $9B
; vic_reset: the VIC-IV register set the KERNAL leaves for each text
; mode (recorded on 920413 and 920421: m65_editor.json, vic_modes —
; test_m65_display.py holds this table to it), but 80 x 50's $D05B: the
; hardware's $00 (a text row $D05B + 1 raster lines a character line;
; xemu records 1 and ignores it, a real MEGA65 shows 25 of 50 rows).  Written last to first:
; $D05D (HOTREG on, so a program's HOTREG off cannot stop the
; re-derivation), then the hot registers ($D011 $D016 $D018 $D031, which
; re-derive the rest), then the derived ones, among them $D070 (CSE's
; text in palette bank 3; banks 0-2 are black after a boot) and, last,
; the character pointer $D068-$D06A (the re-derivation takes the VIC bank
; from $DD00, which a program may have moved).  $D054 is not in the table:
; vic_reset writes it after, read-modify-write (the user's SMTH, PALEMU kept).
vic_regs:
        .byte $68, $69, $6A, $70, $1A, $58, $59, $5A, $5B, $5C, $5E
        .byte $60, $61, $62, $63, $64, $65, $7B
        .byte $11, $16, $18, $31, $5D
VIC_SET = * - vic_regs
vic_sets:                       ; 80 x 25, 80 x 50, 40 x 25
        .byte $00, $18, $00, $FF, $E1, $50, $00, $78, $01, $50, $50
        .byte $00, $08, $00, $00, $00, $00, $18
        .byte $1B, $C9, $24, $E0, $C0
        .byte $00, $18, $00, $FF, $E1, $50, $00, $78, $00, $50, $50
        .byte $00, $08, $04, $00, $00, $00, $31     ; $D05B $00: the hardware's
        .byte $1B, $C9, $24, $E8, $C0
        .byte $00, $18, $00, $FF, $E1, $28, $00, $78, $01, $50, $28
        .byte $00, $08, $00, $00, $00, $00, $18
        .byte $1B, $C8, $24, $60, $C0
.endif

        .segment "RODATA"
; the theme CSE starts with (§ Theme System): border, background,
; foreground; m65: then hl_user's nine ($FF: by the rules) — the loader
; overwrites them from the boot stub's POKEs (loader.md) — and the DMA
; job's constant options (sj_opt: the F018B format, the option codes of
; both megabytes; scr_dma writes the megabytes)
theme_defaults:
        .byte THEME_BOR, THEME_BG, THEME_FG
.ifdef PLATFORM_M65
        .res 9, $FF
        .byte DMA_OPT_F018B, DMA_OPT_SRC_MB, 0, DMA_OPT_DST_MB
.endif
THEME_LEN = * - theme_defaults

        .segment "CODE"

; ═════════════════════════════════════════════════════════
; theme_init — apply build-time theme defaults to BSS
; Called from main.s cold init and hw_reinit_body (cse_recover),
; before restore_colors.  Clobbers A, X.
; ═════════════════════════════════════════════════════════
.proc theme_init
        ldx #THEME_LEN - 1      ; the theme (m65: then hl_user, sj_opt, in a row)
@c:     lda theme_defaults,x
        sta theme_border,x
        dex
        bpl @c
        rts
.endproc
        .assert theme_bg = theme_border + 1 && theme_fg = theme_border + 2, error, "the theme bytes in a row"
.ifdef PLATFORM_M65
        .assert hl_user = theme_border + 3, error, "the twelve theme bytes in a row"
        .assert sj_opt = theme_border + 12, error, "theme_init: sj_opt after hl_user"
.endif

.ifdef PLATFORM_M65
; ── theme_apply — the theme without the colour RAM's fill (screen.md): the
; border, the background, the KERNAL's text colour, hl_pal, io_colour (m65).
.proc theme_apply
        lda theme_border
        sta VIC_BRD
        lda theme_bg
        sta VIC_BG
        lda theme_fg
        and #$0F                ; the KERNAL's text colour: a colour code
        tax                     ;   through BSOUT (A1) — sixteen: 16-31 by
        lda pet_colour,x        ;   their low four bits
        KCALL CHROUT
        ; the highlighting palette: each class its accent where the
        ; background's bit is set in hl_reads, else the foreground.  The
        ; rule knows the default palette's 32 colours: a background above
        ; 31 is judged as its low five bits' (screen.md)
        lda theme_bg
        and #$1F
        pha                     ; (the greys', below)
        tax
        lsr
        lsr
        lsr
        tay
        lda hl_grp,y            ; its group's last hl_reads index
        tay
        txa
        and #7
        tax
        sec                     ; 1 << (the background & 7)
        lda #0
@bit:   rol
        dex
        bpl @bit
        sta sj_tmp              ; the background's bit
        ldx #HL_CLASSES - 1
@cls:   lda hl_reads,y
        and sj_tmp
        beq @fg
        lda hl_colour,x
        bne @set                ; always (an accent is never 0)
@fg:    lda theme_fg
        cmp #16
        bcc @set
        eor #$10 | HL_BOLD      ; 16-31: bold + (the colour - 16)
@set:   sta hl_pal,x
        dey
        dex
        bpl @cls
        pla                     ; the comments' and info lines' grey
        sta sj_tmp              ; the background & 31
        tax                     ; (X: it, through the loop)
        ldy theme_fg
        lda hl_luma,y
        ldy #0                  ; at least as bright: 15, 12, 11
        cmp hl_luma,x
        bcs @gr
        ldy #2                  ; darker: 11, 12, 15
@gr:    lda hl_greys,y
        cmp theme_fg
        beq @gnext              ; the foreground itself
        cmp sj_tmp
        beq @gnext              ; the background itself
        cmp #15
        bne @gset               ; 11, 12 clash with themselves only
        cpx #13                 ; 15 also with 13 and 14 (squared RGB
        bcc @gset               ;   distance 25 or less)
        cpx #15
        bcs @gset
@gnext: iny
        bne @gr                 ; always: one of the three fits (the
                                ;   foreground and the background rule
                                ;   out one each at most)
@gset:  sta hl_pal+5
        sta hl_pal+9
        ldx #9 - 1              ; the user's colours over the rules'
@usr:   lda hl_user,x
        bmi @unset              ; $FF: by the rules
        cmp #16
        bcc :+
        eor #$10 | HL_BOLD      ; 16-31: bold + (the colour - 16)
:       sta hl_pal+1,x
@unset: dex
        bpl @usr
        lda hl_pal              ; the terminal's colour (cse_io.md): the
        sta io_colour           ;   foreground, 16-31 as bold
        rts
        .assert HL_BOLD = $40, error, "@usr: eor #$50 = and #$0F | HL_BOLD on 16-31"
.endproc
.endif

; ═════════════════════════════════════════════════════════
; restore_colors — apply theme + fill color RAM
; ═════════════════════════════════════════════════════════
.proc restore_colors
.ifdef PLATFORM_C64
        lda theme_border
        sta VIC_BRD
        lda theme_bg
        sta VIC_BG
        lda theme_fg
        ; Also update the KERNAL's text-colour variable at
        ; $0286 (CHRCOLOR — page-2 RAM, part of the KERNAL
        ; work area, NOT zero page).  KERNAL CHROUT ($FFD2)
        ; uses this byte as the colour it writes into colour
        ; RAM alongside each screen-code.  Without this, user
        ; code that calls $FFD2 (e.g. t-hello's 'jsr chrout')
        ; paints its output in whatever colour BASIC left
        ; behind, and the wrong colour persists until CSE next
        ; calls restore_colors after the user code returns.
        sta CHRCOLOR
        ; fill color RAM with theme_fg
        ldx #0
@fill:  sta COLOR_RAM,x
        sta COLOR_RAM+$100,x
        sta COLOR_RAM+$200,x
        sta COLOR_RAM+$300,x
        inx
        bne @fill
        rts
.else
        jsr theme_apply         ; the theme, then the colour RAM in the
                                ;   foreground:
; colour_fill — the colour RAM's width x height cells from offset 0 (the
; modes' colour pointer) = theme_fg, one DMA job.  Clobbers A, X, Y,
; _io_scr, _io_col.
fill:   lda theme_fg
        ldx #0                  ; (falls into fill_col_from: row 0 on)
.endif
.endproc
.ifdef PLATFORM_M65
colour_fill = restore_colors::fill      ; (exported: the editor's)

; ── fill_col_from / fill_rows_from — the colour RAM cells / the screen
; cells of rows X to the last filled with A, one DMA job (m65).
; Clobbers A, X, Y, _io_scr, _io_col.
fill_col_from:
        pha
        jsr rows_from
        jsr _col_dst
        ldy #COLOUR_RAM_MB      ; (the destination's megabyte)
        bne _fill               ; always
fill_rows_from:
        pha
        jsr rows_from
        ldy #0
_fill:  pla
_fill_a:                        ; (A the byte, Y the megabyte)
        sta sj_src
        ldx #DMA_FILL
        ; fall through
; ── scr_dma — run scr_job (m65) ──────────────────────────────────────
; In: X = the command (DMA_FILL / DMA_COPY), Y = the destination's
; megabyte, and at scr_dma_mb A = the source's (scr_dma: 0); sj_count,
; sj_src, sj_dst set.  The options' codes are theme_init's (it runs
; before any job); their end, sj_sub and sj_mod are 0 — BSS, and nothing
; writes them.  Clobbers A.
scr_dma:
        lda #0
scr_dma_mb:
        sta sj_opt+2
        stx sj_cmd
        sty sj_opt+4
        lda #BANK_CSE           ; the job is BSS: the data window, bank 3
        sta DMA_LIST_BANK
        lda #>scr_job
        sta DMA_LIST_HI
        lda #<scr_job
        sta DMA_START_ENH       ; runs to its end before the next instruction
        rts

; ── rows_from — sj_dst = row X of the screen (its bank), sj_count = the
; bytes from there to the screen's end; _io_scr and _io_col = row X's
; (cse_io's _io_row_x: its address, its offset from row 0) (m65).
; Clobbers A, X, _io_scr, _io_col.  Y kept.
rows_from:
        jsr _io_row_x
        lda scr_size            ; the size less the offset
        sec
        sbc _io_col
        sta sj_count
        lda scr_size+1
        sbc _io_col+1
        sta sj_count+1
; ── _scr_dst — sj_dst := _io_scr (the row's screen address, its bank).
; Clobbers A, X.  Y kept.
_scr_dst:
        ldx #2
@d:     lda _io_scr,x
        sta sj_dst,x
        dex
        bpl @d
        rts

; ── screen_save / screen_restore — the screen (width x height, the
; mode's bank) to / from REPL_SCREEN (3.B000) and its colour RAM to /
; from REPL_COLOUR (2.F000), one DMA copy each (m65; platform_layer.md
; § Screen save); screen_stash / screen_unstash the same to / from the
; directory buffer: the screen at DIR_BUF (2.D000), the colour at
; HELP_COLOUR (2.E000) (the help popup's, help.md § Saving the screen).
; Clobbers A, X, Y, sj_tmp, _io_scr, _io_col.
        .assert <REPL_SCREEN = 0 && <DIR_BUF = 0, error, "_scr_buf: page-aligned buffers"
        .assert <HELP_COLOUR = 0 && <REPL_COLOUR = 0, error, "_col_buf: page-aligned buffers"
; The four entries share their loads: C = 1 from the screen (a save),
; C = 0 to it.
screen_unstash:
        clc
        .byte $24               ; (bit zp: over the sec)
screen_stash:
        sec
        ldx #>HELP_COLOUR
        ldy #DIR_BANK
        lda #>DIR_BUF
        bne _scr_move           ; always
screen_restore:
        clc
        .byte $24               ; (bit zp: over the sec)
screen_save:
        sec
        ldx #>REPL_COLOUR
        ldy #BANK_CSE
        lda #>REPL_SCREEN
_scr_move:
        bcc _scr_restore
_scr_save:
        jsr _scr_buf            ; sj_src = the buffer, sj_dst = the screen
        jsr _sj_swap            ; the screen is the source
        jsr _scr_copy
        jsr _col_buf
        jsr _sj_swap            ; the colour RAM is the source
        lda #COLOUR_RAM_MB      ; (the source's megabyte)
        ldy #0
        beq _dma_copy           ; always
_scr_restore:
        jsr _scr_buf
        jsr _scr_copy
        jsr _col_buf
_to_col:
        lda #0
        ldy #COLOUR_RAM_MB      ; (the destination's megabyte)
_dma_copy:
        ldx #DMA_COPY
        jmp scr_dma_mb
_scr_copy:
        ldx #DMA_COPY
        ldy #0
        jmp scr_dma

; ── strip_copy — the saved REPL rows X and X + 1 (REPL_SCREEN and
; REPL_COLOUR) to the screen's last two rows, with their colours: one
; DMA job each (m65: the editor's context strip).  Clobbers A, X, Y,
; _io_scr, _io_col.
strip_copy:
        jsr _io_row_x           ; _io_col = the row's offset: its place
        lda _io_col             ;   in a save
        sta sj_src
        lda _io_col+1
        pha                     ;   (its high byte again for the colours)
        clc
        adc #>REPL_SCREEN       ; (page-aligned, asserted above)
        sta sj_src+1
        lda #BANK_CSE
        sta sj_src+2
        ldx scr_last_row
        dex
        jsr rows_from           ; sj_dst = row height - 2, sj_count = the
        jsr _scr_copy           ;   two rows to the end; the screen codes
        pla
        clc
        adc #>REPL_COLOUR
        sta sj_src+1
        lda #DIR_BANK
        sta sj_src+2
        jsr _col_dst            ; the destination's colour RAM cells
        bne _to_col             ; always (_col_dst's A: COLOUR_RAM_BANK)

; ── row_copy — screen row X to the row whose screen address is A/Y
; (lo/hi), the width, with its colours: one DMA job each (m65: the
; editor's row scrolls, hilite.md).  Clobbers A, X, Y, _io_scr,
; _io_col.
row_copy:
        sta sj_dst
        sty sj_dst+1
        jsr _io_row_x           ; _io_scr = row X, its bank
        ldx #2
@s:     lda _io_scr,x
        sta sj_src,x
        dex
        bpl @s
        lda _io_scr+2
        sta sj_dst+2
        lda scr_width
        sta sj_count
        lda #0
        sta sj_count+1
        jsr _scr_copy
        ; fall through: the same cells' colours
; ── _col_copy — sj_src and sj_dst, two screen addresses, to their colour
; RAM cells, then the same copy there (sj_count kept).  Clobbers A, X, Y.
_col_copy:
        ldx #3                  ; sj_dst, then sj_src
@c:     lda sj_src,x
        sec
        sbc scr_lo              ; the offset from the screen's start
        sta sj_src,x
        lda sj_src+1,x
        sbc scr_hi
        sta sj_src+1,x
        lda #COLOUR_RAM_BANK
        sta sj_src+2,x
        dex
        dex
        dex
        bpl @c
        lda #COLOUR_RAM_MB      ; both megabytes
        tay
        ldx #DMA_COPY
        jmp scr_dma_mb

; ── _sj_swap — sj_src and sj_dst exchanged.  Clobbers A, X, Y.
_sj_swap:
        ldx #2
@sw:    lda sj_src,x
        ldy sj_dst,x
        sta sj_dst,x
        tya
        sta sj_src,x
        dex
        bpl @sw
        rts

; ── _scr_buf — sj_src := the buffer A.00 in bank Y; sj_dst := the
; screen, sj_count := its size (rows_from 0); sj_tmp := X, the colour
; buffer's page.  Clobbers A, X.
_scr_buf:
        stx sj_tmp
        sta sj_src+1
        sty sj_src+2
        lda #0
        sta sj_src
        tax
        jmp rows_from

; ── _col_buf — sj_src := the colour buffer sj_tmp.00 in DIR_BANK;
; sj_dst := the colour RAM's first cell (_io_col: _scr_buf's rows_from
; 0 left 0); sj_count kept (the screen's size).  Clobbers A.
_col_buf:
        lda sj_tmp
        sta sj_src+1
        lda #DIR_BANK
        sta sj_src+2
        lda #0
        sta sj_src
        ; fall through
; ── _col_dst — sj_dst := the colour RAM cell at offset _io_col (rows_from's
; row: its first colour cell).  Clobbers A (= COLOUR_RAM_BANK, Z = 0).
_col_dst:
        lda _io_col
        sta sj_dst
        lda _io_col+1
        sta sj_dst+1
        lda #COLOUR_RAM_BANK
        sta sj_dst+2
        rts
        .assert COLOUR_RAM_BANK <> 0, error, "strip_copy: bne after _col_dst"
.endif

; ═════════════════════════════════════════════════════════
; vic_reset — force VIC into a known-readable text-mode state.
; Called on every userland → kernel transition so user code
; that left VIC in bitmap/multicolor/extended-color mode, with
; the display blanked, sprites on, the screen pointer moved,
; or a raster IRQ firing doesn't leave the REPL unreadable.
; Color RAM and CHROUT colour are (re)applied by restore_colors;
; this routine only handles the mode registers.
; Clobbers: A.
; ═════════════════════════════════════════════════════════
.proc vic_reset
.ifdef PLATFORM_C64
        lda #$1B
        sta VIC_CR1             ; DEN=1, RSEL=25, text, no ECM/BMM, YSCROLL=3
        lda #$C8
        sta VIC_CR2             ; CSEL=40, no MCM, XSCROLL=0
        lda #$16
        sta VIC_MEMCTL          ; VM=$0400, CB=011 → charset $1800 in VIC
                                ;   bank 0 = char ROM $D800 = lowercase/
                                ;   uppercase font.  $14/$15 would select
                                ;   $D000 = uppercase/graphics — not what
                                ;   CSE wants.
        lda #0
        sta VIC_SP_EN           ; sprites off
        sta VIC_IMR             ; no raster/collision IRQs
        lda #$0F
        sta VIC_IRR             ; ack any latched IRQ flags
        lda CIA2_PRA            ; VIC bank 0, where $0400 and the font are;
        ora #%00000011          ;   the bus lines in bits 2-7 kept ($DD02
        sta CIA2_PRA            ;   left: an input bank bit reads high)
        rts
.else
        ; the mode's set: 80 x 25 (0), 80 x 50 (1), 40 x 25 (2)
        lda #0
        ldx scr_height
        cpx #50
        bne :+
        lda #VIC_SET
:       ldx scr_width
        cpx #40
        bne :+
        lda #2 * VIC_SET
:       sta sj_tmp
        ldy #VIC_SET - 1        ; last to first: HOTREG, then the hot registers
@reg:   tya
        clc
        adc sj_tmp
        tax
        lda vic_sets,x
        ldx vic_regs,y
        sta VIC_BASE,x
        dey
        bpl @reg
        lda #0
        sta VIC_SP_EN           ; sprites off
        lda VIC4_CTRL_C         ; the recording's $40 (VFAST), but the user's
        and #VIC4_CTRL_C_USER   ;   smoothing and CRT emulation as they are:
        ora #VIC4_CTRL_C_SET    ;   the configuration's and the freezer's
        sta VIC4_CTRL_C         ;   ($D053's shadow mask is never written)
charset:                        ; (set_charset: main.s's m65 one)
        lda #$0E                ; the lower/upper-case set: $D018's hot
        KJMP CHROUT             ;   write reset the character pointer
.endif
.endproc
.ifdef PLATFORM_M65
set_charset = vic_reset::charset        ; $0E through BSOUT (exported: main.s)
.endif

; ═════════════════════════════════════════════════════════
; reset_screen — clear screen + restore colors
; ═════════════════════════════════════════════════════════
.proc reset_screen
        jsr restore_colors
        lda #$20                ; fill screen with spaces
        ldx #0
.ifdef PLATFORM_C64
@clr:   sta SCREEN,x
        sta SCREEN+$100,x
        sta SCREEN+$200,x
        sta SCREEN+$300,x
        inx
        bne @clr
.else
        jsr fill_rows_from      ; the whole screen, one DMA fill
.endif
        lda #0                  ; the cursor home
        jmp cursor_row
.endproc

.ifdef PLATFORM_M65
; ═════════════════════════════════════════════════════════
; screen_mode_set — ESC A through BSOUT (A = '4' 40 x 25, '5' 80 x 50,
; '8' 80 x 25: the KERNAL switches), then the geometry, the VIC set,
; and reset_screen for the colours, the clear and the cursor home
; (screen.md; m65 only).  Clobbers A, X, Y.
; ═════════════════════════════════════════════════════════
screen_mode_set:
        pha
        lda #$1B                ; ESC
        KCALL CHROUT
        pla
        KCALL CHROUT
        jsr io_geometry
        jsr vic_reset
        jmp reset_screen
.endif

; ═════════════════════════════════════════════════════════
; kernal_screen_reset — restore KERNAL screen-edit ZP to a
; pristine post-init state (the c64 body; the m65 body below has its
; own note).  Defends against NMI-during-CHROUT
; corruption (RESTORE pressed mid-`$FFD2` loop): KERNAL CHROUT
; transiently mutates several ZP bytes that PLOT does not touch,
; and an interrupting NMI captures those bytes mid-update.  Left
; uncorrected, the corrupted line-link table / `$D5` / quote &
; insert flags leak into subsequent CHROUT and KERNAL line-input
; ops, producing erratic cursor movement in both the editor (one
; eaten keystroke + a double-jump on the next) and the REPL
; (cursor drifts off-screen, line-wrap math wrong).
;
; CALL SITE — exactly one: `hygiene_after_userland` in repl.s, run
; on every return from user code (main.s handler_finalize).  NOT
; called from reset_screen (cold init, the `x` command, cse_refresh)
; — those paths have no mid-CHROUT KERNAL
; state to recover from, and resetting LDTB1 / $D5 there would wipe
; the line-link state that matches the displayed content and that
; later userland CHROUT positions against.
;
; Reset (post-init values from CINT/$E544):
;   $C6        NDX     ← 0     drain key buffer (in-flight keys
;                              typed during the interrupted op
;                              are no longer routed to the right
;                              consumer; safest to discard).
;   $D4        QTSW    ← 0     quote mode off.
;   $D5        LNMX    ← 39    current logical-line max column
;                              (single-physical-line logical).
;   $D8        INSRT   ← 0     no insert-mode pending.
;   $CE        GDBLN   ← 0     no char-under-cursor cached.
;   $D9..$F1   LDTB1   ← $80 | scr_hi[r]   line-link table: every row is the
;             (25 B)           start of its own logical line
;                              (matches the just-cleared screen).
;
; Bytes deliberately NOT reset: $D1/$D2/$D3/$D6/$F3/$F4 — these
; are set by the io_sync (KERNAL PLOT) tail call that follows in
; hygiene_after_userland.
; Clobbers: A, X.
; ═════════════════════════════════════════════════════════
.proc kernal_screen_reset
.ifdef PLATFORM_C64
        ; LDTB1 ($D9-$F1, 25 bytes): KERNAL stores the row's
        ; screen-address page in the low 7 bits, with bit 7 set to
        ; mark a logical-line start.  E.g. row 0 (addr $0400) →
        ; $80 | $04 = $84;  row 10 ($0590) → $80 | $05 = $85.
        ;
        ; A flat $80 fill puts the page at $00 (effectively $04 via
        ; KERNAL's internal screen-base addition), sending every
        ; row's CHROUT writes back into page $04 — the "first 256
        ; chars only" symptom in user code post-NMI-recovery.  Use
        ; CSE's existing scr_hi[r] table to get the correct per-row
        ; page byte.
        ;
        ; Loop range: ldx #25; lda scr_hi-1,x; sta $D8,x; dex; bne @l
        ; covers x=25..1 → reads scr_hi[24..0], writes LDTB1[24..0]
        ; ($F1..$D9).  Exits with X=0 so we can reuse `stx` for the
        ; four zero-store targets ($C6/$CE/$D4/$D8).
        ldx #SCR_H              ; 25
@l:     lda scr_hi-1,x          ; scr_hi[x-1]
        ora #$80                ; mark logical-line start
        sta LDTB1-1,x           ; LDTB1[x-1]  ($D8+x = $D9..$F1)
        dex
        bne @l                  ; exits with X=0
        ; X=0 — reuse for every byte that resets to zero.
        stx NDX                 ; NDX (key buffer count)
        stx GDBLN               ; GDBLN (char-under-cursor)
        stx QTSW                ; QTSW (quote mode)
        stx INSRT               ; INSRT (loop skipped this slot)
        lda #SCR_W - 1          ; 39
        sta LNMX                ; LNMX
        rts
.else
        ; A1: ESC O (quote and insert mode off — first, so what follows
        ; is obeyed), HOME HOME (out of a program's window); the caller's
        ; io_sync then tells the KERNAL CSE's cursor.  No line links.
        lda #$1B                ; ESC
        KCALL CHROUT
        lda #$4F                ; O (numeric: 'O' under -t c64 is $CF)
        KCALL CHROUT
        lda #$13                ; HOME
        KCALL CHROUT
        lda #$13                ; HOME
        KCALL CHROUT
        jmp io_kbd_flush        ; and the typed keys dropped (c64: $C6 = 0)
.endif
.endproc

; ═════════════════════════════════════════════════════════
; scroll_up — scroll screen RAM up one row, the last row cleared
; Color RAM: c64 static (restore_colors fills it once, nothing scrolls
; it); m65 scrolled with the screen.  The cursor cells are newline's
; (its one caller) to set.
; ═════════════════════════════════════════════════════════
.proc scroll_up
.ifdef PLATFORM_M65
        ; one DMA copy of rows 1.. to row 0, one fill of the last row
        ldx #1
        jsr rows_from           ; sj_dst = row 1, sj_count = the bytes from it
        ldx #2
@src:   lda sj_dst,x
        sta sj_src,x
        dex
        bpl @src
        lda scr_lo
        sta sj_dst
        lda scr_hi
        sta sj_dst+1
        jsr _scr_copy           ; ascending: the overlap is safe
        jsr _col_copy           ; the colour rows the same way
        ldx LAST_ROW
        lda io_colour
        jsr fill_col_from       ; the new row's colour cells: io_colour,
        jsr _scr_dst            ;   then its screen cells (sj_count kept:
        lda #$20                ;   the width; _io_scr still the row's)
        ldy #0
        jmp _fill_a
.else
        sei                     ; prevent VIC tearing
        ldx #0                  ; X = the destination row
@row:   lda scr_lo,x
        sta dst_ptr
        lda scr_hi,x
        sta dst_ptr+1
        cpx #SCR_H-1
        bcs @clear              ; the last row: spaces
        lda scr_lo+1,x          ; the source row: X + 1
        sta src_ptr
        lda scr_hi+1,x
        sta src_ptr+1
        ldy #SCR_W-1
@copy:  lda (src_ptr),y
        sta (dst_ptr),y
        dey
        bpl @copy
        inx
        bne @row                ; always
@clear: ldy #SCR_W-1
        lda #$20
@fill:  sta (dst_ptr),y
        dey
        bpl @fill
        cli                     ; screen done, VIC safe
        rts
.endif
.endproc

; ═════════════════════════════════════════════════════════
; newline — advance to next row, scroll if at bottom
; ═════════════════════════════════════════════════════════
.proc newline
        lda IO_CY
        cmp LAST_ROW
        bcc @no_scroll
        jsr scroll_up           ; at the bottom row: up one row
        lda LAST_ROW
        bne cursor_row          ; always taken (the last row ≠ 0)
@no_scroll:
        adc #1                  ; the next row (C = 0)
.endproc
; ── cursor_row — the cursor to row A, column 0, then io_sync (newline's
; tail; reset_screen's, main.s's splash_row).  Clobbers what io_sync does.
cursor_row:
        sta IO_CY
        lda #0
        sta IO_CX
        jmp io_sync

; ═════════════════════════════════════════════════════════
; cursor_show / cursor_hide — XOR $80 at cursor position
; ═════════════════════════════════════════════════════════
.proc cursor_show
        jsr _io_scr_setup       ; _io_scr ← screen row for IO_CY
        ldy IO_CX
        FAR_LDA _io_scr
        eor #$80
        FAR_STA _io_scr
        rts
.endproc

; cursor_hide is identical
cursor_hide = cursor_show

; Color RAM: c64 static (restore_colors fills it, nothing scrolls it);
; m65 scroll_up moves it with the rows.
