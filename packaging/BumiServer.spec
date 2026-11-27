# PyInstaller spec — run from repo root with conda env `bumi`:
#   packaging\rebuild_bumiserver.cmd
# Output: dist-autoip/BumiServer-High/BumiServer-High.exe

import os
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP_NAME = "BumiServer-High"
_conda_env = os.environ.get("CONDA_PREFIX") or os.environ.get("BUMI_CONDA_ENV")
if not _conda_env or not os.path.isdir(_conda_env):
    for _cand in (
        r"D:\Anaconda\envs\bumi",
        r"C:\Users\Bati\.conda\envs\bumi",
        os.path.join(os.path.expanduser("~"), ".conda", "envs", "bumi"),
    ):
        if os.path.isdir(_cand):
            _conda_env = _cand
            break
CONDA = _conda_env or r"D:\Anaconda\envs\bumi"
LIBS = os.path.join(CONDA, "Lib", "site-packages", "cyclonedds.libs")
print("BumiServer.spec CONDA =", CONDA, "APP_NAME =", APP_NAME)

datas = [
    (os.path.join(ROOT, "scripts", "courseware.html"), "."),
    (os.path.join(ROOT, "scripts", "courseware_bridge.js"), "."),
    (os.path.join(ROOT, "scripts", "bumi_media.py"), "."),
    (os.path.join(ROOT, "scripts", "tq_logger.py"), "."),
    (os.path.join(ROOT, "bumi_control"), "bumi_control"),
    (
        os.path.join(ROOT, "bumi_server_high", "teach", "static"),
        os.path.join("bumi_server_high", "teach", "static"),
    ),
    (
        os.path.join(ROOT, "bumi_server_high", "configs"),
        os.path.join("bumi_server_high", "configs"),
    ),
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
    # High package
    "bumi_server_high",
    "bumi_server_high.main",
    "bumi_server_high.service",
    "bumi_server_high.core.paths",
    "bumi_server_high.core.constants",
    "bumi_server_high.core.runtime_log",
    "bumi_server_high.core.server_config",
    "bumi_server_high.core.session_fsm",
    "bumi_server_high.core.cmd_debounce",
    "bumi_server_high.core.watchdog",
    "bumi_server_high.core.hw_guard",
    "bumi_server_high.core.leg_faults",
    "bumi_server_high.core.link_guard",
    "bumi_server_high.core.safety_bypass",
    "bumi_server_high.core.teach_pipeline",
    "bumi_server_high.backends.base",
    "bumi_server_high.backends.dds_high",
    "bumi_server_high.backends.dds_high_io",
    "bumi_server_high.backends.dds_high_mode",
    "bumi_server_high.backends.dds_high_state",
    "bumi_server_high.backends.dds_high_teach",
    "bumi_server_high.server.deps",
    "bumi_server_high.server.app_factory",
    "bumi_server_high.server.action_exec",
    "bumi_server_high.server.intent",
    "bumi_server_high.server.routes_state",
    "bumi_server_high.server.routes_cmd",
    "bumi_server_high.server.routes_media",
    "bumi_server_high.server.routes_static",
    "bumi_server_high.teach.home_ui",
    "bumi_server_high.teach.workbench_ui",
    "bumi_server_high.teach.html_loader",
    "bumi_server_high.teach.slots_handoff",
    "bumi_server_high.teach.ledger",
    "bumi_server_high.teach.routes",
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
    name=APP_NAME,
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
    name=APP_NAME,
)
