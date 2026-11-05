"""Courseware / PWA assets."""
from __future__ import annotations

from flask import Blueprint, Response, jsonify, send_from_directory

from bumi_server_high.core.paths import SCRIPTS_DIR

bp = Blueprint("static_extra", __name__)

@bp.route("/courseware")
def courseware():
    return send_from_directory(SCRIPTS_DIR, "courseware.html")


@bp.route("/bridge.js")
def courseware_bridge():
    resp = send_from_directory(SCRIPTS_DIR, "courseware_bridge.js")
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ═══ PWA Manifest + Icons ═══════════════════════════════════════════════

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1a1a3e"/>
      <stop offset="100%" stop-color="#0a0a14"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="40%" r="50%">
      <stop offset="0%" stop-color="#4fc3f7" stop-opacity="0.3"/>
      <stop offset="100%" stop-color="#4fc3f7" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <!-- bg -->
  <rect width="512" height="512" rx="100" fill="url(#bg)"/>
  <circle cx="256" cy="200" r="180" fill="url(#glow)"/>
  <!-- robot head -->
  <rect x="180" y="130" width="152" height="140" rx="28" fill="none" stroke="#4fc3f7" stroke-width="10"/>
  <!-- eyes -->
  <circle cx="228" cy="190" r="16" fill="#4fc3f7"/>
  <circle cx="284" cy="190" r="16" fill="#4fc3f7"/>
  <!-- mouth -->
  <rect x="226" y="220" width="60" height="6" rx="3" fill="#4fc3f7"/>
  <!-- antenna -->
  <line x1="256" y1="130" x2="256" y2="80" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
  <circle cx="256" cy="72" r="12" fill="#ec407a"/>
  <!-- body -->
  <rect x="210" y="280" width="92" height="100" rx="18" fill="none" stroke="#4fc3f7" stroke-width="8"/>
  <!-- arms (wave) -->
  <path d="M210 300 Q150 250 140 210" fill="none" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round">
    <animateTransform attributeName="transform" type="rotate" values="0 210 300;-20 210 300;0 210 300" dur="1.5s" repeatCount="indefinite"/>
  </path>
  <path d="M302 300 Q362 280 380 310" fill="none" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
  <!-- name -->
  <text x="256" y="440" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="52" font-weight="700">BUMI</text>
</svg>"""

ICON_180 = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 180">
  <defs>
    <linearGradient id="bg2" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1a1a3e"/><stop offset="100%" stop-color="#0a0a14"/>
    </linearGradient>
  </defs>
  <rect width="180" height="180" rx="36" fill="url(#bg2)"/>
  <circle cx="90" cy="70" r="60" fill="#4fc3f7" opacity="0.1"/>
  <rect x="62" y="42" width="56" height="50" rx="10" fill="none" stroke="#4fc3f7" stroke-width="3.5"/>
  <circle cx="78" cy="62" r="5.5" fill="#4fc3f7"/>
  <circle cx="102" cy="62" r="5.5" fill="#4fc3f7"/>
  <rect x="78" y="74" width="24" height="2.5" rx="1.2" fill="#4fc3f7"/>
  <line x1="90" y1="42" x2="90" y2="26" stroke="#4fc3f7" stroke-width="3" stroke-linecap="round"/>
  <circle cx="90" cy="22" r="4.5" fill="#ec407a"/>
  <rect x="72" y="98" width="36" height="36" rx="6" fill="none" stroke="#4fc3f7" stroke-width="3"/>
  <text x="90" y="161" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="18" font-weight="700">BUMI</text>
</svg>"""


@bp.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "Bumi Control",
        "short_name": "Bumi",
        "description": "Noetix Bumi Robot Controller",
        "start_url": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#0a0a14",
        "theme_color": "#0a0a14",
        "icons": [
            {"src": "/icon.svg", "sizes": "512x512", "type": "image/svg+xml", "purpose": "any maskable"},
            {"src": "/icon-180.png", "sizes": "180x180", "type": "image/svg+xml"},
        ]
    })


@bp.route("/icon.svg")
def icon_svg():
    from flask import Response
    return Response(ICON_SVG, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


@bp.route("/icon-180.png")
def icon_png():
    from flask import Response
    return Response(ICON_180, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


