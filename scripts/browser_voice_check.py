"""Repeatable opt-in headless browser QA check for JUGAAD's voice/UI workflow.

Modes
-----
* ``offline`` (default): Starts an isolated localhost ``JugaadService`` with a
  temporary SQLite store and an in-memory dispatcher, opens ``/`` in headless
  Chromium/Chrome/Edge over CDP, and verifies the full browser workflow using
  the offline ``fixture`` parser (zero live Sarvam calls):
  auto-compile -> Sunday ₹5,001 conflict -> unreadable-answer re-ask ->
  clarification resolve -> dry-run -> execute -> idempotent replay.
* ``live`` (opt-in, requires ``SARVAM_API_KEY``): Exercises the full browser
  voice pipeline with **synthetic** Bulbul TTS audio (unless ``--rule-audio`` /
  ``--answer-audio`` are supplied) and real browser file uploads:
  audio upload (``/transcribe``) -> editable transcript -> Sarvam 105B compile ->
  Sunday ₹5,001 conflict -> speak question (``/speak``) -> answer audio upload
  (``/transcribe``) -> resolve -> dry-run -> execute -> idempotent replay.

Security & isolation
--------------------
* Ephemeral localhost port + temporary SQLite DB + temporary Chrome profile.
* In-memory dispatcher only (no external side effects).
* ``SARVAM_API_KEY`` is kept solely inside the Python server process in memory
  and stripped from the browser child environment; never written to logs/DOM.
* No retries on Sarvam calls; call budget is enforced strictly.
* Only terminates the browser PID spawned by this process.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from jugaad.fixtures import load_schema
from jugaad.ir import Schema, semantic_fingerprint
from jugaad.runtime import evaluate
from jugaad.sarvam import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_STT_MODEL,
    DEFAULT_TTS_MODEL,
    MissingAPIKeyError,
    SarvamClient,
)
from jugaad.service import JugaadService, create_server
from jugaad.store import Store
from jugaad.verifier import Analysis, analyze

DEFAULT_RULE_TEXTS = (
    "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
    "Sunday ko kisi ke liye notification nahi chahiye.",
)
DEFAULT_ANSWER_TEXT = "Sunday ko bhi bhej do"

_HEADER_SECRET_RE = re.compile(
    r"(?i)(api-subscription-key|authorization)\s*[:=]\s*([^\s,;'\"]+)"
)


class BrowserCheckError(AssertionError):
    """Raised when a browser QA check assertion or precondition fails."""


class CallBudgetError(BrowserCheckError):
    """Raised before issuing a Sarvam call that would exceed the planned budget."""


def _redact(text: str, secret: str | None = None) -> str:
    cleaned = text
    if secret:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = _HEADER_SECRET_RE.sub(r"\1=[REDACTED]", cleaned)
    return cleaned[:600]


def _compute_call_budget(rule_count: int, rules_synthetic: bool, answer_synthetic: bool) -> dict[str, int]:
    tts = (rule_count if rules_synthetic else 0) + 1 + (1 if answer_synthetic else 0)
    stt = rule_count + 1
    chat = rule_count
    return {"tts": tts, "stt": stt, "chat": chat, "total": tts + stt + chat}


class _BudgetedClient:
    """Proxy around SarvamClient that counts calls and forbids retries/overruns."""

    def __init__(
        self,
        inner: Any,
        budget: dict[str, int],
        on_tts: Callable[[int, bytes], None] | None = None,
    ):
        self._inner = inner
        self._budget = dict(budget)
        self._on_tts = on_tts
        self.counts = {"tts": 0, "stt": 0, "chat": 0}

    def _consume(self, kind: str) -> None:
        if self.counts[kind] >= self._budget[kind]:
            raise CallBudgetError(
                f"{kind} call budget exceeded ({self.counts[kind]}/{self._budget[kind]}); retries are disabled"
            )
        self.counts[kind] += 1

    def synthesize(
        self,
        text: str,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        model: str = DEFAULT_TTS_MODEL,
    ) -> bytes:
        self._consume("tts")
        audio = self._inner.synthesize(text, language_code=language_code, speaker=speaker, model=model)
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            raise BrowserCheckError("Bulbul TTS returned empty audio bytes")
        data = bytes(audio)
        if self._on_tts is not None:
            self._on_tts(self.counts["tts"], data)
        return data

    def transcribe(
        self,
        audio_path: str | os.PathLike[str],
        language_code: str = "unknown",
        mode: str = "codemix",
        model: str = DEFAULT_STT_MODEL,
    ) -> dict[str, Any]:
        self._consume("stt")
        resp = self._inner.transcribe(audio_path, language_code=language_code, mode=mode, model=model)
        if not isinstance(resp, dict):
            raise BrowserCheckError("Saaras STT returned non-object response")
        return resp

    def parse_rules(
        self,
        utterance: str,
        schema: Schema,
        lang_hint: str | None = None,
        model: str = DEFAULT_CHAT_MODEL,
    ) -> list[dict[str, Any]]:
        self._consume("chat")
        return self._inner.parse_rules(utterance, schema, lang_hint=lang_hint, model=model)

    def used(self) -> dict[str, int]:
        return {**self.counts, "total": sum(self.counts.values())}


def find_browser(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit if Path(explicit).is_file() else shutil.which(explicit)
    env_browser = os.environ.get("JUGAAD_BROWSER")
    if env_browser and Path(env_browser).is_file():
        return env_browser
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    win_candidates = (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    )
    for path in win_candidates:
        if Path(path).is_file():
            return path
    return None


class _CDPClient:
    """Minimal stdlib-only WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url: str, timeout: float = 30.0):
        parsed = urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP WebSocket handshake failed")
            buf += chunk
        self._extra = buf.split(b"\r\n\r\n", 1)[1]
        self._id = 0
        self.events: list[dict[str, Any]] = []

    def _recv_exact(self, n: int) -> bytes:
        out = bytearray()
        if self._extra:
            take = min(n, len(self._extra))
            out.extend(self._extra[:take])
            self._extra = self._extra[take:]
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise RuntimeError("CDP WebSocket closed")
            out.extend(chunk)
        return bytes(out)

    def _send_frame(self, opcode: int, data: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack(">H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack(">Q", n))
        header.extend(mask)
        masked = bytes(data[i] ^ mask[i % 4] for i in range(n))
        self.sock.sendall(bytes(header) + masked)

    def _recv_frame(self) -> tuple[int, bytes]:
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(length)
            if masked:
                payload = bytes(payload[i] ^ mask[i % 4] for i in range(length))
            if opcode == 0x9:  # ping -> pong
                self._send_frame(0xA, payload)
                continue
            return opcode, payload

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._id += 1
        cid = self._id
        msg = json.dumps({"id": cid, "method": method, "params": params or {}}).encode("utf-8")
        self._send_frame(0x1, msg)
        while True:
            opcode, payload = self._recv_frame()
            if opcode != 0x1:
                continue
            obj = json.loads(payload.decode("utf-8"))
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(f"CDP {method} failed: {obj['error']}")
                return obj.get("result", {})
            self.events.append(obj)

    def eval(self, expr: str) -> Any:
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in res:
            raise BrowserCheckError(f"Browser JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_for(self, js_expr: str, timeout: float = 20.0, label: str = "condition") -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.eval(js_expr):
                return
            time.sleep(0.1)
        raise BrowserCheckError(f"Timed out waiting for {label}: {js_expr}")

    def set_file_input(self, selector: str, file_path: Path) -> None:
        doc = self.call("DOM.getDocument", {"depth": 1})
        node = self.call(
            "DOM.querySelector",
            {"nodeId": doc["root"]["nodeId"], "selector": selector},
        )
        if not node.get("nodeId"):
            raise BrowserCheckError(f"File input selector not found: {selector}")
        self.call(
            "DOM.setFileInputFiles",
            {"nodeId": node["nodeId"], "files": [str(file_path.resolve())]},
        )

    def capture_screenshot(
        self,
        path: Path,
        *,
        clip: dict[str, float] | None = None,
        capture_beyond_viewport: bool = False,
    ) -> Path:
        params: dict[str, Any] = {"format": "png"}
        if clip is not None:
            params["clip"] = clip
        if capture_beyond_viewport:
            params["captureBeyondViewport"] = True
        res = self.call("Page.captureScreenshot", params)
        path.write_bytes(base64.b64decode(res["data"]))
        return path

    def capture_elements(self, selectors: str | list[str] | tuple[str, ...], path: Path, *, pad: int = 16) -> Path:
        sel_list = [selectors] if isinstance(selectors, str) else list(selectors)
        rect = self.eval(
            f"""
            (async () => {{
                document.documentElement.style.scrollBehavior = 'auto';
                window.scrollTo({{ left: 0, top: 0, behavior: 'instant' }});
                await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                const rects = {json.dumps(sel_list)}
                    .map(sel => document.querySelector(sel))
                    .filter(el => el && el.offsetParent !== null)
                    .map(el => el.getBoundingClientRect())
                    .filter(r => r.width > 0 && r.height > 0);
                if (!rects.length) return null;
                const sx = window.scrollX || 0;
                const sy = window.scrollY || 0;
                const docW = Math.max(document.documentElement.scrollWidth, window.innerWidth);
                const docH = Math.max(document.documentElement.scrollHeight, window.innerHeight);
                const minLeft = Math.min(...rects.map(r => r.left)) + sx;
                const minTop = Math.min(...rects.map(r => r.top)) + sy;
                const maxRight = Math.max(...rects.map(r => r.right)) + sx;
                const maxBottom = Math.max(...rects.map(r => r.bottom)) + sy;
                const x = Math.max(0, Math.floor(minLeft - {pad}));
                const y = Math.max(0, Math.floor(minTop - {pad}));
                const right = Math.min(docW, Math.ceil(maxRight + {pad}));
                const bottom = Math.min(docH, Math.ceil(maxBottom + {pad}));
                return {{
                    x,
                    y,
                    width: Math.max(1, right - x),
                    height: Math.max(1, bottom - y),
                    scale: 1
                }};
            }})()
            """
        )
        if rect is None:
            raise BrowserCheckError(f"Capture target not found or hidden: {sel_list}")
        return self.capture_screenshot(path, clip=rect, capture_beyond_viewport=True)

    def close(self) -> None:
        self.sock.close()


def _read_devtools_active_port(port_file: Path) -> tuple[int, str] | None:
    if not port_file.is_file():
        return None
    try:
        lines = port_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if len(lines) < 2 or not lines[0].strip().isdigit() or not lines[1].strip().startswith("/"):
        return None
    return int(lines[0].strip()), lines[1].strip()


def _start_browser_process(browser_path: str, user_data_dir: Path) -> subprocess.Popen[bytes]:
    # Strip SARVAM_API_KEY so the browser child process never inherits any API secret.
    sanitized_env = {k: v for k, v in os.environ.items() if k != "SARVAM_API_KEY"}
    user_data_dir.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen(
        [
            browser_path,
            "--headless=new",
            "--disable-gpu",
            "--remote-debugging-port=0",
            f"--user-data-dir={user_data_dir}",
            "about:blank",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=sanitized_env,
    )


def _connect_browser_cdp(
    proc: subprocess.Popen[bytes],
    user_data_dir: Path,
    *,
    timeout: float = 15.0,
) -> _CDPClient:
    port_file = user_data_dir / "DevToolsActivePort"
    deadline = time.time() + timeout
    active: tuple[int, str] | None = None
    while time.time() < deadline:
        if proc.poll() is not None:
            raise BrowserCheckError(f"Headless browser exited early (code={proc.returncode}, pid={proc.pid})")
        active = _read_devtools_active_port(port_file)
        if active is not None:
            break
        time.sleep(0.05)
    if active is None:
        raise BrowserCheckError(f"Timed out waiting for DevToolsActivePort (pid={proc.pid})")

    port, _ = active
    page_ws: str | None = None
    while time.time() < deadline:
        if proc.poll() is not None:
            raise BrowserCheckError(f"Headless browser exited during target discovery (code={proc.returncode}, pid={proc.pid})")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
            page_ws = next((t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page"), None)
            if page_ws:
                break
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    if not page_ws:
        raise BrowserCheckError(f"Timed out waiting for CDP page target on port {port} (pid={proc.pid})")

    cdp = _CDPClient(page_ws)
    try:
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("DOM.enable")
        cdp.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
    except Exception:
        try:
            cdp.close()
        except OSError:
            pass
        raise
    return cdp


def _close_browser_gracefully(
    proc: subprocess.Popen[bytes] | None,
    cdp: _CDPClient | None,
    user_data_dir: Path,
    *,
    wait_timeout: float = 8.0,
) -> dict[str, Any] | None:
    if proc is None:
        return None
    pid = proc.pid
    close_error: str | None = None
    if proc.poll() is None:
        try:
            if cdp is not None:
                cdp.call("Browser.close")
            else:
                active = _read_devtools_active_port(user_data_dir / "DevToolsActivePort")
                if active is not None:
                    port, browser_ws_path = active
                    fallback_cdp = _CDPClient(f"ws://127.0.0.1:{port}{browser_ws_path}", timeout=5.0)
                    try:
                        fallback_cdp.call("Browser.close")
                    finally:
                        fallback_cdp.close()
        except Exception as exc:
            close_error = f"{type(exc).__name__}: {exc}"
        finally:
            if cdp is not None:
                try:
                    cdp.close()
                except OSError:
                    pass
        try:
            proc.wait(timeout=wait_timeout)
        except subprocess.TimeoutExpired:
            pass
    elif cdp is not None:
        try:
            cdp.close()
        except OSError:
            pass

    alive = proc.poll() is None
    info: dict[str, Any] = {
        "browser_pid": pid,
        "graceful_close": not alive,
        "surviving_pid": pid if alive else None,
    }
    if close_error and alive:
        info["error"] = close_error
    return info


def _verify_compiled_program_in_store(store: Store, fingerprint: str) -> None:
    found = store.get_program(fingerprint)
    if found is None:
        raise BrowserCheckError(f"Compiled program {fingerprint} was not stored in SQLite")
    schema_dict, program_dict = found
    from jugaad.compiler import compile_program

    program = compile_program(program_dict, Schema.from_dict(schema_dict))
    analysis: Analysis = analyze(program)
    if analysis.dead_rules:
        raise BrowserCheckError(f"Compiled program contains dead rules: {[d.rule_id for d in analysis.dead_rules]}")
    if len(analysis.conflicts) != 1:
        raise BrowserCheckError(f"Expected 1 Sunday conflict, got {len(analysis.conflicts)}")
    conflict = analysis.conflicts[0]
    if conflict.event != "balance_updated" or conflict.effect_key != "notify_owner":
        raise BrowserCheckError(f"Unexpected conflict target: {conflict.event}/{conflict.effect_key}")
    day = conflict.witness.get("context", {}).get("day")
    balance = conflict.witness.get("customer", {}).get("balance")
    name = conflict.witness.get("customer", {}).get("name")
    if day != "sunday" or balance != 5001 or name == "Sharma":
        raise BrowserCheckError(
            f"Expected Sunday ₹5,001 non-Sharma witness, got day={day!r}, balance={balance!r}, name={name!r}"
        )
    notify_rules = [r for r in program.rules if r.event == "balance_updated" and r.effect_key == "notify_owner" and r.effect_value is True]
    if not notify_rules:
        raise BrowserCheckError("Compiled program lacks notify(owner) rule")
    for label, s in (
        ("sunday_sharma", {"customer": {"balance": 6000, "name": "Sharma"}, "context": {"day": "sunday", "hour": 12}}),
        ("monday_sharma", {"customer": {"balance": 6000, "name": "Sharma"}, "context": {"day": "monday", "hour": 12}}),
    ):
        for r in notify_rules:
            if evaluate(r.guard, s):
                raise BrowserCheckError(f"Sharma exception missing on {label} (rule {r.id})")


def _validate_audio_args(rule_audio: list[str], answer_audio: str | None) -> tuple[list[Path], Path | None]:
    rules: list[Path] = []
    for raw in rule_audio:
        p = Path(raw)
        if not p.is_file():
            raise BrowserCheckError(f"Rule audio file not found: {p}")
        rules.append(p)
    ans: Path | None = None
    if answer_audio is not None:
        ans = Path(answer_audio)
        if not ans.is_file():
            raise BrowserCheckError(f"Answer audio file not found: {ans}")
    return rules, ans


def run_browser_check(
    args: argparse.Namespace,
    *,
    browser_path: str,
    sarvam_client: Any | None = None,
    secret_to_redact: str | None = None,
    artifact_dir: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    started = time.perf_counter()
    mode = args.mode
    rule_paths, answer_path = _validate_audio_args(args.rule_audio, args.answer_audio)
    rules_synthetic = (mode == "live") and (not rule_paths)
    answer_synthetic = (mode == "live") and (answer_path is None)

    captured_screenshots: dict[str, str] = {}
    captured_audio: dict[str, str] = {}
    if artifact_dir is not None:
        artifact_dir.mkdir(parents=True, exist_ok=True)

    def _on_tts(call_index: int, wav_bytes: bytes) -> None:
        if artifact_dir is None:
            return
        out = artifact_dir / f"tts_{call_index}.wav"
        out.write_bytes(wav_bytes)
        captured_audio[f"tts_{call_index}"] = str(out)

    def _snap(
        cdp_client: _CDPClient,
        key: str,
        selectors: str | list[str] | tuple[str, ...] | None = None,
        *,
        pad: int = 16,
    ) -> None:
        if artifact_dir is None:
            return
        dest = artifact_dir / f"{key}.png"
        if selectors is None:
            cdp_client.eval(
                """
                (async () => {
                    document.documentElement.style.scrollBehavior = 'auto';
                    window.scrollTo({ left: 0, top: 0, behavior: 'instant' });
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                })()
                """
            )
            cdp_client.capture_screenshot(dest)
        else:
            cdp_client.capture_elements(selectors, dest, pad=pad)
        captured_screenshots[key] = str(dest)

    if mode == "offline":
        planned_budget = {"tts": 0, "stt": 0, "chat": 0, "total": 0}
        tracker: _BudgetedClient | None = None
    else:
        rule_count = len(DEFAULT_RULE_TEXTS) if rules_synthetic else len(rule_paths)
        planned_budget = _compute_call_budget(rule_count, rules_synthetic, answer_synthetic)
        tracker = _BudgetedClient(sarvam_client, planned_budget, on_tts=_on_tts)

    stages: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "ok": False,
        "mode": mode,
        "synthetic_audio_used": mode == "live",
        "audio_sources": (
            {"rules": "fixture_text", "clarification": "none", "answer": "fixture_text"}
            if mode == "offline"
            else {
                "rules": "synthetic_bulbul" if rules_synthetic else "user_supplied_file",
                "clarification": "synthetic_bulbul",
                "answer": "synthetic_bulbul" if answer_synthetic else "user_supplied_file",
            }
        ),
        "call_budget": {
            "planned": planned_budget,
            "used": {"tts": 0, "stt": 0, "chat": 0, "total": 0},
            "retries": 0,
        },
        "stages": stages,
        "failed_stage": None,
        "error": None,
        "total_elapsed_ms": 0.0,
    }
    if mode == "live":
        report["warning"] = (
            "Live browser check uses synthetic Bulbul TTS audio where user files are omitted; "
            "validates end-to-end UI + Sarvam API plumbing, not human speech accuracy."
        )
    else:
        report["note"] = "Offline mode verifies real browser UI against local FixtureParser with zero live Sarvam calls."

    secret = secret_to_redact or getattr(sarvam_client, "_api_key", None)

    def run_stage(name: str, fn: Callable[[], Any]) -> Any:
        t0 = time.perf_counter()
        try:
            value = fn()
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
            msg = _redact(f"{type(exc).__name__}: {exc}", secret)
            stages.append({"name": name, "status": "failed", "elapsed_ms": elapsed, "error": msg})
            report["failed_stage"] = name
            report["error"] = msg
            raise
        elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
        stages.append({"name": name, "status": "ok", "elapsed_ms": elapsed})
        return value

    def skip_stage(name: str, reason: str) -> None:
        stages.append({"name": name, "status": "skipped", "elapsed_ms": 0.0, "reason": reason})

    dispatched: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def in_memory_dispatcher(action: Any, context: Any) -> None:
        dispatched.append((dict(action), dict(context)))

    with tempfile.TemporaryDirectory(prefix="jugaad-browser-qa-", ignore_cleanup_errors=True) as tmp_dir:
        tmp = Path(tmp_dir)
        profile_dir = tmp / "chrome-profile"
        store = Store(tmp / "browser_qa.db")
        svc = JugaadService(
            store=store,
            sarvam_client=tracker if mode == "live" else None,
            dispatcher=in_memory_dispatcher,
        )
        server = create_server(svc, "127.0.0.1", 0)
        orig_handle_error = server.handle_error

        def _quiet_disconnect_error(request: Any, client_address: Any) -> None:
            exc = sys.exc_info()[1]
            if isinstance(exc, (ConnectionResetError, BrokenPipeError)):
                return
            orig_handle_error(request, client_address)

        server.handle_error = _quiet_disconnect_error  # type: ignore[method-assign]
        port = server.server_address[1]
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        url = f"http://127.0.0.1:{port}/"

        proc: subprocess.Popen[bytes] | None = None
        cdp: _CDPClient | None = None
        try:
            if mode == "live":
                assert tracker is not None
                active_rule_audio: list[Path] = []
                if rules_synthetic:
                    def _tts_rules() -> list[dict[str, Any]]:
                        items: list[dict[str, Any]] = []
                        for idx, text in enumerate(DEFAULT_RULE_TEXTS, start=1):
                            wav = tracker.synthesize(text, language_code=args.tts_lang)
                            out = tmp / f"synthetic_rule_{idx}.wav"
                            out.write_bytes(wav)
                            active_rule_audio.append(out)
                            items.append({"index": idx, "source": "synthetic_bulbul", "bytes": len(wav)})
                        return items

                    info = run_stage("tts_rules", _tts_rules)
                    stages[-1]["details"] = {"items": info}
                else:
                    active_rule_audio = list(rule_paths)
                    skip_stage("tts_rules", f"using {len(active_rule_audio)} supplied rule audio file(s)")
            else:
                active_rule_audio = []

            def _boot_browser() -> dict[str, Any]:
                nonlocal proc, cdp
                proc = _start_browser_process(browser_path, profile_dir)
                report["browser_pid"] = proc.pid
                cdp = _connect_browser_cdp(proc, profile_dir)
                cdp.call("Page.navigate", {"url": url})
                cdp.wait_for(
                    "Boolean(document.getElementById('serverModePill') && !document.getElementById('serverModePill').textContent.includes('Checking'))",
                    timeout=15.0,
                    label="health check",
                )
                pill_text = cdp.eval("document.getElementById('serverModePill').textContent.trim()")
                if mode == "live" and "Live Sarvam Ready" not in pill_text:
                    raise BrowserCheckError(f"Expected Live Sarvam Ready mode pill, got {pill_text!r}")
                if mode == "offline":
                    # Wait for default fixture auto-compile & Sunday ₹5,001 conflict
                    cdp.wait_for(
                        "Boolean(document.querySelector('#witnessGrid .witness-fact') && !document.getElementById('conflictCard').hidden)",
                        timeout=15.0,
                        label="offline auto-compile conflict",
                    )
                return {"mode_pill": pill_text, "browser_pid": proc.pid}

            boot_info = run_stage("browser_boot", _boot_browser)
            stages[-1]["details"] = boot_info
            assert cdp is not None
            _snap(cdp, "01_boot")

            if mode == "live":
                def _upload_rules() -> dict[str, Any]:
                    assert cdp is not None
                    cdp.eval(
                        """
                        document.getElementById('clearRulesBtn').click();
                        document.getElementById('autoCompileToggle').checked = false;
                        document.getElementById('parser').value = 'sarvam';
                        document.getElementById('lang').value = 'hi-Latn';
                        document.getElementById('appendTranscript').checked = false;
                        """
                    )
                    transcripts: list[str] = []
                    for idx, audio_file in enumerate(active_rule_audio):
                        if idx > 0:
                            cdp.eval("document.getElementById('appendTranscript').checked = true;")
                        prev_lines = idx
                        cdp.eval("document.getElementById('ruleVoiceStatus').hidden = true;")
                        cdp.set_file_input("#ruleUploadInput", audio_file)
                        cdp.wait_for(
                            f"!document.getElementById('ruleVoiceStatus').hidden && "
                            f"(document.getElementById('ruleVoiceStatus').classList.contains('is-error') || "
                            f"document.getElementById('utterances').value.split('\\n').map(s=>s.trim()).filter(Boolean).length > {prev_lines})",
                            timeout=30.0,
                            label=f"rule #{idx + 1} transcription",
                        )
                        is_err = cdp.eval("document.getElementById('ruleVoiceStatus').classList.contains('is-error')")
                        status_msg = cdp.eval("document.getElementById('ruleVoiceStatus').textContent")
                        if is_err:
                            raise BrowserCheckError(f"Rule #{idx + 1} /transcribe failed in UI: {status_msg}")
                        lines = cdp.eval("document.getElementById('utterances').value.split('\\n').map(s=>s.trim()).filter(Boolean)")
                        transcripts = lines
                        _snap(cdp, f"0{idx + 2}_rule{idx + 1}_transcribed", "section[aria-labelledby='step1Heading']", pad=14)
                    return {"transcripts": transcripts}

                rule_info = run_stage("browser_upload_rules", _upload_rules)
                stages[-1]["details"] = rule_info

                def _compile_sarvam() -> dict[str, Any]:
                    assert cdp is not None
                    cdp.eval("document.getElementById('compileBtn').click();")
                    cdp.wait_for(
                        "!document.getElementById('compileError').hidden || !document.getElementById('conflictCard').hidden || !document.getElementById('analysisClean').hidden",
                        timeout=45.0,
                        label="Sarvam compile + Z3 analyze",
                    )
                    if not cdp.eval("document.getElementById('compileError').hidden"):
                        err = cdp.eval("document.getElementById('compileError').textContent")
                        raise BrowserCheckError(f"Browser compile failed: {err}")
                    if cdp.eval("document.getElementById('conflictCard').hidden"):
                        raise BrowserCheckError("Expected Sunday ₹5,001 conflict card, but conflictCard remained hidden")
                    fp = cdp.eval("document.getElementById('fpBadge').title")
                    _verify_compiled_program_in_store(store, fp)
                    question = cdp.eval("document.getElementById('questionText').textContent")
                    if "Sunday" not in question or "₹5,001" not in question:
                        raise BrowserCheckError(f"Unexpected clarification question in UI: {question!r}")
                    _snap(cdp, "04_compiled_rules", "#compiledRulesPanel", pad=16)
                    _snap(cdp, "05_conflict_witness", "#conflictCard", pad=16)
                    return {"fingerprint": fp, "question": question}

                compile_info = run_stage("browser_compile_and_conflict", _compile_sarvam)
                stages[-1]["details"] = compile_info

                def _speak_question() -> dict[str, Any]:
                    assert cdp is not None
                    cdp.eval("document.getElementById('ttsStatus').hidden = true; document.getElementById('speakBtn').click();")
                    cdp.wait_for(
                        "(!document.getElementById('questionAudio').hidden && document.getElementById('questionAudio').src.startsWith('blob:')) || document.getElementById('ttsStatus').classList.contains('is-error')",
                        timeout=30.0,
                        label="Bulbul TTS question audio",
                    )
                    if cdp.eval("document.getElementById('ttsStatus').classList.contains('is-error')"):
                        err = cdp.eval("document.getElementById('ttsStatus').textContent")
                        raise BrowserCheckError(f"TTS question failed in UI: {err}")
                    src = cdp.eval("document.getElementById('questionAudio').src")
                    _snap(cdp, "06_question_spoken", "#conflictCard", pad=16)
                    return {"audio_src_scheme": src.split(":", 1)[0]}

                speak_info = run_stage("browser_speak_question", _speak_question)
                stages[-1]["details"] = speak_info

                if answer_synthetic:
                    def _tts_answer() -> int:
                        assert tracker is not None
                        wav = tracker.synthesize(args.answer_text, language_code=args.tts_lang)
                        out = tmp / "synthetic_answer.wav"
                        out.write_bytes(wav)
                        return len(wav)

                    ans_bytes = run_stage("tts_answer", _tts_answer)
                    active_answer_audio = tmp / "synthetic_answer.wav"
                    stages[-1]["details"] = {"source": "synthetic_bulbul", "bytes": ans_bytes}
                else:
                    active_answer_audio = answer_path  # type: ignore[assignment]
                    skip_stage("tts_answer", "using supplied answer audio file")

                def _upload_answer_and_resolve() -> dict[str, Any]:
                    assert cdp is not None and active_answer_audio is not None
                    cdp.eval("document.getElementById('answerVoiceStatus').hidden = true; document.getElementById('answer').value = '';")
                    cdp.set_file_input("#answerUploadInput", active_answer_audio)
                    cdp.wait_for(
                        "!document.getElementById('answerVoiceStatus').hidden && (document.getElementById('answerVoiceStatus').classList.contains('is-error') || document.getElementById('answer').value.trim().length > 0)",
                        timeout=30.0,
                        label="answer transcription",
                    )
                    if cdp.eval("document.getElementById('answerVoiceStatus').classList.contains('is-error')"):
                        err = cdp.eval("document.getElementById('answerVoiceStatus').textContent")
                        raise BrowserCheckError(f"Answer /transcribe failed in UI: {err}")
                    ans_text = cdp.eval("document.getElementById('answer').value.trim()")
                    _snap(cdp, "07_answer_transcribed", (".question-box", ".answer-area"), pad=16)
                    cdp.eval("document.getElementById('clarifyBtn').click();")
                    cdp.wait_for(
                        "!document.getElementById('analysisClean').hidden || !document.getElementById('clarifyError').hidden",
                        timeout=20.0,
                        label="clarify resolution",
                    )
                    if not cdp.eval("document.getElementById('clarifyError').hidden"):
                        err = cdp.eval("document.getElementById('clarifyError').textContent")
                        raise BrowserCheckError(f"Clarification failed in UI: {err}")
                    _snap(cdp, "08_resolved_ir", ("#compiledRulesPanel", "#analysisClean"), pad=16)
                    badge = cdp.eval("document.getElementById('railStateBadge').textContent.trim()")
                    resolution = cdp.eval("document.getElementById('railResolution').textContent.trim()")
                    return {"answer_transcript": ans_text, "rail_state": badge, "resolution": resolution}

                res_info = run_stage("browser_upload_answer_and_resolve", _upload_answer_and_resolve)
                stages[-1]["details"] = res_info
            else:
                # Offline fixture path: verify conflict UI, fail-closed gate, re-ask, and resolve.
                def _verify_offline_conflict_and_resolve() -> dict[str, Any]:
                    assert cdp is not None
                    fp = cdp.eval("document.getElementById('fpBadge').title")
                    _verify_compiled_program_in_store(store, fp)
                    question = cdp.eval("document.getElementById('questionText').textContent")
                    if "Sunday" not in question or "₹5,001" not in question:
                        raise BrowserCheckError(f"Unexpected question: {question!r}")
                    if not cdp.eval("document.getElementById('dryBtn').disabled && document.getElementById('execBtn').disabled"):
                        raise BrowserCheckError("Execute/Dry-run buttons must be disabled while conflict exists")

                    _snap(cdp, "04_compiled_rules", "#compiledRulesPanel", pad=16)
                    _snap(cdp, "05_conflict_witness", "#conflictCard", pad=16)
                    # Unreadable answer triggers re-ask without clearing conflict
                    cdp.eval("document.getElementById('answer').value = 'shayad kal dekhenge'; document.getElementById('clarifyBtn').click();")
                    cdp.wait_for("!document.getElementById('clarifyError').hidden", timeout=10.0, label="re-ask alert")
                    if cdp.eval("document.getElementById('conflictCard').hidden"):
                        raise BrowserCheckError("Conflict disappeared after unreadable answer")

                    # Resolve via valid answer
                    cdp.eval("document.getElementById('answer').value = 'Sunday ko bhi bhej do'; document.getElementById('clarifyBtn').click();")
                    cdp.wait_for("!document.getElementById('analysisClean').hidden", timeout=15.0, label="resolved clean banner")
                    if not cdp.eval("document.getElementById('conflictCard').hidden"):
                        raise BrowserCheckError("Conflict card stayed visible after resolution")
                    _snap(cdp, "08_resolved_ir", ("#compiledRulesPanel", "#analysisClean"), pad=16)
                    return {
                        "baseline_fp": fp,
                        "resolved_fp": cdp.eval("document.getElementById('fpBadge').title"),
                        "question": question,
                        "reask_verified": True,
                    }

                off_info = run_stage("browser_conflict_and_resolve", _verify_offline_conflict_and_resolve)
                stages[-1]["details"] = off_info

            def _dry_run_execute_replay() -> dict[str, Any]:
                assert cdp is not None
                # Ensure Sunday · Kumar · ₹6,000 scenario
                cdp.eval("document.querySelector('.scenario-btn').click();")
                if cdp.eval("document.getElementById('dryBtn').disabled || document.getElementById('execBtn').disabled"):
                    raise BrowserCheckError("Execute controls remained disabled after conflict resolution")

                # 1. Dry run
                cdp.eval("document.getElementById('dryBtn').click();")
                cdp.wait_for(
                    "document.getElementById('receiptModeBadge').textContent === 'DRY RUN (PREVIEW)'",
                    timeout=15.0,
                    label="dry-run receipt",
                )
                if len(dispatched) != 0 or store.counts()["receipts"] != 0:
                    raise BrowserCheckError(
                        f"Dry run mutated state: dispatched={len(dispatched)}, receipts={store.counts()['receipts']}"
                    )
                dry_id = cdp.eval("document.getElementById('rcptId').textContent")
                _snap(cdp, "09_dry_run", "section[aria-labelledby='receiptHeading']", pad=16)

                # 2. Local execute
                cdp.eval("document.getElementById('execBtn').click();")
                cdp.wait_for(
                    "document.getElementById('receiptModeBadge').textContent === 'COMMITTED'",
                    timeout=15.0,
                    label="committed receipt",
                )
                exec_id = cdp.eval("document.getElementById('rcptId').textContent")
                if exec_id == dry_id or not exec_id.startswith("rcpt_"):
                    raise BrowserCheckError(f"Unexpected committed receipt id: {exec_id!r}")
                expected_dispatches = 1 if args.expected_outcome == "notify" else 0
                if len(dispatched) != expected_dispatches or store.counts()["receipts"] != 1:
                    raise BrowserCheckError(
                        f"Unexpected execute side effects: dispatched={len(dispatched)} (expected {expected_dispatches}), receipts={store.counts()['receipts']}"
                    )
                _snap(cdp, "10_committed", ("section[aria-labelledby='receiptHeading']", "section[aria-labelledby='historyHeading']"), pad=16)

                # 3. Replay same key
                cdp.wait_for("!document.getElementById('replayBtn').hidden", timeout=10.0, label="replay button visible")
                cdp.eval("document.getElementById('replayBtn').click();")
                cdp.wait_for(
                    "document.getElementById('receiptModeBadge').textContent === 'IDEMPOTENT REPLAY'",
                    timeout=15.0,
                    label="idempotent replay",
                )
                replay_id = cdp.eval("document.getElementById('rcptId').textContent")
                if replay_id != exec_id:
                    raise BrowserCheckError(f"Replay changed receipt id: {replay_id} != {exec_id}")
                if len(dispatched) != expected_dispatches or store.counts()["receipts"] != 1:
                    raise BrowserCheckError(
                        f"Replay dispatched again: dispatched={len(dispatched)}, receipts={store.counts()['receipts']}"
                    )
                _snap(cdp, "11_replay", ("section[aria-labelledby='receiptHeading']", "section[aria-labelledby='historyHeading']"), pad=16)
                exceptions = [e for e in cdp.events if e.get("method") == "Runtime.exceptionThrown"]
                if exceptions:
                    raise BrowserCheckError(f"Uncaught browser JS exceptions: {exceptions}")
                return {
                    "dry_run_receipt_id": dry_id,
                    "committed_receipt_id": exec_id,
                    "replayed_receipt_id": replay_id,
                    "dispatched_count": len(dispatched),
                    "stored_receipts": store.counts()["receipts"],
                    "js_exceptions": 0,
                }

            exec_info = run_stage("browser_dry_run_execute_replay", _dry_run_execute_replay)
            stages[-1]["details"] = exec_info

            if artifact_dir is not None:
                report["artifacts"] = {
                    "screenshots": captured_screenshots,
                    "audio": captured_audio,
                }
            report["ok"] = True
            return 0, report
        except Exception as exc:
            if report["failed_stage"] is None:
                report["failed_stage"] = "setup"
                report["error"] = _redact(f"{type(exc).__name__}: {exc}", secret)
            return 1, report
        finally:
            if tracker is not None:
                report["call_budget"]["used"] = tracker.used()
            cleanup_info = _close_browser_gracefully(proc, cdp, profile_dir)
            if cleanup_info is not None:
                report["browser_cleanup"] = cleanup_info
                if cleanup_info["surviving_pid"] is not None:
                    print(
                        f"WARNING: graceful Browser.close failed; owned browser PID {cleanup_info['surviving_pid']} may still be running",
                        file=sys.stderr,
                    )
            report["total_elapsed_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
            server.shutdown()
            server.server_close()
            store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Opt-in headless browser QA check for JUGAAD UI and voice loop."
    )
    parser.add_argument(
        "--mode",
        choices=("offline", "live"),
        default="offline",
        help="offline (fixture parser, zero live calls) or live (requires SARVAM_API_KEY)",
    )
    parser.add_argument(
        "--rule-audio",
        action="append",
        default=[],
        help="live mode: audio file(s) for spoken rules (omits synthetic rule TTS)",
    )
    parser.add_argument(
        "--answer-audio",
        default=None,
        help="live mode: audio file for clarification answer (omits synthetic answer TTS)",
    )
    parser.add_argument(
        "--answer-text",
        default=DEFAULT_ANSWER_TEXT,
        help=f"live mode synthetic answer text (default: {DEFAULT_ANSWER_TEXT!r})",
    )
    parser.add_argument(
        "--expected-outcome",
        choices=("notify", "suppress"),
        default="notify",
        help="expected Sunday non-Sharma outcome after resolution (default: notify)",
    )
    parser.add_argument("--tts-lang", default="hi-IN", help="Bulbul TTS language code (default: hi-IN)")
    parser.add_argument("--browser", default=None, help="explicit path/name of Chromium/Chrome/Edge binary")
    return parser


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[], Any] = SarvamClient,
) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass

    parser = build_parser()
    args = parser.parse_args(argv)

    browser_path = find_browser(args.browser)
    if not browser_path:
        print("SKIPPED: no headless Chromium/Chrome/Edge binary found (pass --browser or set JUGAAD_BROWSER)", file=sys.stderr)
        return 2

    try:
        _validate_audio_args(args.rule_audio, args.answer_audio)
    except BrowserCheckError as exc:
        msg = _redact(f"{type(exc).__name__}: {exc}", None)
        print(f"FAILED [input_validation]: {msg}", file=sys.stderr)
        print(json.dumps({"ok": False, "mode": args.mode, "failed_stage": "input_validation", "error": msg}, indent=2))
        return 1

    client: Any = None
    secret: str | None = None
    if args.mode == "live":
        try:
            client = client_factory()
        except MissingAPIKeyError as exc:
            print(f"SKIPPED: {_redact(str(exc), None)}", file=sys.stderr)
            return 2
        secret = getattr(client, "_api_key", None) or os.environ.get("SARVAM_API_KEY")

    code, report = run_browser_check(
        args,
        browser_path=browser_path,
        sarvam_client=client,
        secret_to_redact=secret,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if code != 0:
        print(f"FAILED [{report['failed_stage']}]: {report['error']}", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
