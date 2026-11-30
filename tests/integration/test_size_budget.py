"""test_size_budget.py — each release PRG is held to its budget in whole
256-byte blocks, a ratchet: a deliberate growth into a new block raises
it in a commit of its own; a won block lowers it at a round's close.

Owner: doc/build_system.md

Contract source: [doc/TODO.md § M65](../../doc/TODO.md#m65--the-45gs02-assembler-and-disassembler-r7-slice-1),
*Hard constraint* and *Acceptance gates*: no change made for the m65
target may move a C64 build into a new block.

BUDGET is each build's unpacked release PRG size in whole 256-byte
blocks: the two C64 builds' and the m65 build's
([build_system.md § Size gate](../../doc/build_system.md#size-gate)).
Growth inside the current block is free; the gate fails only on a
crossing.
"""

import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]

BLOCK = 256

# build → (release PRG, budget in whole 256-byte blocks)
BUDGET = {
    "c64-6502":   (ROOT / "build/release/6502/cse-6502.prg", 78),   # ≤ 19 968 B
    "c64-6510":   (ROOT / "build/release/6510/cse.prg",      80),   # ≤ 20 480 B (2026-11-30: dup sym)
    "m65-45gs02": (ROOT / "build/release/m65/cse-m65.prg",  116),   # ≤ 29 696 B (2026-11-29: Code review 2)
}


@pytest.fixture(scope="module")
def release_built():
    """Bring the release builds of both platforms up to date (make is
    incremental)."""
    for platform in ("c64", "m65"):
        subprocess.run(["make", "release", f"PLATFORM={platform}"],
                       cwd=ROOT, check=True, capture_output=True)


@pytest.mark.parametrize("build", list(BUDGET))
def test_release_prg_within_budget(release_built, build):
    prg, blocks = BUDGET[build]
    size = prg.stat().st_size
    used = -(-size // BLOCK)                      # whole blocks, rounded up
    assert used <= blocks, (f"{build}: {size} B = {used} blocks > budget "
                            f"{blocks} ({blocks * BLOCK} B)")


# build → (release map, runtime-start floor).  build_system.md § Size
# gate, *Runtime floor*: the PRG size does not see code that moves into
# KCODE, so each C64 build's runtime start (BORDER's run address, the
# runtime's first segment, page-aligned by compute_layout.py) is held at or above its floor — the
# workspace is $0800 up to it.  A ratchet: a won page raises the floor
# at a round's close; lowering it is a commit of its own.
RUNTIME_FLOOR = {
    "c64-6502": (ROOT / "build/release/6502/cse.map", 0x8D00),
    "c64-6510": (ROOT / "build/release/6510/cse.map", 0x8D00),
}


def _code_run(map_path):
    """The runtime's start: BORDER's run address (its first segment,
    build_system.md § Main build pipeline) from an ld65 map."""
    for line in map_path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0] == "BORDER" and len(parts[1]) == 6:
            return int(parts[1], 16)
    raise AssertionError(f"no BORDER segment in {map_path}")


@pytest.mark.parametrize("build", list(RUNTIME_FLOOR))
def test_runtime_start_at_floor(release_built, build):
    map_path, floor = RUNTIME_FLOOR[build]
    start = _code_run(map_path)
    assert start >= floor, (f"{build}: runtime start ${start:04X} < floor "
                            f"${floor:04X} (workspace {start - 0x0800} B)")
