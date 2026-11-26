"""test_audit_test_only.py — no test-only surface in src/ (CDD
Maintenance item 7).

Owner: doc/build_system.md

Contract source: [testing.md § Test-only surface](../../doc/testing.md#test-only-surface):
an exported symbol no product source names besides its definition is
retired with its tests, or justified in the audit's exemption list.
"""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dev"))

import audit_test_only  # noqa: E402


def test_no_test_only_surface():
    files = audit_test_only.sources()
    names = audit_test_only.exported(files)
    refs = audit_test_only.references(files, names)
    found = sorted(n for n, c in refs.items()
                   if c == 0 and not audit_test_only.exempt(n))
    assert found == [], f"exported, named by no product source: {found}"


def test_definition_and_export_are_not_uses(tmp_path):
    src = tmp_path / "m.s"
    src.write_text(
        "        .export lonely, used, eq_def\n"
        ".proc lonely\n        rts\n.endproc\n"
        "used:   rts            ; lonely in a comment\n"
        "eq_def = $10\n"
        "        jsr used\n")
    names = audit_test_only.exported([src])
    refs = audit_test_only.references([src], names)
    assert refs == {"lonely": 0, "used": 1, "eq_def": 0}
