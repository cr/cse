#!/usr/bin/env python3
"""dev/size_trend.py — each release build's size against the last CDD
Code Review's baseline (CDD Maintenance item 11, *size trend*).

Owner: doc/build_system.md

The baseline, dev/size_baseline.json, holds each release build's PRG
size and its bytes per module (every segment the PRG carries: CODE,
RODATA, KDATA, KCODE, the loader's), recorded by `make size-baseline`
at the close of a Code Review round.  `make size-trend` compares the
current release builds with it, module by module, and exits 1 when a
trigger holds ([README § CDD Code Review](../doc/README.md#cdd-code-review)):

  - a build's PRG grew BUILD_PCT (4 %) or more, or
  - a module grew MODULE_PCT (10 %) and MODULE_MIN (64 B) or more
    (a module new since the baseline counts from 0).

Run (both after the three release builds exist):

    python3 dev/size_trend.py            # report; exit 1 on a trigger
    python3 dev/size_trend.py --record   # write the baseline
"""

import datetime
import json
import os
import pathlib
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from size_report import read_modules, read_segments  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASELINE = ROOT / "dev" / "size_baseline.json"

BUILDS = {
    "c64-6510":   ("build/release/6510", "cse.prg"),
    "c64-6502":   ("build/release/6502", "cse-6502.prg"),
    "m65-45gs02": ("build/release/m65",  "cse-m65.prg"),
}

BUILD_PCT = 4.0
MODULE_PCT = 10.0
MODULE_MIN = 64


def measure(build_dir, prg_name):
    """{"prg": bytes, "modules": {module: bytes in the PRG}}."""
    build_dir = ROOT / build_dir
    segments = read_segments(build_dir / "cse.dbg")
    in_prg = {n for n, s in segments.items() if s["ooffs"] is not None}
    modules = {}
    for mod, segs in read_modules(build_dir / "cse.map").items():
        n = sum(size for seg, size in segs.items() if seg in in_prg)
        if n:
            modules[mod[:-2] if mod.endswith(".o") else mod] = n
    return {"prg": (build_dir / prg_name).stat().st_size,
            "modules": dict(sorted(modules.items()))}


def triggers(base, cur):
    """The trigger lines for one build: [] when none holds."""
    out = []
    grown = cur["prg"] - base["prg"]
    if base["prg"] and grown * 100.0 / base["prg"] >= BUILD_PCT:
        out.append(f"build +{grown} B ({grown * 100.0 / base['prg']:.1f} %)")
    for mod, n in cur["modules"].items():
        was = base["modules"].get(mod, 0)
        d = n - was
        if d >= MODULE_MIN and (was == 0 or d * 100.0 / was >= MODULE_PCT):
            pct = "new" if was == 0 else f"{d * 100.0 / was:.1f} %"
            out.append(f"{mod} +{d} B ({pct})")
    return out


def report(baseline, current):
    """Print the deltas; return True when any trigger holds."""
    fired = False
    print(f"Size trend against the baseline of {baseline['recorded']} "
          f"({baseline['commit']})")
    for build, cur in current.items():
        base = baseline["builds"].get(build)
        if base is None:
            print(f"\n  {build}: not in the baseline")
            continue
        d = cur["prg"] - base["prg"]
        print(f"\n  {build}: {base['prg']} -> {cur['prg']} B ({d:+d})")
        mods = sorted(set(base["modules"]) | set(cur["modules"]))
        for mod in mods:
            a, b = base["modules"].get(mod, 0), cur["modules"].get(mod, 0)
            if a != b:
                print(f"    {mod:<16s} {a:6d} -> {b:6d}  ({b - a:+d})")
        t = triggers(base, cur)
        for line in t:
            print(f"    TRIGGER: {line}")
        fired = fired or bool(t)
    print("\nCode Review round due (README § CDD Code Review)." if fired
          else "\nNo trigger.")
    return fired


def main(argv):
    current = {b: measure(d, p) for b, (d, p) in BUILDS.items()}
    if "--record" in argv:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                                cwd=ROOT, capture_output=True,
                                text=True).stdout.strip()
        BASELINE.write_text(json.dumps({
            "recorded": datetime.date.today().isoformat(),
            "commit": commit,
            "builds": current,
        }, indent=1) + "\n")
        print(f"Baseline recorded: {BASELINE.relative_to(ROOT)} at {commit}")
        return 0
    return 1 if report(json.loads(BASELINE.read_text()), current) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
