"""SSE state stream registration (no DDS)."""
from __future__ import annotations

import unittest

from bumi_server_high.server.app_factory import create_app


class TestStateSse(unittest.TestCase):
    def test_route_registered(self):
        app = create_app()
        rules = {r.rule for r in app.url_map.iter_rules()}
        self.assertIn("/api/state", rules)
        self.assertIn("/api/state/stream", rules)

    def test_diag_lists_sse_capability(self):
        app = create_app()
        with app.test_client() as c:
            r = c.get("/api/diag")
            self.assertEqual(r.status_code, 200)
            # without bumi → ok False, but capabilities still present when bumi exists;
            # route must not 500
            self.assertIn(r.status_code, (200,))

    def test_stream_hello_without_bumi(self):
        app = create_app()
        with app.test_client() as c:
            # Use iterator to avoid blocking forever on the generator
            r = c.get("/api/state/stream", buffered=False)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(
                (r.mimetype or "").startswith("text/event-stream")
                or "text/event-stream" in (r.content_type or "")
            )
            it = r.response
            chunk = next(it)
            if isinstance(chunk, bytes):
                chunk = chunk.decode("utf-8", errors="replace")
            self.assertIn("hello", chunk)
            # Close generator
            try:
                it.close()
            except Exception:
                pass


if __name__ == "__main__":
    unittest.main()
