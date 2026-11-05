"""Deprecated shim — routes call html_loader directly (Phase B7)."""
from __future__ import annotations

from bumi_server_high.teach.html_loader import get_home_html

UI_HTML = get_home_html  # callable; do not cache forever at import
