"""BumiServer High — thin service entry (Phase B)."""
from __future__ import annotations

import logging
import os
import socket
import sys
import threading


def _require_cyclonedds() -> None:
    """Fail fast with a usable hint when launched from base/conda without DDS."""
    try:
        import cyclonedds  # noqa: F401
    except ImportError:
        print(
            "ERROR: 缺少 cyclonedds。\n"
            "课堂 High 桥须用 Python 3.11 的 bumi 环境，不要用 (base)：\n"
            "  conda activate bumi\n"
            "  cd D:\\bumi\\bumi\n"
            "  python -m bumi_server_high.service\n"
            "或直接：\n"
            "  D:\\Anaconda\\envs\\bumi\\python.exe -m bumi_server_high.service\n"
            f"当前解释器: {sys.executable}",
            file=sys.stderr,
        )
        raise SystemExit(2) from None


_require_cyclonedds()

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
from bumi_server_high.core.constants import cmd_axes_len, ignore_leg_gate
from bumi_server_high.core.runtime_log import LOG_FILE
from bumi_server_high.core.server_config import apply_config_env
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

    cfg = apply_config_env()
    file_log = init_logger(
        "bumiserver",
        prefer_dir=r"C:\course\logs" if sys.platform == "win32" else None,
        extra=lambda line: None,
    )
    tq_log(f"BumiServer boot file_log={file_log} LOG_FILE={LOG_FILE} frozen={_is_frozen()}")
    tq_log(
        f"config mode={cfg.get('mode')} port={cfg.get('port')} "
        f"python_runtime={cfg.get('python_runtime')} "
        f"ignore_leg_gate={ignore_leg_gate()} "
        f"(env BUMI_IGNORE_LEG_GATE={os.environ.get('BUMI_IGNORE_LEG_GATE', '')!r})"
    )
    from bumi_server_high.core.hw_guard import hw_block_stand_enabled

    log.info(
        f"Safety: ignore_leg_gate={ignore_leg_gate()} "
        f"hw_block_stand={hw_block_stand_enabled()} "
        f"(yaml ignore={cfg.get('ignore_leg_gate')} "
        f"hw_block={cfg.get('hw_block_stand')}; "
        "临时旁路 POST /api/safety_bypass + reason)"
    )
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
        print("\nShutting down...")
    finally:
        if deps.bumi:
            deps.bumi.shutdown()


if __name__ == "__main__":
    main()
