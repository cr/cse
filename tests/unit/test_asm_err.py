"""test_asm_err.py — Tier-U unit tests for asm_err.s.

Owner: doc/modules/asm_err.md

Contract source: [doc/modules/asm_err.md](../../doc/modules/asm_err.md).

Coverage of the documented contract
-----------------------------------
test_each_entry_writes_its_code_and_unwinds, per entry point:

    asm_error          — generic syntax / invalid-mode exit (code 0;
                         asm_syntax_error is the same label)
    asm_expr_error     — expression-eval error                (code 1)
    asm_cpu_error      — CPU-gate rejection                   (code 2)

All share an unwind body: SP restored to `_asm_saved_sp`, asm_err_code
written, kernal_bank_in called, A=0/X=0 on return.

Test protocol simulates what asm_line does at entry: save the pre-jsr
SP into _asm_saved_sp, push dummy "nested jsr" bytes, then jmp to the
error entry.  The unwind's `txs` + `rts` should skip the nested frames
and land back at the test harness sentinel ($FFFF).

Out-of-scope (delegated)
------------------------
`kernal_bank_in` short-circuit when `kernal_out=1` — verified in
test_mem.py (TestKernalOutFlagValues).

Bundle: asm_core (links zp + asm_err + rest of asm pipeline).
"""

import pytest

from conftest import make_cpu, push_rts_sentinel, step_until_pc


def _run_error(asm_syms, error_entry, preset_err_code=None, nested_depth=6):
    """Invoke error_entry with a faked asm_line-style stack frame.

    Returns (cpu, mem) after the error path unwinds back to the sentinel.
    """
    cpu, mem = make_cpu(asm_syms)

    sentinel = push_rts_sentinel(cpu, sentinel=0xFFFF)
    # asm_line's prologue: tsx / stx _asm_saved_sp.  Snapshot the
    # post-JSR SP so the error path's txs lands us back here.
    mem[asm_syms._asm_saved_sp] = cpu.sp

    # Simulate deeper nesting (mode_parse, _au_read_val, expr_eval, …).
    # The error path's SP restore should skip over all of these.
    for _ in range(nested_depth):
        mem[0x0100 + cpu.sp] = 0xAA     # marker — unused
        cpu.sp = (cpu.sp - 1) & 0xFF

    if preset_err_code is not None:
        mem[asm_syms.asm_err_code] = preset_err_code

    cpu.pc = error_entry
    step_until_pc(cpu, sentinel, max_steps=200, what="asm_err unwind")
    return cpu, mem


# ── Error-category contract (asm_err.md § Error categories) ──────────
# Callers (asm_src.s @bad, repl.s dot_assemble) dispatch on the code to
# choose the user-visible tag.

@pytest.mark.parametrize("entry,code", [
    ("asm_error", 0), ("asm_expr_error", 1), ("asm_cpu_error", 2)])
def test_each_entry_writes_its_code_and_unwinds(asm_syms, entry, code):
    """The code written, A = X = 0, and SP unwound past every nested jsr to
    `_asm_saved_sp` (else the RTS would pop a $AA marker, not the sentinel)."""
    cpu, mem = _run_error(asm_syms, getattr(asm_syms, entry), preset_err_code=0xAB,
                          nested_depth=8)
    assert (mem[asm_syms.asm_err_code], cpu.a, cpu.x, cpu.sp) == (code, 0, 0, 0xFF)
