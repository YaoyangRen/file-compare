from pathlib import Path
import pefile
import sys

ROOT = Path(__file__).resolve().parents[1]
package = ROOT / ".venv/Lib/site-packages/PySide6"
locations = [package, package.parent / "shiboken6", Path(sys.base_prefix), Path("C:/Windows/System32")]
cache = {}
for input_file in (package / "QtCore.pyd", package / "Qt6Core.dll", package / "pyside6.abi3.dll", package.parent / "shiboken6" / "Shiboken.pyd", package.parent / "shiboken6" / "shiboken6.abi3.dll"):
    if not input_file.exists():
        continue
    filename = input_file.name
    image = pefile.PE(str(input_file), max_symbol_exports=65536)
    for module in image.DIRECTORY_ENTRY_IMPORT:
        name = module.dll.decode()
        for location in locations:
            dll = location / name
            if not dll.exists():
                continue
            if dll not in cache:
                cache[dll] = {entry.name for entry in pefile.PE(str(dll), max_symbol_exports=65536).DIRECTORY_ENTRY_EXPORT.symbols}
            names = cache[dll]
            missing = [entry.name.decode() for entry in module.imports if entry.name and entry.name not in names]
            if missing:
                print(filename, name, str(location), "missing:", missing)
            break
