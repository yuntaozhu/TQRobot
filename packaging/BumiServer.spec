# PyInstaller spec — run from repo root with conda env `bumi`:
#   conda run -n bumi pyinstaller packaging/BumiServer.spec

import os
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
CONDA = os.path.join(os.environ.get("CONDA_PREFIX", r"C:\Users\Bati\.conda\envs\bumi"))
LIBS = os.path.join(CONDA, "Lib", "site-packages", "cyclonedds.libs")

datas = [
    (os.path.join(ROOT, "scripts", "courseware.html"), "."),
    (os.path.join(ROOT, "scripts", "courseware_bridge.js"), "."),
    (os.path.join(ROOT, "scripts", "bumi_media.py"), "."),
    (os.path.join(ROOT, "scripts", "tq_logger.py"), "."),
    (os.path.join(ROOT, "bumi_control"), "bumi_control"),
]
if os.path.isdir(LIBS):
    datas.append((LIBS, "cyclonedds.libs"))

binaries = collect_dynamic_libs("cyclonedds")
hiddenimports = [
    "flask",
    "jinja2",
    "werkzeug",
    "click",
    "cyclonedds",
    "cyclonedds.domain",
    "cyclonedds.topic",
    "cyclonedds.pub",
    "cyclonedds.sub",
    "cyclonedds.qos",
    "cyclonedds.idl",
    "cyclonedds.idl.types",
    "cyclonedds.builtin",
    "cyclonedds.builtin_types",
    "cyclonedds._clayer",
    "bumi_control",
    "bumi_control.types",
    "bumi_control.controller",
    "bumi_media",
    "tq_logger",
]
for pkg in ("cyclonedds", "flask"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [os.path.join(ROOT, "scripts", "bumi_server.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BumiServer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="BumiServer",
)
