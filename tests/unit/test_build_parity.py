"""test_build_parity.py — test bundles use the production `-D` sets.

Owner: doc/build_system.md

Contract source: [doc/testing.md § Principle 10](../../doc/testing.md#principles)
and [doc/build_system.md § Builds and CPU sets](../../doc/build_system.md#builds-and-cpu-sets).

Every bundle variant is built with `conftest.PROD_DEFS[config]`; this
test pins that table to the Makefile's `_<cpu>_DEFS` (TAB_WIDTH, an
editor constant no bundled module reads, excluded), so a Makefile
change that the bundles do not follow fails here.
"""

import pathlib
import re

from conftest import PLATFORM_DEFS, PROD_DEFS

ROOT = pathlib.Path(__file__).resolve().parents[2]
MAKEFILE = (ROOT / "Makefile").read_text()

# The Makefile names each build's -D set `_<cpu set>_DEFS` (m65: 45gs02).
# The CMOS mode (65c02) has no build: its bundles' set lives in PROD_DEFS
# alone (build_system.md § Builds and CPU sets).
_MAKE_VAR = {c: f"_{c}_DEFS" for c in ("6502", "6510", "45gs02")}
_NO_BUILD = {"65c02"}


def _makefile_var(var):
    m = re.search(rf"^{re.escape(var)}\s*=\s*(.+)$", MAKEFILE, re.MULTILINE)
    assert m, f"{var} not found in Makefile"
    return m.group(1).split()


def test_prod_defs_match_makefile():
    assert set(PROD_DEFS) == set(_MAKE_VAR) | _NO_BUILD
    assert "_65c02_DEFS" not in MAKEFILE
    for config, var in _MAKE_VAR.items():
        defs = [d for d in _makefile_var(var) if not d.startswith("-DTAB_WIDTH")]
        assert PROD_DEFS[config] == defs, config


def test_platform_defs_match_makefile():
    """Every bundle is assembled with the platform define the Makefile
    gives the same platform's builds."""
    for platform, defs in PLATFORM_DEFS.items():
        assert defs == _makefile_var(f"_{platform}_PDEFS"), platform
