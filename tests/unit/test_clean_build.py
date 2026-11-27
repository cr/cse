"""test_clean_build.py — a fresh checkout builds with one `make`.

Owner: doc/build_system.md

Contract source: [build_system.md § Main build pipeline](../../doc/build_system.md#main-build-pipeline)
(Clean builds): on a tree without `build/`, a single `make release`
succeeds.  The known cause of a second run is a pattern rule whose
order-only directory ends in `/` (make 3.81 stops matching the rule once
the directory exists); this test reads the Makefile for it.  The full
fresh-worktree build is a Release pre-flight item.
"""

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_no_pattern_rule_has_an_order_only_dir_with_a_trailing_slash():
    text = (ROOT / "Makefile").read_text().replace("\\\n", " ")
    rules = [ln for ln in text.splitlines()
             if not ln.startswith(("\t", "#")) and "%" in ln.split(":")[0]
             and "|" in ln and ":" in ln]
    assert rules, "no pattern rule with an order-only prerequisite found"
    for rule in rules:
        order_only = rule.split("|", 1)[1].split()
        assert not any(p.endswith("/") for p in order_only), rule
