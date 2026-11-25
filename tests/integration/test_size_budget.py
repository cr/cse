"""test_size_budget.py — each release PRG is held to its byte budget, a
ratchet: a shrink lowers it, a deliberate growth raises it in a commit
of its own (TODO § M65, gate 1; the m65 build is held to its budget too).

Owner: doc/build_system.md

Contract source: [doc/TODO.md § M65](../../doc/TODO.md#m65--the-45gs02-assembler-and-disassembler-r7-slice-1),
*Hard constraint* and *Acceptance gates*: no change made for the m65
target may make any C64 build bigger.

BUDGET is each C64 build's unpacked release PRG size.  It is a ratchet:
a commit that shrinks a build lowers its budget to the new size, so the
saving cannot silently erode.  A deliberate C64 feature that grows a
build raises the budget in its own commit, with its reason.
(Baseline before the m65 work, 910d96d: 6502 20 790 B, 6510 21 232 B,
the then c64-65c02 21 688 B.)
The m65 build joined BUDGET with its first link (P0 step (5),
[build_system.md § Size gate](../../doc/build_system.md#size-gate)).
"""

import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]

# build → (release PRG, byte budget)
BUDGET = {
    "c64-6502":  (ROOT / "build/release/6502/cse-6502.prg", 24_176),
    "c64-6510":  (ROOT / "build/release/6510/cse.prg",      24_524),
    "m65-45gs02": (ROOT / "build/release/m65/cse-m65.prg",  33_210),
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
    prg, budget = BUDGET[build]
    size = prg.stat().st_size
    assert size <= budget, f"{build}: {size} B > budget {budget} B (+{size - budget})"


# build → (release map, runtime-start floor).  build_system.md § Size
# gate, *Runtime floor*: the PRG size does not see code that moves into
# KCODE, so each C64 build's runtime start (CODE's run address, page-
# aligned by compute_layout.py) is held at or above its floor — the
# workspace is $0800 up to it.  A ratchet: a commit that wins a page
# raises the floor; lowering it is a commit of its own.
RUNTIME_FLOOR = {
    "c64-6502": (ROOT / "build/release/6502/cse.map", 0x7C00),
    "c64-6510": (ROOT / "build/release/6510/cse.map", 0x7C00),
}


def _code_run(map_path):
    """CODE's start address from an ld65 map's segment list."""
    for line in map_path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0] == "CODE" and len(parts[1]) == 6:
            return int(parts[1], 16)
    raise AssertionError(f"no CODE segment in {map_path}")


@pytest.mark.parametrize("build", list(RUNTIME_FLOOR))
def test_runtime_start_at_floor(release_built, build):
    map_path, floor = RUNTIME_FLOOR[build]
    start = _code_run(map_path)
    assert start >= floor, (f"{build}: runtime start ${start:04X} < floor "
                            f"${floor:04X} (workspace {start - 0x0800} B)")
