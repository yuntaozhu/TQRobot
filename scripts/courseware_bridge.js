/* Bumi courseware bridge — inject into tanqi.minervaedu.app when bumi_server.py is running.
   Maps lesson robotEvent.action (SWING/START/CHEER/DEFAULT/…) to POST /api/cmd
   and adds a floating action bar with the full ControlCmd enum.
*/
(function () {
  if (window.__bumiBridge) return;
  window.__bumiBridge = true;
  const HOSTS = [
    "http://127.0.0.1:9550",
    "http://localhost:9550",
  ];
  let BASE = HOSTS[0];
  const NAME = {
    walk: 0, swing: 1, shake: 2, cheer: 3, run: 4, start: 5, switch: 6,
    startteach: 7, saveteach: 8, playteach: 10, dance: 11, falltostand: 12,
    standtofall: 13, dance1: 14, dance2: 15, tear: 16, default: 17,
  };
  const LABEL = {
    0: "走路", 1: "挥手", 2: "握手", 3: "欢呼", 5: "使能", 6: "准备",
    7: "开始示教", 8: "保存示教", 10: "播放示教", 11: "舞蹈1", 12: "起身",
    13: "躺下", 14: "舞蹈2", 15: "舞蹈3", 16: "擦泪", 17: "停止",
  };
  function resolve(raw) {
    if (raw == null) return null;
    if (typeof raw === "number") return raw;
    const s = String(raw).trim().toLowerCase();
    if (s in NAME) return NAME[s];
    if (/^\d+$/.test(s)) return parseInt(s, 10);
    return null;
  }
  async function pickHost() {
    for (const h of HOSTS) {
      try {
        const r = await fetch(h + "/api/state", { signal: AbortSignal.timeout(1500) });
        if (r.ok) { BASE = h; return true; }
      } catch (e) {}
    }
    return false;
  }
  async function cmd(action, extra) {
    const id = resolve(action);
    const body = Object.assign({ action: id != null ? id : String(action), ver: 0.3, hor: 0 }, extra || {});
    const r = await fetch(BASE + "/api/cmd", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return r.json();
  }
  function toast(msg, ok) {
    st.textContent = msg;
    st.style.color = ok ? "#4caf50" : "#ff9800";
  }

  const bar = document.createElement("div");
  bar.id = "bumi-dock";
  bar.style.cssText = [
    "position:fixed;right:12px;bottom:88px;z-index:2147483647",
    "width:240px;max-height:70vh;overflow:auto",
    "background:#141428;color:#ccc;border:1px solid #252540;border-radius:14px",
    "padding:10px;font:12px/1.4 -apple-system,sans-serif",
    "box-shadow:0 8px 24px rgba(0,0,0,.45)",
  ].join(";");
  bar.innerHTML = '<div style="font-weight:700;color:#4fc3f7;margin-bottom:6px">小布米 · 课件动作</div>'
    + '<div id="bumi-st" style="font-size:11px;color:#888;margin-bottom:8px">连接中…</div>'
    + '<div id="bumi-btns" style="display:grid;grid-template-columns:1fr 1fr;gap:6px"></div>';
  document.body.appendChild(bar);
  const st = bar.querySelector("#bumi-st");
  const box = bar.querySelector("#bumi-btns");
  const order = [6, 1, 2, 3, 16, 17, 5, 0, 12, 13, 11, 14, 15, 7, 8, 10];
  order.forEach(function (id) {
    const b = document.createElement("button");
    b.textContent = id + " " + LABEL[id];
    b.style.cssText = "background:#1a1a2e;border:1px solid #333;color:#ddd;border-radius:8px;padding:8px 4px;cursor:pointer";
    b.onclick = async function () {
      try {
        const d = await cmd(id);
        toast((d.ok ? "已发 " : "失败 ") + LABEL[id] + " mode=" + (d.mode ?? "?"), d.ok);
      } catch (e) {
        toast("发不出：请先开 bumi_server.py", false);
      }
    };
    box.appendChild(b);
  });

  document.addEventListener("click", function (e) {
    const t = (e.target && (e.target.closest("button") || e.target));
    if (!t || !t.textContent) return;
    const txt = t.textContent.replace(/\s+/g, "");
    if (txt.indexOf("触发机器互动") >= 0 || txt.indexOf("开启体感判定") >= 0 || txt.indexOf("重新触发") >= 0) {
      const m = document.body.innerText.match(/\[\s*TASK:\s*([A-Za-z0-9_]+)/);
      if (m) {
        cmd(m[1]).then(function (d) {
          toast("课件触发 " + m[1] + " mode=" + (d.mode ?? "?"), d.ok);
        }).catch(function () {
          toast("课件触发失败：bumi_server 未开", false);
        });
      }
    }
  }, true);

  pickHost().then(function (ok) {
    if (!ok) { toast("未找到 127.0.0.1:9550，请先运行 bumi_server.py", false); return; }
    fetch(BASE + "/api/state").then(function (r) { return r.json(); }).then(function (s) {
      toast(s.connected ? ("已连接 Mode " + s.mode + " " + (s.mode_name || "")) : "服务在线，机器人离线", s.connected);
    });
  });
})();
