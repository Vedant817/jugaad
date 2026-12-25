"""Vercel Python serverless entrypoint wrapping JUGAAD's stdlib HTTP handler."""
from __future__ import annotations

import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

os.environ.setdefault("JUGAAD_FIXTURES", str(ROOT / "fixtures"))
os.environ.setdefault("JUGAAD_DB", "/tmp/jugaad.db")

from jugaad.service import JugaadService, make_handler  # noqa: E402
from jugaad.store import Store  # noqa: E402

_STORE = Store(os.environ["JUGAAD_DB"])
_SERVICE = JugaadService(store=_STORE)
_InnerHandler = make_handler(_SERVICE)


class handler(_InnerHandler, BaseHTTPRequestHandler):  # noqa: N801
    """Explicit BaseHTTPRequestHandler subclass for Vercel Python detection."""

    def _restore_path(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/api/index.py", "/api/index"):
            qs = parse_qs(parsed.query, keep_blank_values=True)
            orig = qs.pop("__jg_path", None)
            if orig:
                target = orig[0] if orig[0].startswith("/") else f"/{orig[0]}"
                rest = urlencode(qs, doseq=True)
                self.path = f"{target}?{rest}" if rest else target
                return
            for header_name in ("x-forwarded-uri", "x-invoke-path", "x-matched-path"):
                hv = self.headers.get(header_name)
                if hv and hv not in ("/api/index.py", "/api/index"):
                    self.path = hv
                    return

    def do_GET(self) -> None:  # noqa: N802
        self._restore_path()
        super()._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._restore_path()
        super()._dispatch()

    def do_HEAD(self) -> None:  # noqa: N802
        self._restore_path()
        super()._dispatch()
