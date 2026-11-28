#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path


CONFIG_PATHS = (
    Path.home() / ".config" / "media-ops" / "alerts.env",
    Path.home() / ".config" / "media-ops.env",
)


def load_env_file() -> None:
    for path in CONFIG_PATHS:
        if not path.exists():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())
        break


def _config() -> dict[str, str]:
    load_env_file()
    return {
        "enabled": os.environ.get("NTFY_ENABLED", "false").strip().lower(),
        "url": os.environ.get("NTFY_URL", "").strip(),
        "topic": os.environ.get("NTFY_TOPIC", "").strip(),
        "token": os.environ.get("NTFY_TOKEN", "").strip(),
    }


def _base_url_and_topic(url: str, topic: str) -> tuple[str, str]:
    """Return (base_url, topic) for ntfy JSON API.

    ntfy JSON mode requires POSTing to the base URL with 'topic' in the payload.
    If a full topic URL is given (https://ntfy.sh/mytopic), split it.
    """
    if topic and not topic.startswith("http"):
        return "https://ntfy.sh", topic
    if url:
        for prefix in ("https://ntfy.sh/", "http://ntfy.sh/"):
            if url.startswith(prefix):
                return url[: len(prefix) - 1], url[len(prefix):]
        # self-hosted: URL is already the base, topic separate
        if topic:
            return url.rstrip("/"), topic
        return url, ""
    return "", ""


def send_ntfy(title: str, message: str, tags: str = "", priority: str = "default") -> bool:
    cfg = _config()
    if cfg["enabled"] not in {"1", "true", "yes", "on"}:
        return False

    base_url, topic = _base_url_and_topic(cfg["url"], cfg["topic"])
    if not base_url or not topic:
        return False

    payload: dict = {"topic": topic, "message": message}
    if title:
        payload["title"] = title
    if tags:
        payload["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
    if priority and priority != "default":
        payload["priority"] = priority

    req = urllib.request.Request(
        base_url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    if cfg["token"]:
        req.add_header("Authorization", f"Bearer {cfg['token']}")

    with urllib.request.urlopen(req, timeout=15):
        return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--message", required=True)
    parser.add_argument("--tags", default="")
    parser.add_argument("--priority", default="default")
    args = parser.parse_args()

    try:
        sent = send_ntfy(args.title, args.message, tags=args.tags, priority=args.priority)
    except Exception as exc:
        print(f"notify failed: {exc}", file=sys.stderr)
        return 1

    print("sent" if sent else "skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
