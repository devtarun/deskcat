"""Builds dist/deskcat-stable.exe, which runs without Python, and its checksum: python tools/exe.py

On Linux it builds dist/deskcat-linux. That only runs on systems at least as new, so tools/linux.py does it in an old one.

The name stays the same for every version, as the landing page links to it in the latest release on GitHub.
The version is in the menu, in the file's properties, and what `--version` answers.

Whoever builds it needs PyInstaller (pip install pyinstaller). Nothing else in deskcat does.
"""

import hashlib
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from deskcat import __version__  # noqa: E402
from deskcat.sprites import Frame, colour, encode_png, render  # noqa: E402

NAME = "deskcat-stable"
LINUX = "deskcat-linux"
UNUSED = ["ssl", "_ssl", "bz2", "lzma", "unittest", "pydoc", "asyncio", "multiprocessing", "sqlite3"]
# What every Linux desktop has, and has to match the rest of that system. Tk itself, and what only Tk needs, comes along.
THEIRS = ("libX11", "libxcb", "libXau", "libXdmcp", "libXext", "libXrender", "libfontconfig", "libfreetype", "libexpat", "libpng", "libz.", "libbrotli", "libuuid",
          "libbsd", "libmd", "libbz2", "libgcc_s", "libstdc++")


def faces(coat, *scales):
    """The cat's face, 32 pixels wide times each of these, as PNGs."""
    cells = {at: colour(coat, k) for at, k in render(Frame("sit", look=(0, 0))).items()}
    left, right = 16, 48  # of the head, in the drawing
    top = min(y for x, y in cells)
    face = {(x - left, y - top): c for (x, y), c in cells.items() if left <= x < right and top <= y < top + 32}
    return [encode_png(32, 32, face, scale) for scale in scales]


def icon(coat="Ginger"):
    """The same as an .ico with a picture for each size."""
    pictures = faces(coat, 1, 2, 8)
    out, at = struct.pack("<HHH", 0, 1, len(pictures)), 6 + 16 * len(pictures)
    for scale, png in zip((1, 2, 8), pictures):
        side = 32 * scale % 256  # 0 stands for 256
        out += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), at)
        at += len(png)
    return out + b"".join(pictures)


def properties(name, product, version):
    """What Windows shows of the file, as PyInstaller wants it written."""
    numbers = (*map(int, version.split(".")), 0)
    said = {"ProductName": product, "FileDescription": product, "ProductVersion": version, "FileVersion": version,
            "OriginalFilename": f"{name}.exe", "LegalCopyright": "Copyright 2026 Tarun"}
    return (f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)), "
            f"kids=[StringFileInfo([StringTable('040904B0', [{', '.join(f'StringStruct({k!r}, {v!r})' for k, v in said.items())}])]), "
            "VarFileInfo([VarStruct('Translation', [1033, 1200])])])")


def build_linux(root=ROOT, name=LINUX, version=__version__, more=()):
    """Make root/dist/name out of root/run.pyw."""
    with tempfile.TemporaryDirectory() as folder:
        picture, spec = Path(folder, "deskcat.png"), Path(folder, f"{name}.spec")
        picture.write_bytes(faces("Ginger", 8)[0])
        desktop = ROOT / "deskcat" / "desktop"
        subprocess.run([sys.executable, "-m", "PyInstaller.utils.cliutils.makespec", str(root / "run.pyw"), "--name", name, "--onefile", "--strip", "--specpath", folder,
                        "--add-data", f"{picture}:deskcat/desktop", "--add-data", f"{desktop / 'extension'}:deskcat/desktop/extension",
                        *(a for module in UNUSED for a in ("--exclude-module", module)), *more], check=True)
        text = spec.read_text("utf-8")
        assert text.count("pyz = PYZ(") == 1
        spec.write_text(text.replace("pyz = PYZ(", f"a.binaries = [b for b in a.binaries if not b[0].startswith({THEIRS})]\npyz = PYZ("), "utf-8")
        subprocess.run([sys.executable, "-m", "PyInstaller", str(spec), "--noconfirm", "--log-level", "WARN", "--distpath", str(root / "dist"), "--workpath", folder], check=True)
    _sum(root / "dist" / name, version)


def build(root=ROOT, name=NAME, product="deskcat", version=__version__, more=()):
    """Make root/dist/name.exe out of root/run.pyw. `more` goes to PyInstaller as it is."""
    with tempfile.TemporaryDirectory() as folder:
        picture = Path(folder, "deskcat.ico")
        picture.write_bytes(icon())
        about = Path(folder, "version.txt")
        about.write_text(properties(name, product, version), "utf-8")
        subprocess.run([sys.executable, "-m", "PyInstaller", str(root / "run.pyw"), "--name", name, "--onefile", "--windowed",
                        "--noconfirm", "--log-level", "WARN", "--icon", str(picture), "--version-file", str(about), "--distpath", str(root / "dist"),
                        "--workpath", folder, "--specpath", folder, *(a for module in UNUSED for a in ("--exclude-module", module)), *more], check=True)
    _sum(root / "dist" / f"{name}.exe", version)


def _sum(exe, version):
    """Its checksum goes beside it."""
    Path(f"{exe}.sha256").write_text(f"{hashlib.sha256(exe.read_bytes()).hexdigest()}  {exe.name}\n", "utf-8", newline="\n")
    print(f"dist/{exe.name}, version {version}, {exe.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    build_linux() if sys.platform == "linux" else build()
