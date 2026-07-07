#!/usr/bin/env python3
"""Wait for expected survey output files without transcript-level micro-polling."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def nonempty(path: Path) -> bool:
    try:
        return path.exists() and path.stat().st_size > 0
    except OSError:
        return False


def json_error(path: Path) -> str | None:
    try:
        json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - this is a CLI validator.
        return str(exc)
    return None


def format_paths(paths: list[Path], limit: int = 5) -> str:
    shown = [str(path) for path in paths[:limit]]
    if len(paths) > limit:
        shown.append(f"... +{len(paths) - limit} more")
    return ", ".join(shown)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Block until expected files exist and are non-empty."
    )
    parser.add_argument("paths", nargs="+", help="Expected non-empty output paths.")
    parser.add_argument("--json", dest="json_paths", action="append", default=[], help="Expected JSON file to validate. May be repeated.")
    parser.add_argument("--timeout", type=float, default=None, help="Timeout in seconds. Default: 3600. Do not combine with --once.")
    parser.add_argument("--interval", type=float, default=None, help="Polling interval in seconds. Default: 60. Do not combine with --once.")
    parser.add_argument("--label", default="outputs", help="Short label for status lines.")
    parser.add_argument("--once", action="store_true", help="Check once and return immediately; do not sleep.")
    parser.add_argument(
        "--failure-marker",
        action="append",
        default=[],
        help="If this non-empty file appears, stop with status 3. May be repeated.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.once and (args.timeout is not None or args.interval is not None):
        print("FAIL: --once is an audit-only mode; do not combine it with --timeout or --interval", file=sys.stderr)
        return 2

    timeout = 3600.0 if args.timeout is None else args.timeout
    interval = 60.0 if args.interval is None else args.interval

    if timeout <= 0 and not args.once:
        print("FAIL: --timeout must be positive", file=sys.stderr)
        return 2
    if interval <= 0:
        print("FAIL: --interval must be positive", file=sys.stderr)
        return 2

    expected = [Path(path) for path in args.paths]
    json_paths = [Path(path) for path in args.json_paths]
    failure_markers = [Path(path) for path in args.failure_marker]

    started = time.monotonic()
    deadline = started + timeout

    while True:
        failed = [path for path in failure_markers if nonempty(path)]
        if failed:
            print(f"FAIL {args.label}: failure marker appeared: {format_paths(failed)}")
            return 3

        missing = [path for path in expected if not nonempty(path)]
        invalid_json: list[tuple[Path, str]] = []
        if not missing:
            for path in json_paths:
                if not nonempty(path):
                    missing.append(path)
                    continue
                err = json_error(path)
                if err:
                    invalid_json.append((path, err))

        if not missing and not invalid_json:
            elapsed = int(time.monotonic() - started)
            print(f"READY {args.label}: {len(expected)} file(s) ready after {elapsed}s")
            return 0

        if args.once:
            if missing:
                print(f"MISSING {args.label}: {format_paths(missing)}")
            for path, err in invalid_json[:5]:
                print(f"INVALID {args.label}: {path}: {err}")
            if len(invalid_json) > 5:
                print(f"INVALID {args.label}: ... +{len(invalid_json) - 5} more invalid JSON files")
            return 2

        now = time.monotonic()
        if now >= deadline:
            elapsed = int(now - started)
            if missing:
                print(f"TIMEOUT {args.label}: missing after {elapsed}s: {format_paths(missing)}")
            for path, err in invalid_json[:5]:
                print(f"TIMEOUT {args.label}: invalid JSON {path}: {err}")
            if len(invalid_json) > 5:
                print(f"TIMEOUT {args.label}: ... +{len(invalid_json) - 5} more invalid JSON files")
            return 2

        elapsed = int(now - started)
        remaining = int(deadline - now)
        if missing:
            print(
                f"WAITING {args.label}: elapsed={elapsed}s remaining={remaining}s "
                f"missing={len(missing)} first={missing[0]}",
                flush=True,
            )
        elif invalid_json:
            print(
                f"WAITING {args.label}: elapsed={elapsed}s remaining={remaining}s "
                f"invalid_json={len(invalid_json)} first={invalid_json[0][0]}",
                flush=True,
            )
        time.sleep(min(interval, max(0.0, deadline - time.monotonic())))


if __name__ == "__main__":
    raise SystemExit(main())
