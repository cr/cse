; kc_thunks.s — the m65 KERNAL-call thunks
; Owner: doc/platform_layer.md
;
; One thunk kc_<entry> per KERNAL jump-table entry the m65 build calls
; (platform_layer.md § KERNAL calls): KCALL entry is `jsr kc_<entry>`,
; KJMP entry `jmp kc_<entry>`.  Each thunk runs the entry with B = 0,
; as the jump table needs (book I-3), and returns with B = CSE_BP; A,
; X, Y and C pass through both ways, N/Z follow A (kc_pre's and
; kc_ret's PLA).  An entry called without a thunk here is an unresolved
; external at link time; a thunk nothing calls is a test failure
; (test_platform_audit).  m65 only (the Makefile builds it for
; PLATFORM=m65).

        .setcpu "6502"
        .include "platform.inc"

        .export kc_pre, kc_ret

        .segment "CODE"

        KC_THUNK CHKIN
        KC_THUNK CHKOUT
        KC_THUNK CHRIN
        KC_THUNK CLOSE
        KC_THUNK CLRCHN
        KC_THUNK GETIN
        KC_THUNK LISTEN
        KC_THUNK LOAD
        KC_THUNK OPEN
        KC_THUNK PLOT
        KC_THUNK READST
        KC_THUNK SCANSTOPKEY
        KC_THUNK SCRORG
        KC_THUNK SETBNK
        KC_THUNK SETLFS
        KC_THUNK SETNAM
        KC_THUNK SYSFLAGS
        KC_THUNK UNLSN
        KC_THUNK VECTOR
        KC_THUNK CHROUT, last   ; the most called: falls into kc_ret

; kc_ret — B = CSE_BP again, A and C kept, N/Z from A.
kc_ret: pha
        lda #CSE_BP
:       M45_TAB
        pla
        rts

; kc_pre — B = 0 for the KERNAL, A and C kept, N/Z from A.
kc_pre: pha
        lda #0
        beq :-                  ; always: the shared TAB
