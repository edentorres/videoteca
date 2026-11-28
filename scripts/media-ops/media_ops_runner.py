#!/usr/bin/env python3
"""
Scheduled-job runner for the media-ops container. Replaces what used to be host-level
cron/LaunchAgents with jobs running inside a single always-on container -- no dependency
on any particular host OS scheduler.

Each job is either interval-based (runs every N seconds, starting immediately) or
calendar-based (runs at a fixed time of day / day of week, does NOT run immediately on
container start -- matches how a real cron/launchd calendar trigger behaves).
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional

HEARTBEAT_FILE = os.environ.get("HEARTBEAT_FILE", "/tmp/media_ops_heartbeat")

LB_SYNC_SCRIPT = os.environ.get("LB_SYNC_SCRIPT", "/app/letterboxd_sync.py")
LB_SYNC_INTERVAL = int(os.environ.get("LB_SYNC_INTERVAL_SECONDS", "3600"))
JELLYFIN_COLLECTIONS_SCRIPT = os.environ.get("JELLYFIN_COLLECTIONS_SCRIPT", "/app/jellyfin_collections.py")
JELLYFIN_COLLECTIONS_INTERVAL = int(os.environ.get("JELLYFIN_COLLECTIONS_INTERVAL_SECONDS", "3600"))
LOOP_SLEEP = int(os.environ.get("LOOP_SLEEP_SECONDS", "5"))



def log(msg: str) -> None:
    print(msg, flush=True)


def touch_heartbeat() -> None:
    with open(HEARTBEAT_FILE, "w", encoding="utf-8") as fh:
        fh.write(str(int(time.time())))


def run_job(name: str, command: List[str], env_overrides: Optional[Dict[str, str]] = None) -> int:
    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)

    log(f"job_start name={name}")
    started = time.time()
    proc = subprocess.run(command, capture_output=True, text=True, env=env)
    elapsed = round(time.time() - started, 2)

    if proc.stdout:
        for line in proc.stdout.strip().splitlines():
            log(f"[{name}] {line}")
    if proc.stderr:
        for line in proc.stderr.strip().splitlines():
            log(f"[{name}][stderr] {line}")

    log(f"job_done name={name} exit={proc.returncode} elapsed_s={elapsed}")
    return proc.returncode


def interval_schedule(seconds: int) -> Callable[[datetime], datetime]:
    def _next(now: datetime) -> datetime:
        return now + timedelta(seconds=seconds)
    return _next


def daily_schedule(hour: int, minute: int) -> Callable[[datetime], datetime]:
    def _next(now: datetime) -> datetime:
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target
    return _next


def weekly_schedule(py_weekday: int, hour: int, minute: int) -> Callable[[datetime], datetime]:
    def _next(now: datetime) -> datetime:
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        days_ahead = (py_weekday - now.weekday()) % 7
        target += timedelta(days=days_ahead)
        if target <= now:
            target += timedelta(days=7)
        return target
    return _next


@dataclass
class Job:
    name: str
    command: List[str]
    schedule: Callable[[datetime], datetime]
    env_overrides: Optional[Dict[str, str]] = None
    # Interval jobs run once immediately on container start. Calendar jobs (daily/weekly)
    # do not -- a restart at 14:00 should not trigger the 03:00 job out of schedule.
    run_on_start: bool = True


def build_jobs() -> List[Job]:
    return [
        Job("letterboxd-sync", ["python", LB_SYNC_SCRIPT], interval_schedule(max(60, LB_SYNC_INTERVAL))),
        Job("jellyfin-collections", ["python", JELLYFIN_COLLECTIONS_SCRIPT],
            interval_schedule(max(300, JELLYFIN_COLLECTIONS_INTERVAL))),
    ]


def main() -> int:
    jobs = build_jobs()
    now0 = datetime.now()
    next_run: Dict[str, datetime] = {
        job.name: (now0 if job.run_on_start else job.schedule(now0)) for job in jobs
    }

    log("media_ops_started")
    while True:
        now = datetime.now()
        touch_heartbeat()

        for job in jobs:
            if now >= next_run[job.name]:
                try:
                    run_job(job.name, job.command, job.env_overrides)
                except Exception as exc:
                    log(f"job_error name={job.name} error={exc}")
                next_run[job.name] = job.schedule(datetime.now())
                log(f"job_next name={job.name} at={next_run[job.name].isoformat()}")

        time.sleep(max(1, LOOP_SLEEP))


if __name__ == "__main__":
    sys.exit(main())
