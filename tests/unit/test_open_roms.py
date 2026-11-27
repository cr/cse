"""test_open_roms.py — the committed Open ROMs are the pinned upstream files.

Owner: doc/build_system.md

Contract source: [rom/README.md § Open ROMs, C64 build](../../rom/README.md),
[rom/README.md § MEGA65 ROMs](../../rom/README.md#mega65-roms).

Tier U, static.  `rom/kernal_mega.bin`, `basic_mega.bin` and
`chargen_mega.bin` (the `ROMSET=mega` set) are the generic (C64)
build of github.com/MEGA65/open-roms — `bin/kernal_generic.rom` and
`bin/basic_generic.rom` at 5192c683, `bin/chargen_pxlfont_2.3.rom`
at b9661811.  `rom/mega65_open.rom` is the MEGA65 Open ROM whose pin
dev/find_m65_rom.py holds.  These pin committed inputs, not build
output.
"""

import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dev"))
import find_m65_rom                                 # noqa: E402

PINNED = {
    "kernal_mega.bin": "88e86ed3d0c710edab8f90ad146faa8de1ead11f43494b176c7b54724ca721c6",
    "basic_mega.bin": "54a1464b4b27c9dc61bbd62a818fdd12ec99af9089111005a5add0ad0e6bd5ec",
    "chargen_mega.bin": "bc5ed24e8e694543f0229800d050acff86d9674aec6dbd95055a26e824d8a395",
    find_m65_rom.OPEN_ROM.name: find_m65_rom.OPEN_ROM_SHA256,
}


def test_each_open_rom_is_the_pinned_upstream_file():
    for name, sha in PINNED.items():
        data = (ROOT / "rom" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == sha, name
