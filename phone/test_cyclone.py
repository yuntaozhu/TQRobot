#!/data/data/com.termux/files/usr/bin/python3
"""测试 cyclonedds Python 包能否用新编译的 libddsc 0.11.0 import"""
import os, sys

H = "/data/data/com.termux/files/home"
os.environ["LD_LIBRARY_PATH"] = f"{H}/ci011/lib:" + os.environ.get("LD_LIBRARY_PATH", "")

# 1. patch internal.py 加 Android 支持 (如果还没加)
internal_py = "/data/data/com.termux/files/usr/lib/python3.14/site-packages/cyclonedds/internal.py"
src = open(internal_py).read()
if '"Android"' not in src:
    old = '    "Darwin": [\n        _loader_wheel_gen([".dylibs"], ".dylib"),'
    new = ('    "Android": [\n'
           '        _loader_wheel_gen(["..", "cyclonedds.libs"], ".so"),\n'
           '        _loader_cyclonedds_home_gen(f"lib{os.sep}libddsc.so"),\n'
           '        _loader_on_path_gen("libddsc.so"),\n'
           '        _loader_install_path\n'
           '    ],\n'
           '    "Darwin": [\n'
           '        _loader_wheel_gen([".dylibs"], ".dylib"),')
    src = src.replace(old, new)
    open(internal_py, "w").write(src)
    print("PATCHED internal.py (Android support)")
else:
    print("internal.py already patched")

# 2. 测试 import
try:
    import cyclonedds
    print(f"✅ cyclonedds import OK!")
    # 打印加载的 libddsc 路径
    from cyclonedds import internal as ci
    print(f"   libddsc: {ci._dll_handle._name if hasattr(ci, '_dll_handle') else 'loaded'}")
except Exception as e:
    print(f"❌ import FAILED: {e}")
    sys.exit(1)

# 3. 测试基本 DDS 类型
try:
    from cyclonedds.idl import IdlStruct
    from cyclonedds.idl.types import float64, int32, uint16, array
    from dataclasses import dataclass, field
    @dataclass
    class SetMode(IdlStruct, typename="RobotSetMode::SetMode"):
        mode: uint16 = 0
    print("✅ IDL 类型定义 OK")
except Exception as e:
    print(f"❌ IDL 失败: {e}")

print("=== 测试完成 ===")
