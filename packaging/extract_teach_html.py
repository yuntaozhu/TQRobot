#!/usr/bin/env python3
"""Extract teach/home HTML from *.py string constants into static/*.html."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEACH = ROOT / "bumi_server_high" / "teach"
STATIC = TEACH / "static"


def extract(py_name: str, var: str, html_name: str) -> None:
    ls = (TEACH / py_name).read_text(encoding="utf-8").splitlines(keepends=True)
    start = next(i for i, l in enumerate(ls) if l.startswith(f'{var} = r"""'))
    first = ls[start]
    rest = first.split('r"""', 1)[1]
    if rest.rstrip("\r\n").endswith('"""'):
        body = rest.rstrip("\r\n")[:-3] + "\n"
    else:
        parts = [rest if rest.endswith("\n") else rest + "\n"]
        for j in range(start + 1, len(ls)):
            stripped = ls[j].rstrip("\r\n")
            if stripped == '"""':
                break
            if stripped.endswith('"""'):
                parts.append(stripped[:-3] + "\n")
                break
            parts.append(ls[j])
        body = "".join(parts)
    STATIC.mkdir(parents=True, exist_ok=True)
    out = STATIC / html_name
    out.write_text(body, encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size} bytes)")


def main() -> None:
    extract("home_ui.py", "UI_HTML", "home.html")
    extract("workbench_ui.py", "TEACH_HTML", "teach_workbench.html")

    loader = '''"""Load teach/home HTML from static files (source or frozen)."""
from __future__ import annotations

import os
from functools import lru_cache


def _static_dir() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


@lru_cache(maxsize=4)
def load_html(name: str) -> str:
    path = os.path.join(_static_dir(), name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def get_home_html() -> str:
    return load_html("home.html")


def get_teach_html() -> str:
    return load_html("teach_workbench.html")


# Back-compat aliases used by older imports
@property  # type: ignore[misc]
def _UI_HTML_prop():
    return get_home_html()


# Lazy module-level names for `from ... import UI_HTML`
def __getattr__(name: str):
    if name == "UI_HTML":
        return get_home_html()
    if name == "TEACH_HTML":
        return get_teach_html()
    raise AttributeError(name)
'''
    # Simpler: write home_ui.py and workbench_ui.py as thin loaders
    (TEACH / "home_ui.py").write_text(
        '"""Main remote UI — loaded from static/home.html."""\n'
        "from __future__ import annotations\n\n"
        "from bumi_server_high.teach.html_loader import get_home_html\n\n"
        "def __getattr__(name: str):\n"
        '    if name == "UI_HTML":\n'
        "        return get_home_html()\n"
        "    raise AttributeError(name)\n\n"
        "# Eager alias for star-imports / pyinstaller analysis\n"
        "UI_HTML = get_home_html()\n",
        encoding="utf-8",
    )
    (TEACH / "workbench_ui.py").write_text(
        '"""Teach workbench UI — loaded from static/teach_workbench.html."""\n'
        "from __future__ import annotations\n\n"
        "from bumi_server_high.teach.html_loader import get_teach_html\n\n"
        "def __getattr__(name: str):\n"
        '    if name == "TEACH_HTML":\n'
        "        return get_teach_html()\n"
        "    raise AttributeError(name)\n\n"
        "TEACH_HTML = get_teach_html()\n",
        encoding="utf-8",
    )
    (TEACH / "html_loader.py").write_text(
        '"""Load teach/home HTML from static files (source or frozen)."""\n'
        "from __future__ import annotations\n\n"
        "import os\n"
        "from functools import lru_cache\n\n\n"
        "def _static_dir() -> str:\n"
        '    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")\n\n\n'
        "@lru_cache(maxsize=4)\n"
        "def load_html(name: str) -> str:\n"
        "    path = os.path.join(_static_dir(), name)\n"
        '    with open(path, "r", encoding="utf-8") as f:\n'
        "        return f.read()\n\n\n"
        "def get_home_html() -> str:\n"
        '    return load_html("home.html")\n\n\n'
        "def get_teach_html() -> str:\n"
        '    return load_html("teach_workbench.html")\n',
        encoding="utf-8",
    )
    print("rewrote home_ui.py / workbench_ui.py / html_loader.py")


if __name__ == "__main__":
    main()
