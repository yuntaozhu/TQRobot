#!/usr/bin/env python3
"""Rebuild home.html + teach_workbench.html — self-contained light industrial UI (no CDN)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "bumi_server_high" / "teach" / "static"

SHARED_CSS = r"""
:root {
  color-scheme: light;
  --ink: #14201c;
  --mute: #5c6b66;
  --paper: #f2f6f4;
  --line: #c9d6d0;
  --teal: #0f766e;
  --teal-deep: #0d5c56;
  --teal-soft: #ccfbf1;
  --ok: #15803d;
  --danger: #b91c1c;
  --warn: #a16207;
  --blue: #0284c7;
  --green: #15803d;
  --orange: #c2410c;
  --red: #b91c1c;
  --dim: #5c6b66;
  --text: #14201c;
  --card: #ffffff;
  --border: #c9d6d0;
  --font: "Segoe UI", "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif;
  --display: "Segoe UI Semibold", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
}
*, *::before, *::after { box-sizing: border-box; }
html, body { min-height: 100%; }
body {
  margin: 0;
  font-family: var(--font);
  color: var(--ink);
  background:
    radial-gradient(1200px 600px at 10% -10%, #d8f3ec 0%, transparent 55%),
    radial-gradient(900px 500px at 100% 0%, #e4eef8 0%, transparent 50%),
    linear-gradient(180deg, #f7faf8 0%, #eef3f0 100%);
  background-attachment: fixed;
  -webkit-font-smoothing: antialiased;
}
.bg-grid {
  background-image:
    linear-gradient(rgba(15,118,110,.05) 1px, transparent 1px),
    linear-gradient(90deg, rgba(15,118,110,.05) 1px, transparent 1px);
  background-size: 28px 28px;
}
a { color: var(--teal); }
code {
  font-family: ui-monospace, Consolas, monospace;
  background: var(--paper);
  padding: 1px 6px;
  border-radius: 6px;
  font-size: .92em;
}
.shell { width: min(960px, 100%); margin: 0 auto; padding: 0 16px; }
.shell-home {
  width: min(1120px, 100%);
  margin: 0 auto;
  padding: 16px 24px 32px;
  padding-top: max(16px, env(safe-area-inset-top));
  padding-bottom: max(28px, env(safe-area-inset-bottom));
}
.home-head {
  display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between;
  gap: 12px 24px; margin-bottom: 16px;
}
.brand-home { text-align: left; margin-bottom: 0; }
.brand-home .brand-title { font-size: 1.75rem; }
.home-grid { display: grid; gap: 16px; align-items: start; }
@media (min-width: 900px) {
  .home-grid { grid-template-columns: 1.05fr 1fr; }
}
.home-col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.home-panel {
  background: rgba(255,255,255,.78);
  border: 1px solid var(--line);
  border-radius: 18px;
  box-shadow: 0 12px 40px rgba(20,32,28,.06);
  padding: 16px;
}
@media (max-width: 640px) {
  .shell-home { padding: 12px 12px 28px; }
  .brand-home .brand-title { font-size: 1.4rem; }
}
.topbar {
  position: sticky; top: 0; z-index: 30;
  border-bottom: 1px solid rgba(201,214,208,.85);
  background: rgba(255,255,255,.82);
  backdrop-filter: blur(10px);
}
.topbar-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 12px 0; }
.brand { min-width: 0; flex: 1; }
.brand-title { font-family: var(--display); font-size: 1.15rem; font-weight: 700; letter-spacing: -.02em; }
.brand-title em { font-style: normal; color: var(--teal); }
.brand-sub { font-size: 12px; color: var(--mute); margin-top: 2px; }
.prog {
  border-radius: 999px; border: 1px solid rgba(15,118,110,.3);
  background: var(--teal-soft); color: var(--teal-deep);
  padding: 6px 12px; font-size: 13px; font-weight: 700;
}
.panel {
  background: rgba(255,255,255,.78);
  border: 1px solid var(--line);
  border-radius: 18px;
  box-shadow: 0 12px 40px rgba(20,32,28,.06);
  backdrop-filter: blur(10px);
  padding: 20px;
  margin: 0 0 16px;
}
.panel h2 {
  margin: 0;
  font-family: var(--display);
  font-size: 1rem;
  font-weight: 700;
}
.panel p.lead { margin: 8px 0 0; font-size: 14px; line-height: 1.6; color: var(--mute); }
.stack { display: flex; flex-direction: column; gap: 16px; padding: 20px 0 28px; }
.row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.grid-status {
  display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin-bottom: 8px;
}
@media (min-width: 640px) {
  .grid-status { grid-template-columns: repeat(5, 1fr); }
  .grid-status .wide { grid-column: auto; }
}
.grid-status .wide { grid-column: 1 / -1; }
@media (min-width: 640px) { .grid-status .wide { grid-column: auto; } }
.btn {
  border: 1px solid var(--line);
  background: #fff;
  color: var(--ink);
  border-radius: 12px;
  padding: 11px 14px;
  font-size: 14px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: transform .12s ease, background .12s ease, border-color .12s ease;
}
.btn:hover { border-color: var(--teal); }
.btn:active { transform: scale(.98); }
.btn:disabled { opacity: .42; cursor: not-allowed; pointer-events: none; }
.btn-primary { background: var(--teal); border-color: var(--teal-deep); color: #fff; }
.btn-primary:hover { background: var(--teal-deep); }
.btn-ok { background: var(--ok); border-color: #166534; color: #fff; }
.btn-danger { background: var(--danger); border-color: #991b1b; color: #fff; }
.stpill {
  background: rgba(255,255,255,.9);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 10px 12px;
  min-width: 0;
}
.stpill .k { font-size: 11px; color: var(--mute); letter-spacing: .04em; }
.stpill .v {
  font-size: 14px; font-weight: 800; margin-top: 2px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  font-family: var(--display);
}
.stpill.warn { border-color: #f59e0b; background: #fffbeb; }
.stpill.ok { border-color: #86efac; background: #f0fdf4; }
.gate {
  margin-top: 10px; font-size: 13px; font-weight: 700;
  padding: 10px 12px; border-radius: 12px;
  border: 1px solid var(--line); background: #fff;
}
.gate.ok { color: #166534; background: #f0fdf4; border-color: #86efac; }
.gate.bad { color: #991b1b; background: #fef2f2; border-color: #fecaca; }
#modeBusyBanner, #ddsBanner {
  display: none; margin-top: 8px; font-size: 13px; font-weight: 700;
  padding: 10px 12px; border-radius: 12px;
}
#modeBusyBanner { background: #fff7ed; border: 1px solid #fdba74; color: #9a3412; }
#ddsBanner { background: #eff6ff; border: 1px solid #93c5fd; color: #1e3a8a; }
#resetGuide {
  display: none; margin-top: 12px; padding: 14px; border-radius: 14px;
  background: #fef2f2; border: 1px solid #fecaca; color: #7f1d1d;
  font-size: 13px; line-height: 1.55;
}
.preflight { font-size: 13px; color: var(--mute); line-height: 1.7; margin: 12px 0 0; padding-left: 1.1rem; }
.preflight li.ok { color: var(--ok); }
.preflight li.bad { color: var(--danger); font-weight: 700; }
.preflight li.warn { color: var(--warn); }
.work {
  display: grid; gap: 24px; margin-top: 20px;
}
@media (min-width: 900px) {
  .work { grid-template-columns: 1.25fr .75fr; align-items: start; }
}
.slot-title { font-family: var(--display); font-size: 1.85rem; font-weight: 700; letter-spacing: -.02em; }
.slot-meta { margin-top: 4px; font-size: 13px; color: var(--mute); }
.steps { list-style: none; margin: 18px 0 0; padding: 0; display: grid; gap: 8px; }
.steps li {
  display: flex; gap: 12px; align-items: flex-start;
  border: 1px solid var(--line); background: rgba(255,255,255,.7);
  border-radius: 12px; padding: 10px 12px; font-size: 13px; color: var(--mute);
}
.steps b {
  font-family: var(--display); color: var(--teal); font-size: 14px; min-width: 1.1rem;
}
.act-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.act-grid .span2 { grid-column: 1 / -1; }
.slot-grid {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 12px;
}
@media (min-width: 520px) { .slot-grid { grid-template-columns: repeat(5, 1fr); } }
@media (min-width: 760px) { .slot-grid { grid-template-columns: repeat(7, 1fr); } }
.slot {
  border: 1px solid var(--line); border-radius: 12px; padding: 10px 6px;
  text-align: center; font-size: 11px; cursor: pointer; background: #fff;
  transition: border-color .12s, transform .12s;
}
.slot:hover { border-color: var(--teal); }
.slot .i { font-weight: 800; color: var(--teal); font-family: var(--display); }
.slot.cur { outline: 2px solid var(--teal); outline-offset: 1px; }
.slot.passed { background: #f0fdf4; border-color: #86efac; }
.slot.saved { background: #fffbeb; border-color: #fcd34d; }
.form-grid { display: grid; gap: 12px; margin-top: 12px; }
@media (min-width: 560px) { .form-grid { grid-template-columns: 1fr 1fr; } }
.form-grid label { display: block; font-size: 12px; font-weight: 600; color: var(--mute); margin-bottom: 4px; }
.form-grid input {
  width: 100%; border: 1px solid var(--line); border-radius: 12px;
  padding: 10px 12px; font: inherit; background: #fff;
}
.path { margin-top: 12px; font-size: 14px; font-weight: 600; color: var(--ok); }
.log {
  max-height: 200px; overflow: auto; font-size: 12px;
  font-family: ui-monospace, Consolas, monospace;
  background: #14201c; color: #d7e5df; border-radius: 14px; padding: 12px;
}
.log-label {
  font-size: 11px; font-weight: 700; letter-spacing: .08em;
  text-transform: uppercase; color: var(--mute); margin-bottom: 8px;
}
.modal {
  display: none; position: fixed; inset: 0; background: rgba(20,32,28,.55);
  z-index: 99; align-items: center; justify-content: center; padding: 16px;
}
.modal.on { display: flex; }
.modal .box {
  background: #fff; border: 1px solid #fecaca; border-radius: 18px;
  padding: 22px; max-width: 360px; width: 100%; text-align: center;
  box-shadow: 0 20px 50px rgba(0,0,0,.15);
}
.modal .box h2 { margin: 0 0 8px; font-family: var(--display); font-size: 1.1rem; color: var(--danger); }
.modal .acts { display: flex; gap: 10px; justify-content: center; margin-top: 14px; }
.modal .yes, .modal .no {
  border: none; border-radius: 12px; padding: 10px 16px; font-weight: 700; cursor: pointer; font-family: inherit;
}
.modal .yes { background: var(--danger); color: #fff; }
.modal .no { background: #eef3f0; color: var(--ink); }
.section-label {
  font-size: 11px; font-weight: 700; letter-spacing: .08em;
  text-transform: uppercase; color: var(--mute); margin: 0 0 8px;
}
.teach-cta {
  display: block; margin: 0 0 14px; padding: 16px;
  border-radius: 16px; text-decoration: none; color: #fff;
  background: linear-gradient(135deg, var(--teal), var(--teal-deep));
  border: 1px solid var(--teal); box-shadow: 0 12px 40px rgba(20,32,28,.08);
}
.teach-cta strong { display: block; font-family: var(--display); font-size: 1rem; }
.teach-cta span { display: block; margin-top: 4px; font-size: 12px; opacity: .9; }
.scard {
  background: rgba(255,255,255,.9); border: 1px solid var(--line);
  border-radius: 14px; padding: 12px 8px; text-align: center; min-height: 72px;
}
.scard .v {
  font-size: 18px; font-weight: 800; font-family: var(--display);
  line-height: 1.2; white-space: pre-line;
}
.scard .l { font-size: 11px; color: var(--mute); margin-top: 4px; }
.sconnected .v, .smode1 .v { color: var(--ok); }
.smode26 .v, .sbatt-low .v { color: var(--danger); }
.sbar { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 12px; }
.imu {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px;
  margin-bottom: 12px; text-align: center; font-size: 12px; color: var(--mute);
}
.imu .i {
  border: 1px solid var(--line); background: rgba(255,255,255,.8);
  border-radius: 12px; padding: 8px;
}
.imu .val { margin-top: 4px; font-weight: 600; color: var(--ink); font-size: 12px; }
.param {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  border: 1px solid var(--line); background: rgba(255,255,255,.8);
  border-radius: 16px; padding: 12px; margin-bottom: 14px; font-size: 13px;
}
.param label { color: var(--mute); }
.param input[type=range] { flex: 1; min-width: 100px; accent-color: var(--teal); }
.param .pv { width: 32px; text-align: center; font-weight: 700; }
.conn-bar {
  display: flex; align-items: center; gap: 12px;
  background: rgba(255,255,255,.85); border: 1px solid var(--line);
  border-radius: 16px; padding: 12px 14px; margin-bottom: 12px;
}
.conn-dot { width: 12px; height: 12px; border-radius: 999px; background: #94a3b8; flex-shrink: 0; }
.conn-dot.off { background: #94a3b8; }
.conn-dot.robot { background: var(--ok); box-shadow: 0 0 0 4px rgba(21,128,61,.18); }
.conn-dot.http-only { background: var(--warn); box-shadow: 0 0 0 4px rgba(161,98,7,.15); }
.conn-dot.lost { background: var(--danger); box-shadow: 0 0 0 4px rgba(185,28,28,.15); }
.conn-info { flex: 1; min-width: 0; }
.conn-info .ci-title, #conn-title { font-size: 13px; font-weight: 700; }
.conn-info .ci-sub, #conn-sub {
  font-size: 12px; color: var(--mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.conn-time, #conn-time { font-size: 12px; color: var(--mute); flex-shrink: 0; }
.sec { margin-bottom: 16px; }
.btns { display: grid; gap: 8px; }
.btns.col2 { grid-template-columns: 1fr 1fr; }
.btns.col3 { grid-template-columns: 1fr 1fr 1fr; }
.btn-pad, .btn.system, .btn.walk, .btn.danger, .btn.preset, .btn.teach {
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px;
  min-height: 68px; border-radius: 14px; border: 1px solid var(--line); background: #fff;
  font-weight: 600; cursor: pointer; font-family: inherit; transition: .12s; padding: 10px;
}
.btn-pad:active, .btn.system:active, .btn.walk:active, .btn.danger:active, .btn.preset:active { transform: scale(.97); }
.btn-pad:disabled, .btn:disabled { opacity: .4; pointer-events: none; }
.btn-pad .nm, .btn .nm { font-size: 13px; }
.btn-pad .ic, .btn .ic { display: none; }
.btn.system, .btn-pad.system { border-color: #94a3b8; }
.btn.walk, .btn-pad.walk { border-color: #38bdf8; background: #f0f9ff; }
.btn.danger, .btn-pad.danger { border-color: #fca5a5; background: #fef2f2; color: var(--ink); }
.btn.preset, .btn-pad.preset { border-color: #99f6e4; background: #f0fdfa; }
.btn.teach, .btn-pad.teach { border-color: var(--teal); background: var(--teal-soft); text-decoration: none; color: var(--ink); }
.teach-box {
  border: 1px solid rgba(15,118,110,.35); background: rgba(204,251,241,.45);
  border-radius: 16px; padding: 12px;
}
.teach-hint { font-size: 12px; color: var(--mute); line-height: 1.5; margin-bottom: 10px; }
.llm { display: flex; gap: 8px; margin-bottom: 6px; }
.llm input {
  flex: 1; background: #fff; border: 1px solid var(--line); border-radius: 14px;
  padding: 12px 14px; font-size: 15px; outline: none; font-family: inherit;
}
.llm input:focus { border-color: var(--teal); }
.llm button {
  background: var(--teal); color: #fff; border: none; border-radius: 14px;
  padding: 12px 18px; font-size: 15px; font-weight: 700; cursor: pointer; font-family: inherit;
}
.llm-hint { text-align: center; font-size: 11px; color: var(--mute); margin-bottom: 14px; }
.foot { text-align: center; font-size: 11px; color: var(--mute); }
.foot a { color: var(--teal); }
.log-bar { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 4px; }
.log-bar .btn { flex: 1; min-width: 140px; min-height: auto; }
@keyframes modeFlash { 0% { filter: brightness(1.25); } 100% { filter: brightness(1); } }
.mode-changed { animation: modeFlash .4s ease-out; }
.link-quiet { font-size: 13px; font-weight: 600; color: var(--teal); text-decoration: none; }
.link-quiet:hover { text-decoration: underline; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.muted { color: var(--mute); font-size: 12px; }
"""


def extract_script(html: str) -> str:
    matches = list(re.finditer(r"<script>([\s\S]*?)</script>", html))
    if not matches:
        raise RuntimeError("no inline <script> found")
    best = max(matches, key=lambda m: len(m.group(1)))
    if len(best.group(1)) < 2000:
        raise RuntimeError("page logic script looks too small; abort rewrite")
    return best.group(0)


def head(title_block: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover"/>
{title_block}
<style>
{SHARED_CSS}
</style>
</head>
"""


TEACH_BODY = r"""
<body class="bg-grid">
<header class="topbar">
  <div class="shell">
    <div class="topbar-row">
      <a class="link-quiet" href="/" onclick="window.open('/','_blank');return false;">遥控器</a>
      <div class="brand">
        <div class="brand-title">Bumi <em>示教工作台</em></div>
        <div class="brand-sub">High 桥 · 课堂兼容 · v7</div>
      </div>
      <div id="prog" class="prog">已通过 0 / 31</div>
      <button class="btn btn-danger" onclick="estop()">急停</button>
    </div>
    <div class="grid-status">
      <div class="stpill" id="pillMode"><div class="k">模式</div><div class="v" id="stMode">—</div></div>
      <div class="stpill" id="pillPose"><div class="k">姿态</div><div class="v" id="stPose">—</div></div>
      <div class="stpill" id="pillBatt"><div class="k">电量</div><div class="v" id="stBatt">—</div></div>
      <div class="stpill" id="pillErr"><div class="k">臂错 / 腿错</div><div class="v" id="stErr">—</div></div>
      <div class="stpill wide" id="pillConn"><div class="k">连接</div><div class="v" id="stConn">—</div></div>
    </div>
    <div class="gate bad" id="gateMsg">等待状态…</div>
    <div id="modeBusyBanner">模式操作进行中…请稍候，勿连点准备 / 起身 / 就绪</div>
    <div id="ddsBanner">DDS 链路断开（无订阅者）…请确认只开一个 BumiServer，并等待重连后再操作</div>
  </div>
</header>

<main class="shell stack">
  <section class="panel">
    <h2>怎么录</h2>
    <p class="lead">
      独立窗口操作；课堂 tanqiBot 仍走同一 High 桥 <code>/api/cmd</code>。
      门禁：准备(1) + 站立 + 腿错&lt;10 才可开始/播放。腿错≥10 先关机断电复位。
      录动作只动手臂、脚不离地、≤2～3 秒。
    </p>
  </section>

  <section class="panel">
    <div class="panel-head">
      <h2>开录预检</h2>
      <span class="muted">自动刷新</span>
    </div>
    <ul class="preflight" id="preflightList"><li>等待状态…</li></ul>
    <div id="resetGuide">
      <b>须先复位清腿错</b><br/>
      1. 关机并断电（拔电池或按厂商流程彻底掉电）<br/>
      2. 等待约 30 秒后上电，确认顶栏腿错 &lt; 10<br/>
      3. 只开一个 BumiServer，刷新本页后再点「进入示教就绪」<br/>
      4. 若仍失败：点「复制全部日志」发给开发 / AI<br/>
      <span id="resetHintText"></span>
    </div>
  </section>

  <section class="panel">
    <div class="row">
      <button class="btn" onclick="prevSlot()">上一条</button>
      <button class="btn" onclick="nextSlot()">下一条</button>
      <button class="btn" onclick="jumpRequired()">跳到本课必录</button>
      <button class="btn btn-primary" id="btnTeachReady" data-mode-op="1" onclick="enterTeachReady()">进入示教就绪</button>
      <button class="btn" data-mode-op="1" onclick="doPrepare()">进入准备</button>
      <button class="btn" data-mode-op="1" onclick="softRecover()">软回准备</button>
      <button class="btn" data-mode-op="1" onclick="forceRecover()">扶稳强制回准备</button>
    </div>

    <div class="work">
      <div>
        <div class="slot-title" id="title">#11 小手背后</div>
        <div class="slot-meta" id="ppt">PPT 第 11 页</div>
        <div class="slot-meta" id="hint">要点：—</div>
        <ol class="steps">
          <li><b>0</b><span>点「进入示教就绪」→ 顶栏绿字允许后再录</span></li>
          <li><b>1</b><span>对照 PPT / 要点看清动作</span></li>
          <li><b>2</b><span>开始示教，拖手臂 ≤3 秒</span></li>
          <li><b>3</b><span>保存 → 等几秒 → 播放（勿连点）</span></li>
          <li><b>4</b><span>像则「本条通过」，进入下一条</span></li>
        </ol>
      </div>
      <div class="act-grid">
        <button class="btn btn-primary span2" id="btnStart" onclick="startTeach()">① 开始示教</button>
        <button class="btn btn-primary" id="btnSave" onclick="saveTeach()">② 保存</button>
        <button class="btn btn-primary" id="btnPlay" onclick="playTeach()">③ 播放</button>
        <button class="btn btn-ok span2" onclick="passTeach()">④ 本条通过</button>
        <button class="btn" onclick="failRerecord()">清勾选重录</button>
        <button class="btn btn-danger" onclick="estop()">急停</button>
      </div>
    </div>
  </section>

  <section class="panel">
    <h2>31 格清单</h2>
    <div class="slot-grid" id="grid"></div>
  </section>

  <section class="panel">
    <h2>交付</h2>
    <div class="form-grid">
      <div>
        <label for="operator">操作员</label>
        <input id="operator" placeholder="姓名"/>
      </div>
      <div>
        <label for="robotName">机身备注</label>
        <input id="robotName" placeholder="样机A / 教室1"/>
      </div>
    </div>
    <div class="row" style="margin-top:14px">
      <button class="btn btn-primary" onclick="exportHandoff()">导出交付包</button>
      <button class="btn" onclick="openHandoff()">打开交付目录</button>
      <button class="btn" onclick="copyPath()">复制桌面路径</button>
      <button class="btn" type="button" onclick="copyAllLogs()">复制全部日志</button>
      <button class="btn" type="button" onclick="downloadAllLogs()">下载全部日志</button>
    </div>
    <div class="path" id="outPath">交付路径将显示在这里</div>
  </section>

  <section class="panel">
    <div class="log-label">运行日志</div>
    <div class="log" id="log"></div>
  </section>
</main>

<div class="modal" id="modal"><div class="box">
  <h2>确认</h2>
  <p id="modal-msg"></p>
  <div class="acts"><button class="no" onclick="closeModal()">取消</button><button class="yes" id="modal-go">确认</button></div>
</div></div>
"""


HOME_BODY = r"""
<body class="bg-grid">
<div class="shell-home">
  <header class="home-head">
    <div class="brand-home">
      <div class="brand-title">Bumi <em>Control</em></div>
      <div class="brand-sub">HighController · 9550 · 电脑 / 平板</div>
    </div>
    <a href="/teach" target="_blank" rel="noopener" class="teach-cta" style="margin:0;min-width:240px;flex:0 1 320px"
      onclick="window.open('/teach','bumi_teach','noopener,noreferrer,width=1100,height=960');return false;">
      <strong>示教工作台</strong>
      <span>新窗口打开 · 本页继续看状态</span>
    </a>
  </header>

  <div id="modeBusyBanner">模式操作进行中（回准备/就绪）…请稍候，勿连点准备/起身</div>

  <div class="home-grid">
    <div class="home-col">
      <div class="conn-bar" id="conn-bar" style="margin:0">
        <div class="conn-dot off" id="conn-dot"></div>
        <div class="conn-info">
          <div class="ci-title" id="conn-title">搜索机器人...</div>
          <div class="ci-sub" id="conn-sub">等待 DDS 连接</div>
        </div>
        <div class="conn-time" id="conn-time">--:--:--</div>
      </div>

      <div class="home-panel">
        <div class="sbar" style="margin:0">
          <div class="scard" id="sc-mode"><div class="v">--</div><div class="l">Mode</div></div>
          <div class="scard" id="sc-batt"><div class="v">--%</div><div class="l">电量</div></div>
          <div class="scard" id="sc-pose"><div class="v">--</div><div class="l">姿态</div></div>
          <div class="scard" id="sc-err"><div class="v">--</div><div class="l">错误</div></div>
        </div>
        <div class="imu" style="margin:12px 0 0">
          <div class="i">加速度<div class="val" id="im-acc">--</div></div>
          <div class="i">角速度<div class="val" id="im-gyr">--</div></div>
          <div class="i">四元数<div class="val" id="im-quat">--</div></div>
        </div>
      </div>

      <div class="param" style="margin:0">
        <label>速度</label>
        <input type="range" id="ver" min="-1" max="1" step="0.05" value="0.3">
        <div class="pv" id="ver-v">0.3</div>
        <label>转向</label>
        <input type="range" id="hor" min="-1" max="1" step="0.05" value="0">
        <div class="pv" id="hor-v">0.0</div>
      </div>

      <div class="llm" style="margin:0">
        <input type="text" id="llm-in" placeholder="说「站起来」「挥手」「走路0.3」…"
          onkeydown="if(event.key==='Enter')llmSend()">
        <button onclick="llmSend()">发送</button>
      </div>
      <div class="llm-hint" style="margin:0;text-align:left">挥手 · 握手 · 欢呼 · 擦泪 · 起身 · 躺下 · 走路 · 舞蹈 · 停止 · 使能 · 准备 · 示教</div>

      <div class="home-panel">
        <div class="log-bar" style="margin:0 0 8px">
          <button class="btn system" type="button" onclick="copyAllLogs()"><span class="nm">复制全部日志</span></button>
          <button class="btn system" type="button" onclick="downloadAllLogs()"><span class="nm">下载全部日志</span></button>
        </div>
        <div class="log" id="log"></div>
        <div class="foot" style="margin-top:8px;text-align:left">
          <a href="/api/log/download">下载</a> ·
          <a href="/api/diag">/api/diag</a>
          <span id="log-meta"></span>
        </div>
      </div>
    </div>

    <div class="home-col">
      <section class="home-panel sec" style="margin:0">
        <div class="section-label">系统</div>
        <div class="btns col2">
          <button class="btn system" onclick="send('start',0,0)"><span class="nm">使能</span></button>
          <button class="btn system" data-mode-op="1" onclick="send('switch',0,0)"><span class="nm">准备</span></button>
          <button class="btn system" data-mode-op="1" onclick="recoverPrepare(false)" style="grid-column:1/-1"><span class="nm">软回准备</span></button>
          <button class="btn danger" data-mode-op="1" onclick="recoverPrepare(true)" style="grid-column:1/-1"><span class="nm">扶稳强制回准备</span></button>
          <button class="btn system" onclick="send('default',0,0)" style="grid-column:1/-1"><span class="nm">停止</span></button>
        </div>
      </section>

      <section class="home-panel sec" style="margin:0">
        <div class="section-label">运动 · 需确认</div>
        <div class="btns col2">
          <button class="btn walk" onclick="sendCaution('walk')"><span class="nm">走路</span></button>
          <button class="btn walk" onclick="sendCaution('run')"><span class="nm">跑步</span></button>
          <button class="btn danger" data-mode-op="1" onclick="sendCaution('falltostand')"><span class="nm">起身</span></button>
          <button class="btn danger" data-mode-op="1" onclick="sendCaution('standtofall')"><span class="nm">躺下</span></button>
          <button class="btn system" data-mode-op="1" onclick="recoverPrepare(false)" style="grid-column:1/-1"><span class="nm">站立准备 / 示教就绪</span></button>
        </div>
      </section>

      <section class="home-panel sec" style="margin:0">
        <div class="section-label">预设动作</div>
        <div class="btns col3">
          <button class="btn preset" onclick="sendCaution('swing')"><span class="nm">挥手</span></button>
          <button class="btn preset" onclick="sendCaution('shake')"><span class="nm">握手</span></button>
          <button class="btn preset" onclick="sendCaution('cheer')"><span class="nm">欢呼</span></button>
          <button class="btn preset" onclick="sendCaution('tear')"><span class="nm">擦泪</span></button>
          <button class="btn preset" onclick="sendCaution('dance')"><span class="nm">舞蹈1</span></button>
          <button class="btn preset" onclick="sendCaution('dance1')"><span class="nm">舞蹈2</span></button>
          <button class="btn preset" onclick="sendCaution('dance2')"><span class="nm">舞蹈3</span></button>
        </div>
      </section>

      <section class="home-panel sec" style="margin:0">
        <div class="section-label" style="color:var(--teal-deep)">示教</div>
        <div class="teach-box">
          <div class="teach-hint">示教在独立窗口打开；本页继续显示 Mode/姿态。仅准备(1)且站立时可录播。</div>
          <a class="btn teach" href="/teach" target="_blank" rel="noopener"
            onclick="window.open('/teach','bumi_teach','noopener,noreferrer,width=1100,height=960');return false;">
            <span class="nm">打开示教工作台</span>
          </a>
        </div>
      </section>
    </div>
  </div>
</div>

<div class="modal" id="modal">
  <div class="box">
    <h2>确认操作</h2>
    <p id="modal-msg"></p>
    <div class="acts">
      <button class="no" onclick="closeModal()">取消</button>
      <button class="yes" id="modal-go">确认</button>
    </div>
  </div>
</div>
"""


def main() -> None:
    teach_old = (STATIC / "teach_workbench.html").read_text(encoding="utf-8")
    home_old = (STATIC / "home.html").read_text(encoding="utf-8")
    teach_script = extract_script(teach_old)
    home_script = extract_script(home_old)

    teach_head = head(
        '<title>小布米示教录制工作台</title>\n'
        '<meta name="theme-color" content="#0f766e"/>'
    )
    home_head = head(
        '<title>Bumi Control</title>\n'
        '<meta name="apple-mobile-web-app-capable" content="yes"/>\n'
        '<meta name="apple-mobile-web-app-title" content="Bumi"/>\n'
        '<meta name="theme-color" content="#0f766e"/>\n'
        '<meta name="mobile-web-app-capable" content="yes"/>\n'
        '<link rel="manifest" href="/manifest.json"/>\n'
        '<link rel="apple-touch-icon" sizes="180x180" href="/icon-180.png"/>\n'
        '<link rel="icon" type="image/svg+xml" href="/icon.svg"/>'
    )

    teach_html = teach_head + TEACH_BODY + "\n" + teach_script + "\n</body>\n</html>\n"
    home_html = home_head + HOME_BODY + "\n" + home_script + "\n</body>\n</html>\n"

    (STATIC / "teach_workbench.html").write_text(teach_html, encoding="utf-8")
    (STATIC / "home.html").write_text(home_html, encoding="utf-8")
    print("wrote teach_workbench.html", len(teach_html), "cdn=", "cdn.tailwindcss.com" in teach_html)
    print("wrote home.html", len(home_html), "cdn=", "cdn.tailwindcss.com" in home_html)


if __name__ == "__main__":
    main()
