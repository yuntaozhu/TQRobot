#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
From F:\\tqcourse lesson .md (+ resource/) build courserobot.json for Bumi.

Fork of TQ-course-player generate_course_json.py with Bumi-safe actions.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Reuse parse helpers by copying essential pieces (keep self-contained).

MEDIA_RE = re.compile(r"@([^\s@\\]+)")
DURATION_RE = re.compile(r"\+(\d+)")
STAR_AUDIO_RE = re.compile(r"@([^@\s]+\.(?:mp3|wav))\\?\*(\d+)", re.I)
ROLLCALL_RE = re.compile(r"\{点名\}")
QUIZ_WORK_RE = re.compile(
    r"(今天我们)?(搭建了|搭了)(什么作品|哪两位动物朋友|哪.个.+)？"
)
GENERIC_QUIZ_END_RE = re.compile(r".+[？?]\s*$")

# Bumi classroom-safe cues only
BUMI_SAFE = {"swing", "cheer", "shake", "tear", "default"}


def normalize_raw(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\*", "*")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    return text


def load_lesson_text(lesson_dir: Path) -> tuple[str, str]:
    mds = sorted(
        p for p in lesson_dir.glob("*.md") if not p.name.startswith("_")
    )
    if mds:
        return mds[0].read_text(encoding="utf-8"), f"md:{mds[0].name}"

    for pattern in ("*.docx", "*.doc"):
        docs = sorted(lesson_dir.glob(pattern))
        docs = [p for p in docs if p.suffix.lower() in (".doc", ".docx")]
        if docs:
            import win32com.client  # type: ignore

            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            try:
                doc = word.Documents.Open(str(docs[0].resolve()), False, True)
                try:
                    return doc.Content.Text or "", f"word:{docs[0].name}"
                finally:
                    doc.Close(False)
            finally:
                word.Quit()
    raise FileNotFoundError(f"无 md/doc: {lesson_dir}")


def find_resource_dir(lesson_dir: Path) -> Path:
    res = lesson_dir / "resource"
    return res if res.is_dir() else lesson_dir


def resolve_media(name: str, res_dir: Path) -> str:
    base = Path(name.strip()).name
    return f"resource/{base}"


def lesson_title_from_folder(folder_name: str) -> str:
    m = re.search(r"第(\d+)册第0*(\d+)课(.+)", folder_name)
    if m:
        return f"第{int(m.group(2))}课 {m.group(3)}"
    return folder_name


def category_from_folder(folder_name: str, book_name: str) -> str:
    m = re.search(r"第(\d+)册", folder_name) or re.search(r"(\d+)册", book_name)
    if m:
        return f"第{m.group(1)}册"
    return book_name


def work_name_from_title(title: str) -> str:
    m = re.search(r"课\s*(.+)$", title)
    return m.group(1).strip() if m else title


def clean_speech(text: str) -> str:
    t = text
    t = STAR_AUDIO_RE.sub("", t)
    t = MEDIA_RE.sub("", t)
    t = DURATION_RE.sub("", t)
    t = ROLLCALL_RE.sub("请一位小朋友", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = t.replace(" ,", "，").strip(" ，。;；")
    if t and t[-1] not in "。！？…":
        if not t.endswith("？") and not t.endswith("?"):
            t += "。"
    return t


def map_legacy_action(legacy: str, image: str, has_rollcall: bool, text: str) -> dict:
    """Map old TQ-course-player actions → Bumi cue object."""
    on_enter = None
    on_complete = None
    legacy = legacy or ""

    if has_rollcall or "请一位小朋友" in (text or ""):
        on_enter = "cheer"
    elif "导入" in (image or "") or re.search(r"大家好|好朋友小布米|挥挥手|说再见", text or ""):
        on_enter = "swing"
    elif "点赞" in (image or "") or "分享" in (image or "") or "太棒" in (text or ""):
        on_enter = "cheer"
    elif "shake_head" in legacy or "nod_head" in legacy:
        on_enter = "shake"
    elif "wave_hand" in legacy or "raise_hand" in legacy:
        on_enter = "swing"
    elif "head_" in legacy:
        on_enter = None  # no head DOF — skip
    elif re.search(r"再见|课程结束", text or ""):
        on_enter = "swing"

    bumi: dict = {"ver": 0.3}
    if on_enter in BUMI_SAFE:
        bumi["onEnter"] = on_enter
    if on_complete in BUMI_SAFE:
        bumi["onComplete"] = on_complete
    return bumi


def default_legacy_action(image: str, has_rollcall: bool) -> str:
    if has_rollcall:
        return "raise_hand;sleep|1500;shake_head"
    if not image:
        return ""
    if "导入" in image:
        return "head_up;sleep|700;head_center"
    if "分享" in image or "点赞" in image:
        return "shake_head"
    return ""


def build_quiz_page(question: str, work_name: str, image: str, duration_ms: int) -> dict:
    q = question.strip()
    if not q.endswith("？") and not q.endswith("?"):
        q = q.rstrip("。.") + "？"

    options: list[str]
    correct = 0
    success = "答对啦，你听课真认真！"
    fail = f"不对哦，再想一想，我们今天搭的是{work_name}。"

    if re.search(r"搭建了什么作品|搭了什么作品", q):
        options = [work_name, "小房子", "大风车", "小汽车"]
    elif re.search(r"哪两位动物朋友|哪两个", q):
        options = [work_name, "大象和狮子", "小猫和小狗", "小鸟和青蛙"]
        fail = f"不对哦，再想一想，今天的朋友是{work_name}。"
    elif re.search(r"望远镜|看得更远|用来干什么", q):
        options = ["看远处", "吃饭", "睡觉", "画画"]
        fail = "不对哦，望远镜是用来看远处的。"
        success = "答对啦！望远镜能看远处。"
    else:
        options = [work_name, "小房子", "大风车", "小汽车"]

    return {
        "type": "互动题页",
        "text": q,
        "wait": True,
        "duration": max(duration_ms, 10000),
        "image": image or "resource/作品图.png",
        "question": q,
        "options": options,
        "correct": correct,
        "successText": success,
        "failText": fail,
        "bumi": {"onEnter": "swing", "ver": 0.3},
        "bumiOnCorrect": "cheer",
        "bumiOnWrong": "tear",
    }


def is_review_quiz_line(speech: str, passed_cleanup: bool) -> bool:
    if not speech:
        return False
    s = speech.strip()
    if not (s.endswith("？") or s.endswith("?")):
        return False
    if QUIZ_WORK_RE.search(s):
        return True
    if not passed_cleanup:
        return False
    if len(s) <= 40 and GENERIC_QUIZ_END_RE.match(s):
        skip_kw = ("准备好了吗", "你想改哪里", "愿意用一句话", "你认识它吗", "叫什么吗")
        if any(k in s for k in skip_kw):
            return False
        return True
    return False


def is_closing_narration(speech: str) -> bool:
    return bool(
        re.search(
            r"今天我们完成了|今天，我们认识了|回家后|课程结束了|小朋友们，再见",
            speech or "",
        )
    )


def parse_doc_to_pages(raw: str, res_dir: Path, work_name: str) -> list[dict]:
    text = normalize_raw(raw)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if len(lines) <= 1:
        parts = re.split(r"(?=@|\{点名\})", text)
        lines = [p.strip() for p in parts if p.strip()]

    pages: list[dict] = []
    cur: dict | None = None
    passed_cleanup = False

    def flush():
        nonlocal cur
        if cur is None:
            return
        speech = clean_speech(cur["raw_text"])
        if not speech and not cur.get("image"):
            cur = None
            return
        if not speech:
            speech = f"请看大屏幕，我们一起学习{work_name}。"

        if cur.get("force_quiz") or is_review_quiz_line(speech, passed_cleanup):
            pages.append(
                build_quiz_page(
                    speech,
                    work_name,
                    cur.get("image") or resolve_media("作品图.png", res_dir),
                    int(cur.get("duration_sec", 10)) * 1000,
                )
            )
            cur = None
            return

        image = cur.get("image", "") or (pages[-1].get("image", "") if pages else "")
        legacy = cur.get("action") or default_legacy_action(
            image, cur.get("has_rollcall", False)
        )
        bumi = map_legacy_action(
            legacy, image, cur.get("has_rollcall", False), speech
        )
        page = {
            "type": "讲解页",
            "text": speech,
            "wait": True,
            "duration": int(cur.get("duration_sec", 8)) * 1000,
            "image": image,
            "bumi": bumi,
        }
        if cur.get("audio"):
            page["audio"] = cur["audio"]
        # long activity: teacher completes
        if page["duration"] >= 60000:
            page["bumi"]["onComplete"] = page["bumi"].get("onComplete") or "swing"
        pages.append(page)
        cur = None

    for line in lines:
        if "整理零件" in line or "收零件" in line:
            passed_cleanup = True

        has_rollcall = bool(ROLLCALL_RE.search(line))
        medias = MEDIA_RE.findall(line)
        star_audios = STAR_AUDIO_RE.findall(line)
        durations = [int(x) for x in DURATION_RE.findall(line)]
        duration_sec = max(durations) if durations else None

        image = None
        audio = None
        for m in medias:
            low = m.lower()
            if low.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm")):
                image = resolve_media(m, res_dir)
            elif low.endswith((".mp3", ".wav", ".ogg")):
                audio = resolve_media(m, res_dir)
        for a, _times in star_audios:
            audio = resolve_media(a, res_dir)

        if has_rollcall:
            flush()
            cur = {
                "raw_text": line,
                "image": image
                or (pages[-1].get("image") if pages else "")
                or resolve_media("分享.png", res_dir),
                "audio": audio or "",
                "duration_sec": duration_sec or 30,
                "action": "raise_hand;sleep|1500;shake_head",
                "has_rollcall": True,
            }
            flush()
            continue

        if audio and not image and not clean_speech(line):
            if pages:
                pages[-1]["audio"] = audio
            elif cur is not None:
                cur["audio"] = audio
            continue

        tentative_speech = clean_speech(line)
        force_quiz = is_review_quiz_line(tentative_speech, passed_cleanup) and not is_closing_narration(
            tentative_speech
        )

        if force_quiz:
            flush()
            cur = {
                "raw_text": line,
                "image": image or resolve_media("作品图.png", res_dir),
                "audio": audio or "",
                "duration_sec": duration_sec or 10,
                "action": "",
                "force_quiz": True,
            }
            flush()
            continue

        if image and cur and cur.get("image") and image != cur.get("image"):
            flush()

        if cur is None:
            cur = {
                "raw_text": "",
                "image": image or "",
                "audio": audio or "",
                "duration_sec": duration_sec or 8,
                "action": default_legacy_action(image or "", False),
                "has_rollcall": False,
            }
        else:
            if image and not cur.get("image"):
                cur["image"] = image
            if audio:
                cur["audio"] = audio
            if duration_sec is not None:
                cur["duration_sec"] = max(cur.get("duration_sec", 8), duration_sec)
            if not cur.get("action"):
                cur["action"] = default_legacy_action(cur.get("image", ""), False)

        cur["raw_text"] = (cur["raw_text"] + " " + line).strip()

    flush()

    for p in pages:
        img = p.get("image", "")
        if img.lower().endswith(".mp4") and p.get("type") == "讲解页":
            if p["duration"] < 60000:
                p["duration"] = 0

    for p in pages:
        if p.get("type") != "讲解页":
            continue
        if is_closing_narration(p.get("text", "")):
            bumi = p.setdefault("bumi", {"ver": 0.3})
            bumi.setdefault("onEnter", "swing")

    if not any(p.get("type") == "互动题页" for p in pages):
        insert_at = len(pages)
        for i, p in enumerate(pages):
            if is_closing_narration(p.get("text", "")):
                insert_at = i
                break
        pages.insert(
            insert_at,
            build_quiz_page(
                "今天我们搭建了什么作品？",
                work_name,
                resolve_media("作品图.png", res_dir),
                10000,
            ),
        )

    return pages


def build_courserobot(lesson_dir: Path, book_name: str, raw_text: str) -> dict:
    title = lesson_title_from_folder(lesson_dir.name)
    work = work_name_from_title(title)
    res_dir = find_resource_dir(lesson_dir)
    pages = parse_doc_to_pages(raw_text, res_dir, work)

    cover = None
    for name in ("作品图.png", "导入.png", "零件.png"):
        rel = resolve_media(name, res_dir)
        if (lesson_dir / rel).exists():
            cover = rel
            break
    if cover is None:
        cover = "resource/作品图.png"

    book_num = "1"
    m = re.search(r"(\d+)", book_name)
    if m:
        book_num = m.group(1)

    return {
        "version": 1,
        "robot": "bumi",
        "book": book_num,
        "title": title,
        "category": category_from_folder(lesson_dir.name, book_name),
        "description": f"探奇 Bumi 互动课件：{title}",
        "coverPath": cover,
        "workName": work,
        "pages": pages,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"F:\tqcourse")
    ap.add_argument("--lesson", default="", help="single lesson dir")
    ap.add_argument("--book", default="1", help="book folder name filter, e.g. 1")
    args = ap.parse_args()

    lessons: list[tuple[str, Path]] = []
    if args.lesson:
        p = Path(args.lesson)
        book = p.parent.name
        lessons.append((book, p))
    else:
        root = Path(args.root)
        for book in sorted(root.iterdir()):
            if not book.is_dir():
                continue
            if args.book and args.book not in book.name:
                continue
            for lesson in sorted(book.iterdir()):
                if lesson.is_dir():
                    lessons.append((book.name, lesson))

    if not lessons:
        print("no lessons", file=sys.stderr)
        return 1

    ok = fail = 0
    for book_name, lesson_dir in lessons:
        try:
            raw, source = load_lesson_text(lesson_dir)
            course = build_courserobot(lesson_dir, book_name, raw)
            out = lesson_dir / "courserobot.json"
            out.write_text(
                json.dumps(course, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            n_quiz = sum(1 for p in course["pages"] if p.get("type") == "互动题页")
            n_act = sum(1 for p in course["pages"] if (p.get("bumi") or {}).get("onEnter"))
            print(
                f"OK {lesson_dir.name} src={source} pages={len(course['pages'])} "
                f"quiz={n_quiz} bumi_enter={n_act} -> {out.name}"
            )
            ok += 1
        except Exception as e:
            print(f"FAIL {lesson_dir}: {e}", file=sys.stderr)
            fail += 1
    print(f"Done ok={ok} fail={fail}")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
