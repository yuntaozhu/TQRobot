import os
import re
import zipfile

path = r"F:\wechatStorage\xwechat_files\wxid_p9n234u4aj0t21_800b\msg\file\2026-11\活动界面设置.pptx"
out = r"d:\bumi\bumi\tmp\activity_ui"
os.makedirs(out, exist_ok=True)

with zipfile.ZipFile(path) as z:
    for i in range(1, 5):
        xml = z.read(f"ppt/slides/slide{i}.xml").decode("utf-8", errors="ignore")
        m = re.search(r'descr="([^"]+)"', xml)
        print(i, m.group(1) if m else "?")
        data = z.read(f"ppt/media/image{i}.png")
        dest = os.path.join(out, f"slide{i}.png")
        with open(dest, "wb") as f:
            f.write(data)
        print("saved", dest, len(data))
