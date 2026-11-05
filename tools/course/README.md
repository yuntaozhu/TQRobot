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

## 已有 MP3 只补清单（不重合成）

```bat
REM 1) 从 md 生成 courserobot.json
set PYTHONUTF8=1
python d:\bumi\bumi\tools\course\generate_courserobot_json.py --lesson "F:\tqcourse\1册\第1册第01课……"

REM 2) 挂已有 resource/voice/*.mp3 → coursevoice.json（不调豆包）
python d:\bumi\bumi\tools\course\link_coursevoice_from_mp3.py --root "F:\tqcourse\1册" --lessons 01-08
```

## 坦克课 overlay 叠加语音（与 coursevoice 同音色）

```bat
set DOUBAO_TTS_API_KEY=...
cd /d d:\bumi\bumi\tools\course
python generate_overlay_voice.py --force
REM 默认课目录 C:\course\第7册示范课\坦克机器人 ；语速 0（正常）
```

产物：`resource/overlay/*.mp3` + `overlay_manifest.json`；旧文件备份到 `_bak_时间戳/`。

## 门口欢迎语（M6）

与课件同音色（豆包天才童声），替换旧「昆御府」welcome.mp3：

```bat
set DOUBAO_TTS_API_KEY=...
python d:\bumi\bumi\tools\course\generate_welcome_voice.py --force
```

Pad 运行时也可合成：环境变量 `DOUBAO_TTS_API_KEY`，或 `%APPDATA%\tanqiBot\classroom.json` 的 `doubaoTtsApiKey`。

## Bumi 动作

仅 `swing|cheer|shake|tear|default`，见 `generate_courserobot_json.py` 映射。
