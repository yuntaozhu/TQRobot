"""Unified entry for BumiServer High."""
from __future__ import annotations

def main(argv=None):
    from bumi_server_high.service import main as _main
    return _main()

if __name__ == "__main__":
    main()
