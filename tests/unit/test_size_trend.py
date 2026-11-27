"""test_size_trend.py — the size trend's triggers (CDD Maintenance
item 11; README § CDD Code Review).

Owner: doc/build_system.md

Contract source: [build_system.md § Size gate](../../doc/build_system.md#size-gate),
*Size trend*: a build grown 4 % or more since the baseline, or a module
grown 10 % and 64 B or more (a new module from 0), puts a Code Review
round on the milestone gate.
"""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dev"))

import size_trend  # noqa: E402


def _build(prg, **modules):
    return {"prg": prg, "modules": modules}


def test_each_threshold_triggers_at_its_bound_and_not_below():
    base = _build(20_000, repl=5_000, expr=1_000)
    cur = _build(20_799, repl=5_499, expr=1_063)   # +3.99 %, +9.98 %, +63 B
    assert size_trend.triggers(base, cur) == []
    (line,) = size_trend.triggers(base, _build(20_800, repl=5_000, expr=1_000))
    assert line.startswith("build +800 B")
    # A new module counts from 0.
    assert size_trend.triggers(base, _build(20_000, repl=5_000, expr=1_000,
                                            tiny=63)) == []
    (line,) = size_trend.triggers(base, _build(20_000, repl=5_000, expr=1_000,
                                               fresh=64))
    assert line == "fresh +64 B (new)"


def test_module_needs_both_10_percent_and_64_bytes():
    base = _build(20_000, small=100, big=5_000)
    # small: +60 % but only 60 B; big: +64 B but only 1.3 %.
    assert size_trend.triggers(base, _build(20_000, small=160, big=5_064)) == []
    (line,) = size_trend.triggers(base, _build(20_000, small=164, big=5_000))
    assert line.startswith("small +64 B")
