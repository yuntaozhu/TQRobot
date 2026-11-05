#!/usr/bin/env python3
"""Phase B: mechanical split of service.py into blueprints (behavior-preserving)."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SVC = ROOT / "bumi_server_high" / "service.py"
BAK = ROOT / "bumi_server_high" / "service.phase_a.bak.py"
SRV = ROOT / "bumi_server_high" / "server"
TEACH = ROOT / "bumi_server_high" / "teach"


def w(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not content.endswith("\n"):
        content += "\n"
    path.write_text(content, encoding="utf-8")
    print(f"  {path.relative_to(ROOT)} ({content.count(chr(10))} lines)")


def find(ls: list[str], needle: str, start: int = 0) -> int:
    for i in range(start, len(ls)):
        if needle in ls[i]:
            return i
    raise SystemExit(f"missing {needle!r}")


def replace_globals(src: str) -> str:
    """Map old module globals to deps.* — longest tokens first."""
    pairs = [
        ("_log_bundle_header()", "deps.log_bundle_header()"),
        ("_dds_cmd_ready()", "deps.dds_cmd_ready()"),
        ("_cmd_reader_count()", "deps.cmd_reader_count()"),
        ("_jog_halt()", "deps.jog_halt()"),
        ("_jog_start(", "deps.jog_start("),
        ("_stop_speak_locked()", "deps.stop_speak_locked()"),
        ("_play_mp3_file(", "deps.play_mp3_file("),
        ("_media_proxy_base()", "deps.media_proxy_base()"),
        ("_proxy_json(", "deps.proxy_json("),
        ("_speak_lock", "deps._speak_lock"),
        ("_speak_proc", "deps._speak_proc"),
        ("_speak_thread", "deps._speak_thread"),
        ("_jog_lock", "deps._jog_lock"),
        ("_jog_stop", "deps._jog_stop"),
        ("_jog_thread", "deps._jog_thread"),
        ("ZERO_AXES", "deps.ZERO_AXES"),
        ("parse_intent(", "parse_intent("),  # keep local import
    ]
    out = src
    for a, b in pairs:
        out = out.replace(a, b)
    # bumi token — word boundary-ish
    out = re.sub(r"(?<![\w.])bumi(?![\w])", "deps.bumi", out)
    # undo deps.deps
    out = out.replace("deps.deps.", "deps.")
    return out


def main() -> None:
    if not BAK.exists():
        shutil.copy2(SVC, BAK)
        print(f"backup -> {BAK.relative_to(ROOT)}")
    text = BAK.read_text(encoding="utf-8") if BAK.exists() else SVC.read_text(encoding="utf-8")
    # Prefer current service if bak is stale and larger? Use BAK as Phase A snapshot.
    if BAK.exists():
        text = BAK.read_text(encoding="utf-8")
    else:
        text = SVC.read_text(encoding="utf-8")

    ls = text.splitlines(keepends=True)

    i_bundle = find(ls, "def _log_bundle_header")
    i_app = find(ls, "app = Flask(__name__)")
    i_state = find(ls, '@app.route("/api/state")')
    i_cmd_reader = find(ls, "def _cmd_reader_count")
    i_zero = find(ls, "ZERO_AXES = {")
    i_speak_sec = find(ls, "# ── Classroom TTS")
    i_speak_route = find(ls, '@app.route("/api/speak"')
    i_jog_vars = find(ls, "_jog_lock = threading.Lock()")
    i_jog_route = find(ls, '@app.route("/api/jog"')
    i_intent = find(ls, "def parse_intent(")
    i_index = find(ls, '@app.route("/")')
    i_course = find(ls, '@app.route("/courseware")')
    i_port = find(ls, "def _port_occupied")
    i_main = find(ls, "# ── Main")

    # ----- deps.py: state + helpers extracted verbatim, renamed -----
    # Take: from ZERO_AXES through before speak route (speak helpers)
    # + jog helpers
    # + cmd_reader / dds_cmd_ready
    # + port helpers
    # + log_bundle_header rewritten to use module-level bumi

    helpers_cmd = "".join(ls[i_cmd_reader:i_zero])  # _cmd_reader + _dds_cmd_ready + maybe diag? NO — diag is before cmd_reader in file?

    # Order in Phase A bak:
    # bundle, flask app/cors, state routes, _cmd_reader, _dds, diag, actions, ZERO, speak helpers, speak routes..., jog helpers, jog/cmd routes, intent, pages, port, main

    # Actually after state routes comes _cmd_reader. diag is AFTER _dds_cmd_ready.
    # So i_cmd_reader to i_zero includes: _cmd_reader, _dds, diag routes, actions routes, ZERO line start
    # We only want helpers not routes from that span.

    diag_i = find(ls, '@app.route("/api/diag")')
    helpers_only = "".join(ls[i_cmd_reader:diag_i])  # _cmd_reader + _dds_cmd_ready
    zero_line = ls[i_zero]
    speak_helpers = "".join(ls[i_speak_sec:i_speak_route])
    jog_helpers = "".join(ls[i_jog_vars:i_jog_route])
    port_helpers = "".join(ls[i_port:i_main])
    bundle_fn = "".join(ls[i_bundle:i_app])

    # Rename private helpers to public names expected by replace_globals
    def rename_defs(s: str) -> str:
        s = s.replace("def _log_bundle_header", "def log_bundle_header")
        s = s.replace("def _cmd_reader_count", "def cmd_reader_count")
        s = s.replace("def _dds_cmd_ready", "def dds_cmd_ready")
        s = s.replace("def _jog_halt", "def jog_halt")
        s = s.replace("def _jog_start", "def jog_start")
        s = s.replace("def _stop_speak_locked", "def stop_speak_locked")
        s = s.replace("def _play_mp3_file", "def play_mp3_file")
        s = s.replace("def _media_proxy_base", "def media_proxy_base")
        s = s.replace("def _proxy_json", "def proxy_json")
        s = s.replace("def _port_occupied", "def port_occupied")
        s = s.replace("def _existing_server_hint", "def existing_server_hint")
        # internal calls inside helpers after rename
        s = s.replace("_cmd_reader_count()", "cmd_reader_count()")
        s = s.replace("_stop_speak_locked()", "stop_speak_locked()")
        s = s.replace("_jog_halt()", "jog_halt()")
        return s

    deps_body = (
        '"""Shared runtime state and helpers."""\n'
        "from __future__ import annotations\n\n"
        "import json\n"
        "import os\n"
        "import socket\n"
        "import subprocess\n"
        "import sys\n"
        "import threading\n"
        "import time\n"
        "import traceback\n"
        "import urllib.error\n"
        "import urllib.request\n"
        "from datetime import datetime\n"
        "from typing import Optional\n\n"
        "from flask import jsonify, request\n\n"
        "from bumi_control.types import pack_cmd_axes\n"
        "from bumi_server_high.backends.dds_high import BumiDDS\n"
        "from bumi_server_high.core.paths import LOCAL_IP, get_robot_media_player\n"
        "from bumi_server_high.core.runtime_log import LOG_FILE, _BOOT_TS, _read_log_file_text\n\n"
        "bumi: Optional[BumiDDS] = None\n\n"
        "CORS_ORIGINS = (\n"
        '    "https://tanqi.minervaedu.app",\n'
        '    "http://127.0.0.1:9550",\n'
        '    "http://localhost:9550",\n'
        ")\n\n"
        "_HTTP_LOG_SKIP = {\n"
        '    "/api/state", "/api/log", "/api/log/full", "/api/log/download",\n'
        '    "/api/robot_speak/status", "/api/diag",\n'
        "}\n\n"
        + rename_defs(bundle_fn)
        + "\n"
        + rename_defs(helpers_only)
        + "\n"
        + zero_line
        + "\n"
        + rename_defs(speak_helpers)
        + "\n"
        # media_proxy lives between speak routes in original — extract from speak_route..jog by scanning
        + rename_defs(jog_helpers)
        + "\n"
        + rename_defs(port_helpers)
    )
    # Fix log_bundle_header to not use undefined _cmd_reader_count after rename — already renamed
    w(SRV / "deps.py", deps_body)

    # Pull _media_proxy_base and _proxy_json from between speak and jog if present in bak
    media_proxy_chunk = ""
    try:
        i_mp = find(ls, "def _media_proxy_base")
        i_rs = find(ls, '@app.route("/api/robot_speak"')
        if i_mp < i_rs:
            # include proxy helpers only (through before robot_speak route)
            media_proxy_chunk = rename_defs("".join(ls[i_mp:i_rs]))
    except SystemExit:
        media_proxy_chunk = ""
    if media_proxy_chunk:
        deps_body = deps_body.rstrip() + "\n\n" + media_proxy_chunk
        w(SRV / "deps.py", deps_body)

    # ----- intent -----
    w(
        SRV / "intent.py",
        '"""Text intent parsing."""\nfrom __future__ import annotations\n\n'
        + "".join(ls[i_intent:i_index]),
    )

    def route_mod(name: str, start: int, end: int, extra_imports: str) -> None:
        body = "".join(ls[start:end])
        body = body.replace("@app.route(", "@bp.route(")
        body = replace_globals(body)
        # strip leftover helper defs that belong in deps
        lines = body.splitlines(keepends=True)
        out_lines = []
        skipping = False
        skip_names = (
            "def _cmd_reader_count",
            "def cmd_reader_count",
            "def _dds_cmd_ready",
            "def dds_cmd_ready",
            "def _jog_halt",
            "def jog_halt",
            "def _jog_start",
            "def jog_start",
            "def _stop_speak",
            "def stop_speak",
            "def _play_mp3",
            "def play_mp3",
            "def _media_proxy",
            "def media_proxy",
            "def _proxy_json",
            "def proxy_json",
            "def parse_intent",
            "_jog_lock",
            "_jog_stop",
            "_jog_thread",
            "_speak_lock",
            "_speak_proc",
            "_speak_thread",
            "ZERO_AXES",
        )
        for line in lines:
            if any(line.startswith(s) for s in skip_names):
                skipping = True
                continue
            if skipping:
                if line.startswith("@bp.route") or line.startswith("@app.route"):
                    skipping = False
                elif line.startswith("def ") and not line.startswith("def _"):
                    skipping = False
                elif line.startswith("def api_") or line.startswith("def index") or line.startswith("def teach") or line.startswith("def courseware") or line.startswith("def courseware_") or line.startswith("def manifest") or line.startswith("def icon_"):
                    skipping = False
                else:
                    # continue skip until dedent to column 0 non-empty that's a decorator or def api_
                    if line.startswith("@") or (line.startswith("def ") and "api_" in line):
                        skipping = False
                    else:
                        continue
            if skipping:
                continue
            out_lines.append(line)
        body = "".join(out_lines)
        w(
            SRV / name if not name.startswith("teach/") else TEACH / name.split("/", 1)[1],
            extra_imports + "\n" + body,
        )

    route_mod(
        "routes_state.py",
        i_state,
        i_cmd_reader,  # only state/log; then append diag/actions
        '"""State / log routes."""\n'
        "from __future__ import annotations\n\n"
        "import os\n"
        "import time\n\n"
        "from flask import Blueprint, Response, jsonify, request\n\n"
        "from bumi_server_high.core.runtime_log import (\n"
        "    LOG_FILE, LOG_RING_MAX, _BOOT_TS, _read_log_file_text,\n"
        ")\n"
        "from bumi_server_high.server import deps\n\n"
        "bp = Blueprint(\"state\", __name__)\n",
    )
    # append diag+actions to routes_state
    i_diag = find(ls, '@app.route("/api/diag")')
    extra = replace_globals("".join(ls[i_diag:i_zero]).replace("@app.route(", "@bp.route("))
    extra = extra.replace("ACTIONS", "ACTIONS")  # need import
    p = SRV / "routes_state.py"
    cur = p.read_text(encoding="utf-8")
    if "from bumi_server_high.core.constants import ACTIONS" not in cur:
        cur = cur.replace(
            "from bumi_server_high.server import deps",
            "from bumi_server_high.core.constants import ACTIONS\nfrom bumi_server_high.server import deps",
        )
    p.write_text(cur.rstrip() + "\n\n" + extra, encoding="utf-8")
    print("  patched routes_state with diag/actions")

    route_mod(
        "routes_media.py",
        i_speak_route,
        i_jog_vars,
        '"""Host / robot speak routes."""\n'
        "from __future__ import annotations\n\n"
        "import os\n"
        "import tempfile\n"
        "import threading\n"
        "import time\n"
        "import traceback\n\n"
        "from flask import Blueprint, jsonify, request\n\n"
        "from bumi_server_high.core.paths import (\n"
        "    get_robot_media_player, _MEDIA_IMPORT_ERR, tq_log, tq_log_path, tq_log_dir,\n"
        ")\n"
        "from bumi_server_high.server import deps\n\n"
        "bp = Blueprint(\"media\", __name__)\n",
    )

    route_mod(
        "routes_cmd.py",
        i_jog_route,
        i_intent,
        '"""Jog / cmd / recover / teach_ready / llm routes."""\n'
        "from __future__ import annotations\n\n"
        "import os\n\n"
        "from flask import Blueprint, jsonify, request\n\n"
        "from bumi_control import MODE_NAMES\n"
        "from bumi_control.types import pack_cmd_axes\n"
        "from bumi_server_high.core.constants import ACTIONS\n"
        "from bumi_server_high.core.paths import tq_log\n"
        "from bumi_server_high.server import deps\n"
        "from bumi_server_high.server.intent import parse_intent\n\n"
        "bp = Blueprint(\"cmd\", __name__)\n",
    )

    route_mod(
        "teach/routes.py",
        i_index,
        i_course,
        '"""Teach workbench + handoff."""\n'
        "from __future__ import annotations\n\n"
        "import json\n"
        "import os\n"
        "import sys\n\n"
        "from flask import Blueprint, jsonify, make_response, render_template_string, request\n\n"
        "from bumi_server_high.teach.home_ui import UI_HTML\n"
        "from bumi_server_high.teach.workbench_ui import TEACH_HTML\n"
        "from bumi_server_high.teach.slots_handoff import (\n"
        "    TEACH_SLOTS_DATA, _teach_handoff_dirs, _write_teach_handoff,\n"
        ")\n\n"
        "bp = Blueprint(\"teach\", __name__)\n",
    )

    route_mod(
        "routes_static.py",
        i_course,
        i_port,
        '"""Courseware / PWA assets."""\n'
        "from __future__ import annotations\n\n"
        "from flask import Blueprint, Response, jsonify, send_from_directory\n\n"
        "from bumi_server_high.core.paths import SCRIPTS_DIR\n\n"
        "bp = Blueprint(\"static_extra\", __name__)\n",
    )

    w(
        SRV / "app_factory.py",
        '''"""Flask app factory."""
from __future__ import annotations

from flask import Flask, request

from bumi_server_high.server import deps
from bumi_server_high.server.routes_cmd import bp as cmd_bp
from bumi_server_high.server.routes_media import bp as media_bp
from bumi_server_high.server.routes_state import bp as state_bp
from bumi_server_high.server.routes_static import bp as static_bp
from bumi_server_high.teach.routes import bp as teach_bp


def create_app() -> Flask:
    app = Flask(__name__)

    @app.before_request
    def _cors_preflight():
        if request.method == "OPTIONS":
            return ("", 204)

    @app.after_request
    def _cors_headers(resp):
        try:
            path = request.path or ""
            if (
                deps.bumi
                and path.startswith("/api/")
                and path not in deps._HTTP_LOG_SKIP
                and request.method != "OPTIONS"
            ):
                deps.bumi._add_log(f"HTTP {request.method} {path} → {resp.status_code}")
        except Exception:
            pass
        origin = request.headers.get("Origin", "")
        if (
            origin in deps.CORS_ORIGINS
            or origin.startswith("http://127.0.0.1:")
            or origin.startswith("http://localhost:")
        ):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
            resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp

    app.register_blueprint(state_bp)
    app.register_blueprint(cmd_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(static_bp)
    app.register_blueprint(teach_bp)
    return app
''',
    )

    w(
        SVC,
        '''"""BumiServer High — thin service entry (Phase B)."""
from __future__ import annotations

import logging
import os
import socket
import sys
import threading

from bumi_control.types import cmd_axes_len
from bumi_server_high.backends.dds_high import BumiDDS
from bumi_server_high.core.paths import (
    LOCAL_IP,
    ROBOT_IP,
    _MEDIA_IMPORT_ERR,
    _is_frozen,
    get_robot_media_player,
    init_logger,
    tq_log,
)
from bumi_server_high.core.runtime_log import LOG_FILE
from bumi_server_high.server import deps
from bumi_server_high.server.app_factory import create_app

app = create_app()


def main():
    import argparse

    p = argparse.ArgumentParser(description="Bumi Control Server v2.0")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=9550)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("bumi_server")

    file_log = init_logger(
        "bumiserver",
        prefer_dir=r"C:\\course\\logs" if sys.platform == "win32" else None,
        extra=lambda line: None,
    )
    tq_log(f"BumiServer boot file_log={file_log} LOG_FILE={LOG_FILE} frozen={_is_frozen()}")
    if get_robot_media_player:
        try:
            tq_log(f"robot_media status={get_robot_media_player().status()}")
        except Exception as e:
            tq_log(f"robot_media probe fail: {e}", "WARN")
    else:
        tq_log(f"robot_media unavailable: {_MEDIA_IMPORT_ERR}", "WARN")

    if deps.port_occupied(args.port):
        hint = deps.existing_server_hint(args.port)
        log.error(f"Port {args.port} already in use — {hint}")
        log.error("关掉所有 BumiServer 黑窗口，只开一个，然后刷新浏览器")
        tq_log(f"port {args.port} in use — {hint}", "ERROR")
        sys.exit(2)

    log.info(f"Log file: {LOG_FILE}")
    log.info("Diag: http://127.0.0.1:9550/api/diag")
    log.info(
        f"ControlCmd profile={'legacy-2axis' if cmd_axes_len()==2 else 'sdk-3.1.0-3axis'} "
        f"BUMI_CMD_AXES={os.environ.get('BUMI_CMD_AXES', '3')} "
        f"BUMI_CMD_PACK={os.environ.get('BUMI_CMD_PACK', 'z0x')}"
    )
    peers = os.environ.get("BUMI_DDS_PEERS", ROBOT_IP)
    if LOCAL_IP:
        log.info(f"DDS will bind {LOCAL_IP} → {peers}")
    else:
        log.error("No 192.168.55.x on this PC — connect VONETS WiFi first, then restart")

    log.info("Connecting to robot...")
    deps.bumi = BumiDDS()
    if not deps.bumi.init():
        log.error("DDS init FAILED — server runs HTTP-only")
    else:
        s = deps.bumi.get_state()
        log.info(f"OK! Mode={s['mode']}({s['mode_name']}) Batt={s['battery']}%")

    for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
        if not ip.startswith("127."):
            log.info(f"  Phone: http://{ip}:{args.port}")
    log.info(f"  PC:    http://localhost:{args.port}")
    log.info(f"  Courseware: http://localhost:{args.port}/courseware")

    if _is_frozen():
        import webbrowser
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}")).start()

    try:
        from werkzeug.serving import BaseWSGIServer
        BaseWSGIServer.allow_reuse_address = False
        app.run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print("\\nShutting down...")
    finally:
        if deps.bumi:
            deps.bumi.shutdown()


if __name__ == "__main__":
    main()
''',
    )
    # fix newline escape in service
    svc = SVC.read_text(encoding="utf-8")
    SVC.write_text(svc.replace('print("\\\\nShutting down...")', 'print("\\nShutting down...")'), encoding="utf-8")
    print("Phase B split done")


if __name__ == "__main__":
    main()
