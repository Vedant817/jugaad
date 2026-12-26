"""Verify the Samvaad (Sarvam Voice Agents) import bundle in ``examples/samvaad/``.

Default mode is fully offline: it loads ``openapi.production.json`` and
``blueprint.production.json`` and checks the tool contract the bundle must
have before anyone imports it into Samvaad (OpenAPI 3.1.0, exactly the three
expected operations, production server URL, blueprint/spec consistency, and
the safety invariants in the system prompt). No network is used.

``--live BASE_URL`` additionally fetches the live ``/agent/openapi.json`` and
``/agent/blueprint`` and compares them with the bundle, then runs a *safe*
call sequence against the live tool endpoints: compile-and-verify with the
two known Hinglish fixture utterances, clarify with a fixed negative answer,
and execute **only** with ``dry_run: true``. This script never sends
``dry_run: false`` and never sends an Authorization header, so it cannot
dispatch anything; against a deployment that later sets
``JUGAAD_AGENT_TOKEN`` its POSTs will simply return 401 and be reported.

Stdlib only. Prints one compact JSON summary to stdout (no secrets, no
headers, no request bodies) and exits nonzero on any mismatch.

This proves the HTTPS tool contract only. It does **not** import anything
into Samvaad and makes no live Samvaad voice call.
"""
from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PRODUCTION_BASE_URL = "https://jugaad-eight.vercel.app"
EXPECTED_OPENAPI_VERSION = "3.1.0"
EXPECTED_PATHS: dict[str, str] = {
    "/agent/tools/compile-and-verify": "jugaad_compile_and_verify",
    "/agent/tools/clarify": "jugaad_clarify_conflict",
    "/agent/tools/execute": "jugaad_execute_policy",
}
EXPECTED_OPERATION_IDS = list(EXPECTED_PATHS.values())
# Substrings (matched case-insensitively) the blueprint system prompt must keep:
# the agent never decides conflicts itself, relays the witness question
# verbatim, and never claims an action was sent without a receipt_id.
PROMPT_INVARIANTS = ("never decide", "verbatim", "receipt_id")

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE_DIR = REPO_ROOT / "examples" / "samvaad"
SPEC_FILENAME = "openapi.production.json"
BLUEPRINT_FILENAME = "blueprint.production.json"

# Two known Hinglish fixture utterances (fixtures/sessions/hinglish_session.json)
# and a fixed answer, used only by the --live safe sequence with parser=fixture.
FIXTURE_UTTERANCES = [
    "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, "
    "toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
    "Sunday ko kisi ke liye notification nahi chahiye.",
]
CLARIFY_ANSWER = "Sunday ko notification nahi chahiye"
# Explicitly safe dry-run probe: a Monday state cannot trigger the Sunday
# suppression rule, and dry_run=True means nothing is dispatched or persisted.
SAFE_EVENT = "balance_updated"
SAFE_STATE = {
    "customer": {"balance": 6000, "name": "Kumar"},
    "context": {"day": "monday", "hour": 10},
}


def load_bundle(bundle_dir: str | Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load (openapi_spec, blueprint) from the bundle directory."""
    directory = Path(bundle_dir) if bundle_dir is not None else DEFAULT_BUNDLE_DIR
    spec = json.loads((directory / SPEC_FILENAME).read_text(encoding="utf-8"))
    blueprint = json.loads((directory / BLUEPRINT_FILENAME).read_text(encoding="utf-8"))
    return spec, blueprint


def extract_operation_ids(spec: Any) -> dict[str, str | None]:
    """Map each spec path to its POST operationId (None when absent)."""
    paths = spec.get("paths") if isinstance(spec, dict) else None
    if not isinstance(paths, dict):
        return {}
    out: dict[str, str | None] = {}
    for path, item in paths.items():
        post = item.get("post") if isinstance(item, dict) else None
        out[path] = post.get("operationId") if isinstance(post, dict) else None
    return out


def _server_url(spec: Any) -> str | None:
    if not isinstance(spec, dict):
        return None
    servers = spec.get("servers")
    if isinstance(servers, list) and servers and isinstance(servers[0], dict):
        url = servers[0].get("url")
        return url if isinstance(url, str) else None
    return None


def validate_bundle(
    spec: Any,
    blueprint: Any,
    expected_base_url: str = PRODUCTION_BASE_URL,
) -> list[str]:
    """Return a list of contract violations in a bundle (empty when valid)."""
    errors: list[str] = []
    base = expected_base_url.rstrip("/")

    if not isinstance(spec, dict):
        return ["openapi spec must be a JSON object"]
    if spec.get("openapi") != EXPECTED_OPENAPI_VERSION:
        errors.append(
            f"openapi version must be {EXPECTED_OPENAPI_VERSION!r}, got {spec.get('openapi')!r}"
        )

    server = _server_url(spec)
    if server != base:
        errors.append(f"spec servers[0].url must be {base!r}, got {server!r}")

    operation_ids = extract_operation_ids(spec)
    if set(operation_ids) != set(EXPECTED_PATHS):
        errors.append(
            "spec paths must be exactly "
            f"{sorted(EXPECTED_PATHS)}, got {sorted(operation_ids)}"
        )
    for path, expected_op in EXPECTED_PATHS.items():
        actual_op = operation_ids.get(path)
        if actual_op is None:
            errors.append(f"missing operationId for path {path!r}")
        elif actual_op != expected_op:
            errors.append(
                f"operationId for {path!r} must be {expected_op!r}, got {actual_op!r}"
            )

    if not isinstance(blueprint, dict):
        errors.append("blueprint must be a JSON object")
        return errors

    tools = blueprint.get("tools")
    if tools != EXPECTED_OPERATION_IDS:
        errors.append(
            f"blueprint tools must exactly match {EXPECTED_OPERATION_IDS}, got {tools!r}"
        )
    elif set(operation_ids.values()) != set(tools):
        errors.append("blueprint tools do not match the spec operationIds")

    expected_openapi_url = f"{base}/agent/openapi.json"
    if blueprint.get("openapi_url") != expected_openapi_url:
        errors.append(
            f"blueprint openapi_url must be {expected_openapi_url!r}, "
            f"got {blueprint.get('openapi_url')!r}"
        )

    prompt = blueprint.get("system_prompt")
    if not isinstance(prompt, str):
        errors.append("blueprint system_prompt must be a string")
    else:
        lowered = prompt.lower()
        for invariant in PROMPT_INVARIANTS:
            if invariant not in lowered:
                errors.append(
                    f"system prompt is missing safety invariant {invariant!r}"
                )
    return errors


def compare_live(
    bundle_spec: dict[str, Any],
    bundle_blueprint: dict[str, Any],
    live_spec: Any,
    live_blueprint: Any,
) -> list[str]:
    """Return contract violations between the bundle and the live responses."""
    errors: list[str] = []
    if extract_operation_ids(live_spec) != extract_operation_ids(bundle_spec):
        errors.append("live spec operationIds do not match the bundle spec")
    if not isinstance(live_blueprint, dict) or live_blueprint.get("tools") != bundle_blueprint.get("tools"):
        errors.append("live blueprint tools do not match the bundle blueprint")
    if _server_url(live_spec) != _server_url(bundle_spec):
        errors.append(
            f"live spec server {_server_url(live_spec)!r} does not match "
            f"bundle server {_server_url(bundle_spec)!r}"
        )
    return errors


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> tuple[int, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        exc.close()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError as decode_exc:
            raise RuntimeError(f"{method} {url} returned HTTP {exc.code} with a non-JSON body") from decode_exc


def _fingerprint_prefix(value: Any) -> str | None:
    return value[:16] if isinstance(value, str) and value else None


def run_live_sequence(base: str, timeout: float = 60.0) -> tuple[dict[str, Any], list[str]]:
    """Safe live sequence: compile -> clarify -> dry-run execute only."""
    errors: list[str] = []
    sequence: dict[str, Any] = {}

    status, compiled = _http_json(
        "POST",
        f"{base}/agent/tools/compile-and-verify",
        {"utterances": FIXTURE_UTTERANCES, "parser": "fixture", "lang": "hi-Latn"},
        timeout=timeout,
    )
    compile_summary: dict[str, Any] = {
        "status": status,
        "ok": compiled.get("ok") if isinstance(compiled, dict) else None,
        "conflicts": len(compiled.get("conflicts") or []) if isinstance(compiled, dict) else None,
        "fingerprint_prefix": _fingerprint_prefix(compiled.get("fingerprint") if isinstance(compiled, dict) else None),
    }
    sequence["compile"] = compile_summary
    fingerprint = compiled.get("fingerprint") if isinstance(compiled, dict) else None
    if status != 200 or not isinstance(fingerprint, str) or not fingerprint:
        errors.append(f"compile-and-verify failed (status {status}); stopping live sequence")
        sequence["clarify"] = {"attempted": False, "reason": "compile did not return a fingerprint"}
        sequence["execute_dry_run"] = {"attempted": False, "reason": "compile did not return a fingerprint"}
        return sequence, errors

    status, clarified = _http_json(
        "POST",
        f"{base}/agent/tools/clarify",
        {
            "fingerprint": fingerprint,
            "answer": CLARIFY_ANSWER,
            "lang": "hi-Latn",
            "use_prism": False,
        },
        timeout=timeout,
    )
    analysis = clarified.get("analysis") if isinstance(clarified, dict) else None
    clarify_summary: dict[str, Any] = {
        "status": status,
        "ok": analysis.get("ok") if isinstance(analysis, dict) else None,
        "conflicts": len(analysis.get("conflicts") or []) if isinstance(analysis, dict) else None,
        "preferred_rule": clarified.get("preferred_rule") if isinstance(clarified, dict) else None,
        "fingerprint_prefix": _fingerprint_prefix(clarified.get("fingerprint") if isinstance(clarified, dict) else None),
    }
    sequence["clarify"] = clarify_summary
    new_fingerprint = clarified.get("fingerprint") if isinstance(clarified, dict) else None
    if status != 200:
        sequence["execute_dry_run"] = {"attempted": False, "reason": f"clarify returned status {status}"}
        errors.append(f"clarify failed (status {status}); dry-run execute skipped")
        return sequence, errors
    if not (
        isinstance(new_fingerprint, str)
        and new_fingerprint
        and isinstance(analysis, dict)
        and analysis.get("ok") is True
        and analysis.get("conflicts") == []
    ):
        reason = "clarify response shape did not give a verified-clean fingerprint/analysis"
        sequence["execute_dry_run"] = {"attempted": False, "reason": reason}
        errors.append(f"dry-run execute skipped: {reason}")
        return sequence, errors

    # dry_run is hard-coded True here; this verifier must never dispatch.
    execute_payload = {
        "fingerprint": new_fingerprint,
        "event": SAFE_EVENT,
        "state": SAFE_STATE,
        "dry_run": True,
    }
    assert execute_payload["dry_run"] is True
    status, executed = _http_json(
        "POST", f"{base}/agent/tools/execute", execute_payload, timeout=timeout
    )
    receipt = executed.get("receipt") if isinstance(executed, dict) else None
    receipt_id = receipt.get("receipt_id") if isinstance(receipt, dict) else None
    sequence["execute_dry_run"] = {
        "attempted": True,
        "status": status,
        "dry_run": True,
        "receipt_present": bool(receipt_id),
        "receipt_id_prefix": receipt_id[:16] if isinstance(receipt_id, str) else None,
    }
    if status != 200 or not receipt_id:
        errors.append(f"dry-run execute failed (status {status}, receipt_present={bool(receipt_id)})")
    return sequence, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--live",
        metavar="BASE_URL",
        default=None,
        help="also compare against the live deployment at BASE_URL and run the safe compile/clarify/dry-run sequence",
    )
    parser.add_argument(
        "--bundle-dir",
        default=None,
        help="bundle directory (default: examples/samvaad next to this repo)",
    )
    parser.add_argument("--timeout", type=float, default=60.0, help="per-request timeout in seconds")
    args = parser.parse_args(argv)

    errors: list[str] = []
    summary: dict[str, Any] = {"mode": "live" if args.live else "offline"}
    try:
        spec, blueprint = load_bundle(args.bundle_dir)
    except (OSError, json.JSONDecodeError) as exc:
        summary.update(ok=False, errors=[f"could not load bundle: {exc}"])
        print(json.dumps(summary, ensure_ascii=False))
        return 1

    errors.extend(validate_bundle(spec, blueprint))
    summary["bundle"] = {
        "openapi_version": spec.get("openapi") if isinstance(spec, dict) else None,
        "server": _server_url(spec),
        "paths": sorted(extract_operation_ids(spec)),
        "operation_ids": list(EXPECTED_OPERATION_IDS),
        "tools": blueprint.get("tools") if isinstance(blueprint, dict) else None,
        "openapi_url": blueprint.get("openapi_url") if isinstance(blueprint, dict) else None,
    }

    if args.live:
        base = args.live.rstrip("/")
        summary["live_base_url"] = base
        try:
            openapi_status, live_spec = _http_json(
                "GET", f"{base}/agent/openapi.json", timeout=args.timeout
            )
            blueprint_status, live_blueprint = _http_json(
                "GET", f"{base}/agent/blueprint", timeout=args.timeout
            )
        except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            errors.append(f"live fetch failed: {exc}")
            summary.update(ok=False, errors=errors)
            print(json.dumps(summary, ensure_ascii=False))
            return 1
        live_errors = compare_live(spec, blueprint, live_spec, live_blueprint)
        summary["live_check"] = {
            "openapi_status": openapi_status,
            "blueprint_status": blueprint_status,
            "operation_ids_match": extract_operation_ids(live_spec) == extract_operation_ids(spec),
            "tools_match": isinstance(live_blueprint, dict)
            and live_blueprint.get("tools") == blueprint.get("tools"),
            "server_match": _server_url(live_spec) == _server_url(spec),
            "errors": live_errors,
        }
        if openapi_status != 200 or blueprint_status != 200:
            errors.append(
                f"live GET status not 200 (openapi={openapi_status}, blueprint={blueprint_status})"
            )
        errors.extend(live_errors)
        try:
            sequence, sequence_errors = run_live_sequence(base, timeout=args.timeout)
        except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            sequence, sequence_errors = {}, [f"live sequence failed: {exc}"]
        summary["sequence"] = sequence
        errors.extend(sequence_errors)

    summary["ok"] = not errors
    summary["errors"] = errors
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
