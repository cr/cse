; mn_classify.s — compile-time mnemonic classifier selector
; Owner: doc/modules/mn_classify.md
;
; Names the 6-bit (56-mnemonic legal-NMOS) or the 7-bit hash classifier
; over the build's CPU set, depending on the USE_MN6 build define: the
; entry and its tables are aliases, no code.
;
; Exports:
;   mn_classify   — classify 3-letter mnemonic (JSR entry; alias)
;   mn_base_op    — base opcode table (re-exported alias)
;   mn_profile    — profile table (re-exported alias)
;
; Selection:
;   Default (no define)  →  mn7 (the set's keys: mn_classify.md § Variants)
;   ca65 -D USE_MN6      →  mn6 (legal-NMOS 56-mnemonic hash)

.ifdef USE_MN6
        .import mn6_classify
        .import mn6_base_op, mn6_profile
        mn_classify = mn6_classify
        mn_base_op = mn6_base_op
        mn_profile = mn6_profile
.else
        .import mn7_classify
        .import mn7_base_op, mn7_profile
        mn_classify = mn7_classify
        mn_base_op = mn7_base_op
        mn_profile = mn7_profile
.endif

        .export mn_classify, mn_base_op, mn_profile
