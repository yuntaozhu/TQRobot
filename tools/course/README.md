# Bumi 课件管线（第 1 册试点）

## 单课流程（第 09 课望远镜）

```bat
REM Word→MD→courserobot.json
python d:\bumi\bumi\tools\course\run_lesson09.py

REM 推荐：从已生成好的参考课同步豆包 MP3（F:\课件\…\resource\voice）
python d:\bumi\bumi\tools\course\sync_voice_from_ref.py

REM 或有豆包 Key 时重新合成：
set DOUBAO_TTS_API_KEY=...
python d:\bumi\bumi\tools\course\generate_course_voice.py --lesson "F:\tqcourse\1册\第1册第09课望远镜"
```

产物：`courserobot.json`、`coursevoice.json`、`resource/voice/*.mp3`

## 双模式：本机开发 vs Pad

| 环境 | 课件来源 |
|------|----------|
| 本机 `npm run dev` / `electron:dev` | 内置 `tanqibot/public/tqcourse`（原模式） |
| Pad 安装包（`app.isPackaged`） | **`C:\course`**（如 `C:\course\第一册\...`） |

强制本机也读磁盘：`set TANQI_USE_DISK_COURSE=1`  
强制不用磁盘：`set TANQI_USE_DISK_COURSE=0`

Pad 目录约定：

```
C:\course\第一册\第1册第09课望远镜\courserobot.json
C:\course\第一册\第1册第09课望远镜\coursevoice.json
C:\course\第一册\第1册第09课望远镜\resource\...
```

播放 URL：`/courses/play/?book=第一册&lesson=第1册第09课望远镜`  
上课：连接小布米 → 课程页选课。

## Bumi 动作

仅 `swing|cheer|shake|tear|default`，见 `generate_courserobot_json.py` 映射。
