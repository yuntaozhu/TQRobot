"""Deprecated shim — routes call html_loader directly (Phase B7)."""
from __future__ import annotations

from bumi_server_high.teach.html_loader import get_teach_html

TEACH_HTML = get_teach_html  # callable; do not cache forever at import
