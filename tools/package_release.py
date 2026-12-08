from pathlib import Path
from hashlib import sha256
import zipfile
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from filecompare import __version__

exe = ROOT / "dist" / f"FileCompare-{__version__}.exe"
assert exe.is_file(), "Build the executable first."
folder = ROOT / "release"
folder.mkdir(exist_ok=True)
archive = folder / f"FileCompare-{__version__}.zip"
usage = f"""文件比较 {__version__}

启动：解压后双击 FileCompare.exe，不需要安装 Python。

1. 添加旧版、新版文件；默认文件类型支持 .i、.inp，也可单独筛选这两种输入文件。
   按钮右侧箭头可以添加文件夹，也支持直接拖入。
2. 自动按整批文件名推断规则。xxx04_001 与 xxx11_001 等模式可结合整批编号配对。
   也可在主界面选择末尾 N 个字符、开头 N 个字符或完整文件名匹配。
   例如选末尾 3 个字符、不含扩展名，即可按 001、002 等字段配对。
   匹配设置可以预览提取字段，并选择是否要求扩展名相同。
3. 同一行是一组。左右可分别上下拖动；支持手动点选配对、解除、撤销。
4. 相似名称候选会显示“待确认”，点击结果选择对应文件。
5. 点击“开始比较”；双击一行查看独立差异窗口，可同时打开多组。
6. 黄色为修改，绿色为新增，红色为删除；变化文字进一步高亮。
7. F7 / Shift+F7 跳转差异；Ctrl+= / Ctrl+- 调整正文字号。
8. 比较选项可调整空白、大小写和文本编码；换行与编码变化单独提示。
9. 完成后可导出 HTML 报告。原文件保持只读。
10. 差异窗口滚动条旁的代码缩略图支持点击、拖动和滚轮定位，顶部可关闭。
11. 主界面右上角“设置”（Ctrl+,）集中调整匹配逻辑、比较选项、主题和阅读设置。
    支持浅色、深色、跟随系统、预设或自选强调色、正文字号与缩略图开关。
    “应用”立即保存；“保存”保存并关闭；“取消”放弃尚未应用的修改。
    “恢复本页默认”需要应用后生效；下次启动自动恢复设置。
12. 设置 → 系统集成可以添加或移除资源管理器右键菜单，无需管理员权限。
    鼠标右键点击旧版 → 文件比较：选为旧版；再右键新版 → 文件比较：作为新版比较。
    一次选中两个文件，鼠标右键 → 文件比较：比较选中文件，直接比较。
    也支持“发送到 → LocalTools 文件比较”。从 1.3.0 升级需再次点击“添加 / 更新右键菜单”。
    文件夹或多份文件按当前规则批量匹配。Windows 11 请打开“显示更多选项”。

examples/old 与 examples/new 是示例目录，可先导入体验。
建议每批约 20 组、单个文件约 100 KB。工具比较文本，不解析语言语义。
窗口保存打开时的配对与结果，外部修改文件后请重新比较。

项目源码采用 MIT License，见 LICENSE；第三方组件许可见 THIRD_PARTY_NOTICES.md。
"""
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as package:
    package.write(exe, "FileCompare/FileCompare.exe")
    package.writestr("FileCompare/使用说明.txt", usage.encode("utf-8-sig"))
    package.write(ROOT / "LICENSE", "FileCompare/LICENSE")
    package.write(ROOT / "THIRD_PARTY_NOTICES.md", "FileCompare/THIRD_PARTY_NOTICES.md")
    for file in sorted((ROOT / "examples").rglob("*")):
        if file.is_file() and "__pycache__" not in file.parts:
            package.write(file, "FileCompare/" + file.relative_to(ROOT).as_posix())
with zipfile.ZipFile(archive) as package:
    assert package.testzip() is None
(folder / "SHA256.txt").write_text(f"{sha256(exe.read_bytes()).hexdigest()}  {exe.name}\n{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n", encoding="ascii")
print(f"Portable package: {archive.name} ({archive.stat().st_size / 1024**2:.1f} MB)")
