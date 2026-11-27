"""Teach slot registry and handoff export helpers."""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime

from bumi_server_high.core.paths import DATA_DIR

TEACH_SLOTS_DATA = [
    {"index": 1, "name": "举手", "hint": "一只手抬起，一只手放下面，定格"},
    {"index": 2, "name": "请起立", "hint": "一只手抬起抬两下"},
    {"index": 3, "name": "请上前来", "hint": "手肘朝外手心向里，手臂弯曲两次"},
    {"index": 4, "name": "停止", "hint": "单手向前伸"},
    {"index": 5, "name": "我不知道", "hint": "双手摊开"},
    {"index": 6, "name": "拥抱", "hint": "双臂打开（不做实际抱人）"},
    {"index": 7, "name": "碰拳", "hint": "右手向前碰拳"},
    {"index": 8, "name": "抱起物品", "hint": "双手手肘向外，小臂相对"},
    {"index": 9, "name": "向你保证", "hint": "一只手放到胸口，点两下"},
    {"index": 10, "name": "请看左边", "hint": "右手向右上角伸"},
    {"index": 11, "name": "小手背后", "hint": "双手背后，示意坐好"},
    {"index": 12, "name": "大家好再见", "hint": "双手向上举，来回摆动"},
    {"index": 13, "name": "自我介绍", "hint": "双手放到胸前，来回摆动两次"},
    {"index": 14, "name": "你真棒", "hint": "双手弯曲向前伸，重复两次"},
    {"index": 15, "name": "请来这里", "hint": "右手向右下角伸"},
    {"index": 16, "name": "请看右边", "hint": "左手向左上角伸"},
    {"index": 17, "name": "鼓掌", "hint": "双手相击"},
    {"index": 18, "name": "不可以错误", "hint": "一只手抬起左右摆动"},
    {"index": 19, "name": "请看这里", "hint": "双手由内向外打开"},
    {"index": 20, "name": "听声音", "hint": "一只手放到耳朵边"},
    {"index": 21, "name": "请安静坐下", "hint": "双手掌心向下缓慢下压"},
    {"index": 22, "name": "双手交叉胸前", "hint": "双臂在胸前交叉定格"},
    {"index": 23, "name": "双手外展", "hint": "双手由胸前慢慢向外展开"},
    {"index": 24, "name": "单手加油", "hint": "单手向下做加油"},
    {"index": 25, "name": "摸脑袋", "hint": "单手摸头思考"},
    {"index": 26, "name": "双手叠放身前", "hint": "双手叠放身前示意坐好"},
    {"index": 27, "name": "指向老师", "hint": "抬臂指向教师方向"},
    {"index": 28, "name": "双手捂眼", "hint": "双手捂住眼睛再放开"},
    {"index": 29, "name": "单手禁止摆手", "hint": "单手左右摆动表示不可以"},
    {"index": 30, "name": "认真观察委屈", "hint": "略低头双手前伸观察"},
    {"index": 31, "name": "双手加油", "hint": "双手加油可循环"},
]

COURSE_HINTS = {
    "tank_robot": {
        "path": "C:/course/第7册示范课/坦克机器人",
        "usedIndexes": [1, 6, 7, 11, 14, 17, 19, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31],
        "features": ["sequence", "lockPage", "waypointConfirm", "preclass", "overlayAudio"],
        "mapping": [
            {"pageHint": "P1开场四连", "teachIndex": "22-24+swing", "ppt": "交叉/外展/加油"},
            {"pageHint": "P2-3/16指屏", "teachIndex": 19, "ppt": "请看这里"},
            {"pageHint": "P4问答锁1分钟", "teachIndex": 25, "ppt": "摸脑袋+31"},
            {"pageHint": "P6音后小手背后", "teachIndex": 11, "ppt": "小手背后"},
            {"pageHint": "P10捂眼", "teachIndex": 28, "ppt": "双手捂眼"},
            {"pageHint": "P13锁10分钟", "teachIndex": 19, "ppt": "指作品+v13"},
            {"pageHint": "P18巡场", "teachIndex": 31, "ppt": "双手加油"},
            {"pageHint": "P22拥抱", "teachIndex": 6, "ppt": "拥抱"},
            {"pageHint": "作品做好了", "teachIndex": 14, "ppt": "你真棒"},
        ],
        "opsGuide": "C:/course/第7册示范课/坦克机器人/录制人员操作规范.md",
        "waypoints": "C:/course/第7册示范课/坦克机器人/waypoints.md",
        "preclass": "C:/course/第7册示范课/坦克机器人/preclass.json",
    }
}


def _desktop_dir():
    home = os.path.expanduser("~")
    desk = os.path.join(home, "Desktop")
    if os.path.isdir(desk):
        return desk
    # Chinese Windows
    desk_cn = os.path.join(home, "桌面")
    if os.path.isdir(desk_cn):
        return desk_cn
    return home


def _teach_handoff_dirs():
    root = os.path.join(DATA_DIR, "teach_handoff")
    latest = os.path.join(root, "最新")
    archive = os.path.join(root, "archive")
    desktop_copy = os.path.join(_desktop_dir(), "小布米示教交付_最新")
    return root, latest, archive, desktop_copy


def _write_teach_handoff(status_map, meta):
    import json
    import shutil
    from datetime import datetime

    root, latest, archive, desktop_copy = _teach_handoff_dirs()
    os.makedirs(latest, exist_ok=True)
    os.makedirs(archive, exist_ok=True)

    slots_out = []
    passed = 0
    for s in TEACH_SLOTS_DATA:
        st = (status_map or {}).get(str(s["index"])) or (status_map or {}).get(s["index"]) or {}
        conf = st.get("confirmation_source") or (
            "robot_mode"
            if st.get("play_confirmed_by_robot") and st.get("save_confirmed_by_robot")
            else ("operator_manual" if st.get("verification_mode") == "manual_override" else "unverified")
        )
        row = {
            "index": s["index"],
            "name": s["name"],
            "hint": s["hint"],
            "saved": bool(st.get("saved") or st.get("save_confirmed_by_robot")),
            "played": bool(st.get("played") or st.get("play_confirmed_by_robot")),
            "passed": bool(st.get("passed")),
            "save_confirmed_by_robot": bool(st.get("save_confirmed_by_robot")),
            "play_confirmed_by_robot": bool(st.get("play_confirmed_by_robot")),
            "verification_mode": st.get("verification_mode"),
            "verified_by": st.get("verified_by"),
            "confirmation_source": conf,
            "updatedAt": st.get("updatedAt"),
        }
        if row["passed"]:
            passed += 1
        slots_out.append(row)

    registry = {
        "version": 1,
        "robot": "bumi",
        "source": "小布米动作视频.pptx",
        "slots": [{"index": s["index"], "name": s["name"], "hint": s["hint"], "ppt": s["index"]} for s in TEACH_SLOTS_DATA],
    }
    recording = {
        "version": 1,
        "robot": "bumi",
        "passedCount": passed,
        "total": len(TEACH_SLOTS_DATA),
        "slots": slots_out,
    }
    meta_out = {
        "version": 2,
        "exportedAt": datetime.now().isoformat(timespec="seconds"),
        "dataDir": DATA_DIR,
        "operator": (meta or {}).get("operator") or "",
        "robotName": (meta or {}).get("robotName") or "",
        "note": (meta or {}).get("note") or "",
        "software": "BumiServer teach workbench v3 (ledger)",
        "ignore_leg_gate": (meta or {}).get("ignore_leg_gate"),
        "hw_block_stand": (meta or {}).get("hw_block_stand"),
        "safety_bypass_used": bool((meta or {}).get("safety_bypass_used")),
        "ledger_note": "confirmation_source=robot_mode|operator_manual|unverified；本包不含机身示教轨迹文件",
    }
    readme = f"""# 小布米示教交付包（给 Cursor / 开发）

导出时间：{meta_out['exportedAt']}
操作员：{meta_out['operator'] or '（未填）'}
机身备注：{meta_out['robotName'] or '（未填）'}
已通过：{passed} / {len(TEACH_SLOTS_DATA)}
腿错门禁忽略：{meta_out.get('ignore_leg_gate')}
硬件拒起身：{meta_out.get('hw_block_stand')}
安全旁路留痕：{meta_out.get('safety_bypass_used')}

## 请 Cursor 做什么

1. 读取 `teach-recording-status.json`，优先信任 **confirmation_source=robot_mode** 且 **passed=true** 的槽。
2. `operator_manual` 表示人工签字通过（可能未完成机器人回放确认）。
3. 读取 `teach-index-registry.json` 作为台账（与 PPT 页码一致）。
4. 读取 `course-hints.json`，更新坦克课等 `courserobot.json` 的 `playteach` + `teachIndex`。
5. **不要**声称已支持「新机一键导入示教文件」（轨迹在机身槽；本包无二进制示教数据）。

## 工作人员已完成

- 在 `http://127.0.0.1:9550/teach` 按：开始 → 结束录制 → 保存 → 播放 → 通过
- 真动作在机器人本机示教槽；本目录是**服务端验收台账**

## 文件

- teach-index-registry.json
- teach-recording-status.json
- course-hints.json
- meta.json
"""

    files = {
        "README_给Cursor.md": readme,
        "teach-index-registry.json": json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        "teach-recording-status.json": json.dumps(recording, ensure_ascii=False, indent=2) + "\n",
        "course-hints.json": json.dumps(COURSE_HINTS, ensure_ascii=False, indent=2) + "\n",
        "meta.json": json.dumps(meta_out, ensure_ascii=False, indent=2) + "\n",
    }
    for name, content in files.items():
        with open(os.path.join(latest, name), "w", encoding="utf-8") as f:
            f.write(content)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_path = os.path.join(archive, f"teach_handoff_{stamp}.zip")
    try:
        import zipfile
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in files:
                zf.write(os.path.join(latest, name), arcname=name)
    except Exception:
        zip_path = ""

    # Desktop copy for staff
    try:
        if os.path.isdir(desktop_copy):
            shutil.rmtree(desktop_copy)
        shutil.copytree(latest, desktop_copy)
    except Exception as e:
        desktop_copy = f"(桌面复制失败: {e})"

    return {
        "ok": True,
        "passed": passed,
        "total": len(TEACH_SLOTS_DATA),
        "latestDir": latest,
        "desktopDir": desktop_copy,
        "zipPath": zip_path,
        "dataDir": DATA_DIR,
    }


