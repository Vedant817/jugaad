"""Opt-in ~2-minute MP4 walkthrough generator for JUGAAD.

Leverages ``scripts/browser_voice_check.py`` to capture real CDP screenshots
and the exact Bulbul TTS WAVs from a single synthetic-fixture live run (9-call
budget, 0 retries, local in-memory dispatcher, temporary SQLite store), then
assembles a stage-by-stage 1080p MP4 walkthrough with concise English captions.

Honesty & safety rules
----------------------
* Edited walkthrough assembled from real CDP captures + that same run's Bulbul
  WAVs; never claims continuous video recording or human speech provenance.
* Live recording is restricted to synthetic fixtures only (no external audio).
* ``SARVAM_API_KEY`` stays in Python server memory only (stripped from Chrome,
  redacted from logs/reports, never captured on screen).
* Fails without creating or overwriting ``--out`` if any assertion or media
  check fails; all temporary screenshots, WAVs, and segments are cleaned up.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from jugaad.sarvam import MissingAPIKeyError, SarvamClient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BVC_PATH = Path(__file__).resolve().with_name("browser_voice_check.py")


def _load_bvc():
    spec = importlib.util.spec_from_file_location("browser_voice_check", _BVC_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.modules.setdefault("browser_voice_check", module)
    spec.loader.exec_module(module)
    return module


bvc = _load_bvc()

DEFAULT_OUT_NAME = "jugaad_demo_walkthrough.mp4"
FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_REG = r"C:\Windows\Fonts\segoeui.ttf"
FONT_MONO = r"C:\Windows\Fonts\consola.ttf"


class DemoRenderError(RuntimeError):
    """Raised when ffmpeg/ffprobe rendering or output validation fails."""


@dataclass(frozen=True)
class VideoStage:
    key: str
    badge: str
    headline: str
    subline: str
    screenshot_key: str | None
    audio_key: str | None
    min_duration: float
    accent_hex: str = "#1E3A8A"


def _ff_escape_path(path: str | Path) -> str:
    return str(path).replace("\\", "/").replace(":", r"\:")


def _resolve_font(preferred: str, fallback: str = FONT_REG) -> str | None:
    for candidate in (preferred, fallback, r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if Path(candidate).is_file():
            return candidate
    return None


def _run_tool(cmd: list[str], *, label: str) -> str:
    sanitized_env = {k: v for k, v in os.environ.items() if k != "SARVAM_API_KEY"}
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=sanitized_env,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-600:]
        raise DemoRenderError(f"{label} failed (exit {proc.returncode}): {detail}")
    return proc.stdout


def probe_media(ffprobe_bin: str, media_path: Path) -> dict[str, Any]:
    out = _run_tool(
        [
            ffprobe_bin,
            "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,sample_rate",
            "-of", "json",
            str(media_path),
        ],
        label=f"ffprobe {media_path.name}",
    )
    return json.loads(out)


def probe_wav_duration(ffprobe_bin: str, wav_path: Path) -> float:
    info = probe_media(ffprobe_bin, wav_path)
    dur = float(info.get("format", {}).get("duration") or 0.0)
    if dur <= 0.0:
        raise DemoRenderError(f"Audio clip {wav_path.name} has non-positive duration {dur}")
    return dur


def _compute_stage_duration(min_dur: float, wav_dur: float | None) -> float:
    if wav_dur is None:
        return min_dur
    # 0.6s leading pad + audio + 0.9s trailing breathing room, rounded to 0.5s
    needed = math.ceil((wav_dur + 1.5) * 2.0) / 2.0
    return max(min_dur, needed)


def _short(value: str | None, n: int = 12) -> str:
    if not value:
        return "—"
    return value[:n] + "…" if len(value) > n else value


def _build_stage_plan(report: dict[str, Any], *, mode: str) -> list[VideoStage]:
    stages_by_name = {s["name"]: s.get("details", {}) for s in report.get("stages", [])}
    dry_exec = stages_by_name.get("browser_dry_run_execute_replay", {})
    budget_used = report.get("call_budget", {}).get("used", {})

    if mode == "live":
        comp = stages_by_name.get("browser_compile_and_conflict", {})
        res = stages_by_name.get("browser_upload_answer_and_resolve", {})
        fp_base = _short(comp.get("fingerprint"))
        dry_id = _short(dry_exec.get("dry_run_receipt_id"), 16)
        exec_id = _short(dry_exec.get("committed_receipt_id"), 16)
        return [
            VideoStage(
                key="00_intro",
                badge="JUGAAD · EDITED WALKTHROUGH",
                headline="Spoken Shopkeeper Rules, Formally Verified Before They Run",
                subline="Synthetic Bulbul TTS audio · Saaras STT · Sarvam 105B · Z3 SMT · Local in-memory sink",
                screenshot_key=None,
                audio_key=None,
                min_duration=7.0,
                accent_hex="#1E3A8A",
            ),
            VideoStage(
                key="01_boot",
                badge="STEP 1 · WORKSPACE",
                headline="Shopkeeper workspace ready in live Sarvam mode",
                subline="API key stays in Python server memory only; browser process has zero credentials",
                screenshot_key="01_boot",
                audio_key=None,
                min_duration=6.5,
            ),
            VideoStage(
                key="02_rule1",
                badge="SYNTHETIC BULBUL → SAARAS STT",
                headline='Rule 1: "Notify me if udhaar > ₹5,000 — except Sharma ji"',
                subline="Browser uploads synthetic WAV to /transcribe (Saaras v4 codemix) -> editable text",
                screenshot_key="02_rule1_transcribed",
                audio_key="tts_1",
                min_duration=7.5,
            ),
            VideoStage(
                key="03_rule2",
                badge="SYNTHETIC BULBUL → SAARAS STT",
                headline='Rule 2: "No notifications on Sunday"',
                subline="Appended to editable rule transcript so shopkeeper can review ASR before compiling",
                screenshot_key="03_rule2_transcribed",
                audio_key="tts_2",
                min_duration=7.0,
            ),
            VideoStage(
                key="04_compiled",
                badge="SARVAM 105B → TYPED IR",
                headline=f"Compiled two plain-language rules into canonical IR (fp {fp_base})",
                subline="105B only proposes candidate JSON; compiler enforces schema types and bounds",
                screenshot_key="04_compiled_rules",
                audio_key=None,
                min_duration=8.5,
            ),
            VideoStage(
                key="05_conflict",
                badge="Z3 BOUNDARY WITNESS",
                headline="Z3 proves R1 vs R2 conflict at Sunday · Kumar · ₹5,001 (Sharma excluded)",
                subline="Smallest counterexample extracted automatically; runtime stays fail-closed (409)",
                screenshot_key="05_conflict_witness",
                audio_key=None,
                min_duration=10.0,
                accent_hex="#B45309",
            ),
            VideoStage(
                key="06_speak_question",
                badge="BULBUL V4 FLASH TTS",
                headline="JUGAAD asks one Hinglish question from the ₹5,001 witness",
                subline="Question synthesized verbatim via /speak; zero LLM-invented numbers",
                screenshot_key="06_question_spoken",
                audio_key="tts_3",
                min_duration=9.0,
                accent_hex="#B45309",
            ),
            VideoStage(
                key="07_answer_upload",
                badge="SYNTHETIC BULBUL → SAARAS STT",
                headline='Shopkeeper replies: "Sunday ko bhi bhej do" (Send on Sunday too)',
                subline="Answer audio uploaded to /transcribe; negative cues checked before positive cues",
                screenshot_key="07_answer_transcribed",
                audio_key="tts_4",
                min_duration=7.5,
            ),
            VideoStage(
                key="08_resolved_ir",
                badge="IR REWRITE & RE-VERIFY",
                headline="R2 rewritten with explicit exception unless (balance > ₹5,000 and name != Sharma)",
                subline=f"Z3 confirms clean ({res.get('rail_state', 'Verified clean')}, {res.get('resolution', 'Preferred R1')}); gate unlocks",
                screenshot_key="08_resolved_ir",
                audio_key=None,
                min_duration=9.5,
                accent_hex="#0F766E",
            ),
            VideoStage(
                key="09_dry_run",
                badge="DRY RUN PREVIEW",
                headline=f"Sunday · Kumar · ₹6,000 planned -> notify(owner) with 0 side effects",
                subline=f"Dry run receipt {dry_id} is neither dispatched nor persisted in SQLite",
                screenshot_key="09_dry_run",
                audio_key=None,
                min_duration=8.0,
            ),
            VideoStage(
                key="10_committed",
                badge="LOCAL EXECUTE · SQLITE",
                headline=f"Receipt {exec_id} committed in SQLite; 1 local in-memory dispatch",
                subline="Receipt + idempotency key commit atomically before local dispatcher runs",
                screenshot_key="10_committed",
                audio_key=None,
                min_duration=8.0,
                accent_hex="#0F766E",
            ),
            VideoStage(
                key="11_replay",
                badge="IDEMPOTENT REPLAY",
                headline=f"Replaying same key returns {exec_id} with 0 new dispatches",
                subline="Deterministic explanation bound to stored receipt; side effects never double-fire",
                screenshot_key="11_replay",
                audio_key=None,
                min_duration=8.5,
                accent_hex="#B45309",
            ),
            VideoStage(
                key="12_outro",
                badge="MEASURED SCOPE & LIMITS",
                headline=f"Live Run Complete · Budget {budget_used.get('total', 0)}/9 Calls (0 Retries)",
                subline="Edited walkthrough: synthetic Bulbul audio + local in-memory sink; see docs/EVALUATION.md",
                screenshot_key=None,
                audio_key=None,
                min_duration=7.5,
                accent_hex="#1E3A8A",
            ),
        ]

    # Offline mode: explicitly labeled offline fixture walkthrough (never claimed live)
    off = stages_by_name.get("browser_conflict_and_resolve", {})
    fp_base = _short(off.get("baseline_fp"))
    fp_res = _short(off.get("resolved_fp"))
    dry_id = _short(dry_exec.get("dry_run_receipt_id"), 16)
    exec_id = _short(dry_exec.get("committed_receipt_id"), 16)
    return [
        VideoStage(
            key="00_intro",
            badge="OFFLINE FIXTURE WALKTHROUGH",
            headline="JUGAAD — Spoken Rules, Formally Verified (Offline Fixture Mode)",
            subline="Zero Sarvam API calls · FixtureParser lookup · Z3 SMT · Local in-memory sink",
            screenshot_key=None,
            audio_key=None,
            min_duration=7.0,
        ),
        VideoStage(
            key="01_boot",
            badge="OFFLINE WORKSPACE",
            headline="Workspace auto-compiles baseline Hinglish fixture (0 API keys)",
            subline="Offline fixture mode is labeled explicitly in the header status pill",
            screenshot_key="01_boot",
            audio_key=None,
            min_duration=7.0,
        ),
        VideoStage(
            key="04_compiled",
            badge="TYPED CANONICAL IR",
            headline=f"Two plain-language rules compiled to canonical IR (fp {fp_base})",
            subline="R1 notifies on balance > ₹5,000 except Sharma; R2 suppresses on Sunday",
            screenshot_key="04_compiled_rules",
            audio_key=None,
            min_duration=8.5,
        ),
        VideoStage(
            key="05_conflict",
            badge="Z3 BOUNDARY WITNESS",
            headline="Z3 proves R1 vs R2 conflict at Sunday · Kumar · ₹5,001",
            subline="Execution stays blocked (409) until shopkeeper answers one witness question",
            screenshot_key="05_conflict_witness",
            audio_key=None,
            min_duration=9.5,
            accent_hex="#B45309",
        ),
        VideoStage(
            key="08_resolved_ir",
            badge="IR REWRITE & RE-VERIFY",
            headline=f"R2 gains exception unless (balance > ₹5,000 and name != Sharma) -> fp {fp_res}",
            subline="Unreadable answer triggered re-ask; valid answer resolved conflict cleanly",
            screenshot_key="08_resolved_ir",
            audio_key=None,
            min_duration=9.5,
            accent_hex="#0F766E",
        ),
        VideoStage(
            key="09_dry_run",
            badge="DRY RUN PREVIEW",
            headline=f"Dry Run {dry_id} plans notify(owner) with 0 side effects",
            subline="Sunday · Kumar · ₹6,000 previewed without persisting or dispatching",
            screenshot_key="09_dry_run",
            audio_key=None,
            min_duration=8.0,
        ),
        VideoStage(
            key="10_committed",
            badge="LOCAL EXECUTE · SQLITE",
            headline=f"Receipt {exec_id} committed in SQLite; 1 local dispatch",
            subline="Committed atomically before local in-memory sink ran",
            screenshot_key="10_committed",
            audio_key=None,
            min_duration=8.0,
            accent_hex="#0F766E",
        ),
        VideoStage(
            key="11_replay",
            badge="IDEMPOTENT REPLAY",
            headline=f"Replay returns {exec_id} with 0 new dispatches",
            subline="Same key + canonical request replays deterministically",
            screenshot_key="11_replay",
            audio_key=None,
            min_duration=8.5,
            accent_hex="#B45309",
        ),
        VideoStage(
            key="12_outro",
            badge="OFFLINE WALKTHROUGH COMPLETE",
            headline="Offline Fixture Walkthrough · Zero Live Sarvam Calls",
            subline="Run with --mode live and SARVAM_API_KEY for live STT / 105B / TTS synthesis",
            screenshot_key=None,
            audio_key=None,
            min_duration=7.0,
        ),
    ]


def _render_stage_image(
    ffmpeg_bin: str,
    stage: VideoStage,
    screenshot_path: Path | None,
    dest_png: Path,
    work_dir: Path,
    *,
    provenance_tag: str,
) -> None:
    font_b = _resolve_font(FONT_BOLD)
    font_r = _resolve_font(FONT_REG)
    if not font_b or not font_r:
        raise DemoRenderError("Required Windows UI fonts (Segoe UI / Arial) not found")

    badge_txt = work_dir / f"{stage.key}_badge.txt"
    head_txt = work_dir / f"{stage.key}_head.txt"
    sub_txt = work_dir / f"{stage.key}_sub.txt"
    prov_txt = work_dir / f"{stage.key}_prov.txt"
    badge_txt.write_text(stage.badge, encoding="utf-8")
    head_txt.write_text(stage.headline, encoding="utf-8")
    sub_txt.write_text(stage.subline, encoding="utf-8")
    prov_txt.write_text(provenance_tag, encoding="utf-8")

    fb = _ff_escape_path(font_b)
    fr = _ff_escape_path(font_r)
    tb = _ff_escape_path(badge_txt)
    th = _ff_escape_path(head_txt)
    ts = _ff_escape_path(sub_txt)
    tp = _ff_escape_path(prov_txt)

    if screenshot_path is None:
        # Clean editorial title / summary card on #FAF7F0 paper
        vf = (
            f"drawbox=x=0:y=0:w=1920:h=16:color={stage.accent_hex}:t=fill,"
            f"drawbox=x=120:y=290:w=420:h=50:color={stage.accent_hex}:t=fill,"
            f"drawtext=fontfile='{fb}':textfile='{tb}':fontcolor=#FFFFFF:fontsize=22:x=140:y=303,"
            f"drawtext=fontfile='{fb}':textfile='{th}':fontcolor=#16202A:fontsize=46:x=120:y=385,"
            f"drawtext=fontfile='{fr}':textfile='{ts}':fontcolor=#52606D:fontsize=27:x=120:y=465,"
            f"drawbox=x=0:y=980:w=1920:h=100:color=#16202A:t=fill,"
            f"drawtext=fontfile='{fr}':textfile='{tp}':fontcolor=#CBD5E1:fontsize=20:x=120:y=1018"
        )
        _run_tool(
            [
                ffmpeg_bin,
                "-y",
                "-f", "lavfi",
                "-i", "color=c=#FAF7F0:s=1920x1080:d=0.1",
                "-vf", vf,
                "-frames:v", "1",
                str(dest_png),
            ],
            label=f"render card {stage.key}",
        )
        return

    # Composite real CDP screenshot inside 1920x884 paper zone over a 196px ledger-ink footer
    vf = (
        "scale=1840:848:force_original_aspect_ratio=decrease,"
        "pad=1920:884:(ow-iw)/2:(oh-ih)/2:color=#FAF7F0,"
        "pad=1920:1080:0:0:color=#16202A,"
        f"drawbox=x=0:y=884:w=1920:h=6:color={stage.accent_hex}:t=fill,"
        f"drawbox=x=48:y=912:w=360:h=36:color={stage.accent_hex}:t=fill,"
        f"drawtext=fontfile='{fb}':textfile='{tb}':fontcolor=#FFFFFF:fontsize=18:x=64:y=921,"
        f"drawtext=fontfile='{fr}':textfile='{tp}':fontcolor=#94A3B8:fontsize=18:x=1180:y=921,"
        f"drawtext=fontfile='{fb}':textfile='{th}':fontcolor=#FAF7F0:fontsize=30:x=48:y=964,"
        f"drawtext=fontfile='{fr}':textfile='{ts}':fontcolor=#CBD5E1:fontsize=22:x=48:y=1014"
    )
    _run_tool(
        [
            ffmpeg_bin,
            "-y",
            "-i", str(screenshot_path),
            "-vf", vf,
            "-frames:v", "1",
            str(dest_png),
        ],
        label=f"compose frame {stage.key}",
    )


def _render_segment(
    ffmpeg_bin: str,
    image_png: Path,
    wav_path: Path | None,
    duration_s: float,
    dest_mp4: Path,
) -> None:
    if wav_path is None:
        _run_tool(
            [
                ffmpeg_bin,
                "-y",
                "-loop", "1",
                "-i", str(image_png),
                "-f", "lavfi",
                "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-t", f"{duration_s:.2f}",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "20",
                "-pix_fmt", "yuv420p",
                "-r", "30",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                str(dest_mp4),
            ],
            label=f"encode silent segment {dest_mp4.name}",
        )
        return

    _run_tool(
        [
            ffmpeg_bin,
            "-y",
            "-loop", "1",
            "-i", str(image_png),
            "-i", str(wav_path),
            "-filter_complex",
            "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,adelay=600|600,apad[a]",
            "-map", "0:v",
            "-map", "[a]",
            "-t", f"{duration_s:.2f}",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            "-c:a", "aac",
            "-b:a", "192k",
            str(dest_mp4),
        ],
        label=f"encode voiced segment {dest_mp4.name}",
    )


def assemble_walkthrough(
    report: dict[str, Any],
    *,
    mode: str,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    work_dir: Path,
    out_path: Path,
) -> dict[str, Any]:
    artifacts = report.get("artifacts") or {}
    screenshots: dict[str, str] = artifacts.get("screenshots") or {}
    audios: dict[str, str] = artifacts.get("audio") or {}

    provenance_tag = (
        "SYNTHETIC BULBUL AUDIO · LOCAL IN-MEMORY DISPATCH · EDITED WALKTHROUGH"
        if mode == "live"
        else "OFFLINE FIXTURE WALKTHROUGH · ZERO LIVE SARVAM CALLS"
    )
    stages = _build_stage_plan(report, mode=mode)
    rendered_stages: list[dict[str, Any]] = []
    segment_paths: list[Path] = []

    for stage in stages:
        shot: Path | None = None
        if stage.screenshot_key is not None:
            raw_shot = screenshots.get(stage.screenshot_key)
            if not raw_shot or not Path(raw_shot).is_file():
                raise DemoRenderError(f"Missing required stage screenshot: {stage.screenshot_key}")
            shot = Path(raw_shot)

        wav: Path | None = None
        wav_dur: float | None = None
        if stage.audio_key is not None:
            raw_wav = audios.get(stage.audio_key)
            if not raw_wav or not Path(raw_wav).is_file():
                raise DemoRenderError(f"Missing required stage audio: {stage.audio_key}")
            wav = Path(raw_wav)
            wav_dur = probe_wav_duration(ffprobe_bin, wav)

        dur = _compute_stage_duration(stage.min_duration, wav_dur)
        frame_png = work_dir / f"frame_{stage.key}.png"
        seg_mp4 = work_dir / f"seg_{stage.key}.mp4"
        _render_stage_image(ffmpeg_bin, stage, shot, frame_png, work_dir, provenance_tag=provenance_tag)
        _render_segment(ffmpeg_bin, frame_png, wav, dur, seg_mp4)
        segment_paths.append(seg_mp4)
        rendered_stages.append(
            {
                "key": stage.key,
                "duration_s": dur,
                "audio": stage.audio_key or "silence",
                "audio_duration_s": round(wav_dur, 2) if wav_dur is not None else 0.0,
            }
        )

    concat_list = work_dir / "concat.txt"
    concat_lines = [f"file '{str(p.resolve()).replace(chr(39), chr(39)*2)}'" for p in segment_paths]
    concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    staged_mp4 = work_dir / "walkthrough_staged.mp4"
    _run_tool(
        [
            ffmpeg_bin,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c", "copy",
            "-movflags", "+faststart",
            str(staged_mp4),
        ],
        label="concatenate MP4 walkthrough",
    )

    info = probe_media(ffprobe_bin, staged_mp4)
    streams = info.get("streams") or []
    codec_types = {s.get("codec_type") for s in streams}
    total_dur = float(info.get("format", {}).get("duration") or 0.0)
    if "video" not in codec_types or "audio" not in codec_types or total_dur <= 5.0:
        raise DemoRenderError(f"Output MP4 validation failed: streams={codec_types}, duration={total_dur}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(staged_mp4), str(out_path))
    return {
        "out_path": str(out_path),
        "bytes": out_path.stat().st_size,
        "duration_s": round(total_dur, 2),
        "streams": streams,
        "stages": rendered_stages,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a ~2-minute edited MP4 walkthrough from real JUGAAD browser captures."
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT_NAME,
        help=f"output MP4 path (only written after all assertions pass; default: {DEFAULT_OUT_NAME})",
    )
    parser.add_argument(
        "--mode",
        choices=("live", "offline"),
        default="live",
        help="live (synthetic Bulbul + Saaras + 105B, requires SARVAM_API_KEY) or offline (fixture only)",
    )
    parser.add_argument("--tts-lang", default="hi-IN", help="Bulbul TTS language code (default: hi-IN)")
    parser.add_argument("--browser", default=None, help="explicit Chromium/Chrome/Edge path")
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

    started = time.perf_counter()
    parser = build_parser()
    args = parser.parse_args(argv)

    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        print("SKIPPED: ffmpeg and ffprobe must be installed and on PATH", file=sys.stderr)
        return 2

    browser_path = bvc.find_browser(args.browser)
    if not browser_path:
        print("SKIPPED: no headless Chromium/Chrome/Edge binary found", file=sys.stderr)
        return 2

    client: Any = None
    secret: str | None = None
    if args.mode == "live":
        try:
            client = client_factory()
        except MissingAPIKeyError as exc:
            print(f"SKIPPED: {exc}", file=sys.stderr)
            return 2
        secret = getattr(client, "_api_key", None) or os.environ.get("SARVAM_API_KEY")

    out_path = Path(args.out).resolve()

    with tempfile.TemporaryDirectory(prefix="jugaad-demo-rec-", ignore_cleanup_errors=True) as tmp_dir:
        tmp = Path(tmp_dir)
        artifact_dir = tmp / "artifacts"
        render_dir = tmp / "render"
        render_dir.mkdir(parents=True, exist_ok=True)

        # Restrict live recording strictly to synthetic fixtures.
        bvc_args = argparse.Namespace(
            mode=args.mode,
            rule_audio=[],
            answer_audio=None,
            answer_text=bvc.DEFAULT_ANSWER_TEXT,
            expected_outcome="notify",
            tts_lang=args.tts_lang,
            browser=browser_path,
        )
        code, browser_report = bvc.run_browser_check(
            bvc_args,
            browser_path=browser_path,
            sarvam_client=client,
            secret_to_redact=secret,
            artifact_dir=artifact_dir,
        )
        if code != 0 or not browser_report.get("ok"):
            summary = {
                "ok": False,
                "published": False,
                "mode": args.mode,
                "failed_stage": browser_report.get("failed_stage"),
                "error": browser_report.get("error"),
                "call_budget": browser_report.get("call_budget"),
                "browser_cleanup": browser_report.get("browser_cleanup"),
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            print(f"FAILED [{summary['failed_stage']}]: {summary['error']}", file=sys.stderr)
            return 1

        try:
            video_info = assemble_walkthrough(
                browser_report,
                mode=args.mode,
                ffmpeg_bin=ffmpeg_bin,
                ffprobe_bin=ffprobe_bin,
                work_dir=render_dir,
                out_path=out_path,
            )
        except Exception as exc:
            msg = bvc._redact(f"{type(exc).__name__}: {exc}", secret)
            summary = {
                "ok": False,
                "published": False,
                "mode": args.mode,
                "failed_stage": "render_video",
                "error": msg,
                "call_budget": browser_report.get("call_budget"),
                "browser_cleanup": browser_report.get("browser_cleanup"),
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            print(f"FAILED [render_video]: {msg}", file=sys.stderr)
            return 1

        summary = {
            "ok": True,
            "published": True,
            "walkthrough_kind": "edited_stage_walkthrough",
            "mode": args.mode,
            "synthetic_audio_used": browser_report.get("synthetic_audio_used"),
            "audio_sources": browser_report.get("audio_sources"),
            "local_in_memory_dispatcher": True,
            "call_budget": browser_report.get("call_budget"),
            "browser_cleanup": browser_report.get("browser_cleanup"),
            "video": video_info,
            "total_elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
