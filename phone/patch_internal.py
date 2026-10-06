"""Patch cyclonedds internal.py for Android (Python 3.13)"""
import os

# 自动探测 python 版本目录
import glob
candidates = glob.glob("/data/data/com.termux/files/usr/lib/python*/site-packages/cyclonedds/internal.py")
print(f"找到 internal.py: {candidates}")

for internal_py in candidates:
    src = open(internal_py).read()
    if '"Android"' in src:
        print(f"  {internal_py}: 已 patch")
        continue
    # 找 "Darwin": [ 那段, 在前面插入 Android 条目
    old = '    "Darwin": [\n        _loader_wheel_gen([".dylibs"], ".dylib"),'
    new = ('    "Android": [\n'
           '        _loader_wheel_gen(["..", "cyclonedds.libs"], ".so"),\n'
           '        _loader_cyclonedds_home_gen(f"lib{os.sep}libddsc.so"),\n'
           '        _loader_on_path_gen("libddsc.so"),\n'
           '        _loader_install_path\n'
           '    ],\n'
           '    "Darwin": [\n'
           '        _loader_wheel_gen([".dylibs"], ".dylib"),')
    if old in src:
        src = src.replace(old, new)
        open(internal_py, "w").write(src)
        print(f"  {internal_py}: PATCHED")
    else:
        print(f"  {internal_py}: 未找到 Darwin 锚点")

print("done")
