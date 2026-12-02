from hashlib import sha256
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
archive = CArchiveReader(str(ROOT / "dist/FileCompare.exe"))
source = ROOT / ".venv/Lib/site-packages"
for name in archive.toc:
    if name.lower().endswith(("qtcore.pyd", "qt6core.dll", "pyside6.abi3.dll", "shiboken6.abi3.dll", "msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")):
        data = archive.extract(name)
        actual = source / name.replace("\\", "/")
        print(name, "same as installed:", sha256(data).digest() == sha256(actual.read_bytes()).digest() if actual.exists() else "root runtime")
