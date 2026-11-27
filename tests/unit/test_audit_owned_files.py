"""test_audit_owned_files.py — the ownership audit (dev/audit_doc_owned_files.py).

Owner: doc/build_system.md

Contract source: [doc/README.md § Ownership](../../doc/README.md#ownership).

Tier U, on small trees in tmp_path: a clean tree passes, and a planted
one shows an unclaimed file, a file claimed twice and a missing or
wrong `Owner:` back-link.  dev/audit_doc.py runs the audit over the
real tree (audit 3).
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "dev"))
import audit_doc_owned_files as A                  # noqa: E402

TABLE = "# {title}\n\n## Owned files\n\n| File | Role |\n|------|------|\n{rows}\n## Next\n"


def tree(tmp_path, files, docs):
    """Write `files` {path: text|bytes} and `docs` {doc: [rows]}; the
    regime is every file written outside doc/."""
    for path, data in files.items():
        p = tmp_path / path
        p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)
    for doc, rows in docs.items():
        p = tmp_path / doc
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(TABLE.format(title=doc, rows="\n".join(rows)))
    return A.audit(tmp_path, sorted(files))


def row(doc, path, role="implementation"):
    up = "../" * (doc.count("/"))
    return f"| [`{path}`]({up}{path}) | {role} |"


def test_a_claimed_file_with_its_back_link_is_clean(tmp_path):
    f = tree(tmp_path, {"dev/x.py": '"""x.py\n\nOwner: doc/a.md\n"""\n'},
             {"doc/a.md": [row("doc/a.md", "dev/x.py")]})
    assert not any(f.values()), f


def test_a_gap_a_collision_and_a_bad_back_link_are_reported(tmp_path):
    f = tree(tmp_path,
             {"dev/x.py": "# no back-link\n", "dev/y.py": "# Owner: doc/b.md\n",
              "dev/u.py": "\n", "src/z.s": "; z.s\n; Owner: doc/modules/z.md\n"},
             {"doc/a.md": [row("doc/a.md", "dev/x.py"), row("doc/a.md", "dev/y.py")],
              "doc/modules/z.md": [row("doc/modules/z.md", "src/z.s")],
              "doc/modules/w.md": [row("doc/modules/w.md", "src/z.s")]})
    assert f["unclaimed"] == ["dev/u.py"]
    assert f["collisions"] == [("src/z.s", ["doc/modules/w.md", "doc/modules/z.md"])]
    assert f["no_back_link"] == ["dev/x.py"]
    assert f["wrong_back_link"] == [("dev/y.py", "doc/b.md", "doc/a.md")]
