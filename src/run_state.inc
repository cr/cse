; run_state.inc — the run states and the kernel→userland run modes
; Owner: doc/modules/main.md
;
; Included by every module that writes or tests `state` (main.s,
; editor.s, repl.s) or `run_user_pending` (main.s, repl.s).  ca65
; equates do not cross .import, so the values live here once instead
; of in each module.  See doc/modules/main.md § Interface.

; `state` (zp.s): the run state
ST_STOP     = 0         ; quit: main_loop leaves for BASIC
ST_REPL     = 1
ST_EDIT     = 2

; `run_user_pending`: set by a command handler, dispatched by main_loop
; once exec_line has returned
MODE_NONE   = 0         ; no run
MODE_JUMP   = 1         ; a fresh start: the sentinel, then return_to_userland
MODE_RESUME = 2         ; a resume: restore_userland_state directly
