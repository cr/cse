"""test_macro_cost.py — dev/macro_cost.py attributes every listed byte
(platform_layer.md § Gates, *Macro cost*).

Owner: doc/platform_layer.md

Contract source: [platform_layer.md § Gates](../../doc/platform_layer.md#gates):
`make macro-cost` sums each macro's expansions per release build from
ca65 listings made with the build's own flags.  The tool is only as
good as its reading of the listing, so the bytes it reads from each
source's listing must equal that module's bytes in the release map,
and an invocation's continuation lines must count to it, its first
byte recorded (a JSR or JMP first: a call already, no thunk candidate).
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dev"))

import macro_cost  # noqa: E402
from size_report import read_modules  # noqa: E402

MAPS = {"c64-6510": "6510", "c64-6502": "6502", "m65-45gs02": "m65"}


@pytest.fixture(scope="module")
def release_built():
    for platform in ("c64", "m65"):
        subprocess.run(["make", "release", f"PLATFORM={platform}"],
                       cwd=ROOT, check=True, capture_output=True)


@pytest.mark.parametrize("build", list(MAPS))
def test_listing_bytes_equal_the_map(release_built, build):
    aflags, srcs = macro_cost.build_flags(macro_cost.BUILDS[build])
    modules = read_modules(ROOT / "build/release" / MAPS[build] / "cse.map")
    with tempfile.TemporaryDirectory() as tmp:
        for src in srcs:
            lst = os.path.join(tmp, src + ".lst")
            subprocess.run(["ca65"] + aflags + ["-l", lst, "--list-bytes", "0",
                            "-o", os.path.join(tmp, src + ".o"),
                            str(ROOT / "src" / (src + ".s"))],
                           cwd=ROOT, check=True, capture_output=True)
            listed = sum(macro_cost.listing_bytes(line)
                         for line in open(lst).read().splitlines()
                         if re.match(r"[0-9A-F]{6}r", line))
            in_map = sum(n for seg, n in modules.get(src + ".o", {}).items()
                         if seg not in ("BSS", "ZEROPAGE"))
            assert listed == in_map, f"{build} {src}: {listed} != {in_map}"


def test_continuation_lines_count_to_the_invocation():
    lst = "\n".join([
        "000000r 1               .macro TWO val",
        "000000r 1                       lda #val",
        "000000r 1               .endmacro",
        "000000r 1  EA                   nop",
        "000001r 1  A9 03 8D 20  @l:     TWO 3",
        "000005r 1  D0           ",
        "000006r 1  20 rr rr             TWO rr",
        "000009r 1  60                   rts",
    ])
    assert macro_cost.listing_costs(lst, {"TWO"}) == [["TWO", 5, "A9"],
                                                       ["TWO", 3, "20"]]
