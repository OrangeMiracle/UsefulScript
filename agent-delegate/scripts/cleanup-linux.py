#!/usr/bin/env python3
"""Reclaim only Linux delegate runs that opted into managed retention."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
from datetime import datetime

AGENTS = ("agy", "claude", "codex", "devin")
RUN_ID = r"\d{8}T\d{6}Z-\d+-[0-9a-f]{8}"
DAY = 86400
MARKER = ".retention-v1"


def owned(path, kind):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return kind(info.st_mode) and info.st_uid == os.getuid()


def children(path):
    if owned(path, stat.S_ISDIR):
        yield from path.iterdir()


def remove_tree(path):
    if owned(path, stat.S_ISDIR):
        shutil.rmtree(path)
        print(f"removed {path}")


def prune_run(path, cache, now, *, finish=False):
    pending = path.name.startswith(".pending.")
    run_id = path.name.removeprefix(".pending.")
    if not re.fullmatch(RUN_ID, run_id) or not owned(path, stat.S_ISDIR):
        return
    marker = path / MARKER
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # A second cleaner may have removed the directory while we opened the lock.
        if not owned(path, stat.S_ISDIR) or not os.path.samestat(path.lstat(), os.fstat(fd)):
            return
        managed = owned(marker, stat.S_ISREG)
        if managed and marker.read_text().strip() != str(cache):
            return
        if not managed and not pending:
            return
        state = None
        status_file = path / "status.json"
        if not pending and owned(status_file, stat.S_ISREG):
            try:
                status = json.loads(status_file.read_text())
                state = status["status"] if status["run_id"] == run_id else None
                age = now - datetime.fromisoformat(status["finished_at_utc"]).timestamp()
            except (KeyError, TypeError, ValueError, AttributeError):
                state = None
        if state not in ("done", "failed"):
            if finish:
                return
            # The first unlocked observation is an upper bound on when the run died.
            orphan = path / ".abandoned-since"
            if not orphan.exists():
                orphan.touch(exist_ok=False)
                return
            if not owned(orphan, stat.S_ISREG):
                return
            age = now - orphan.stat().st_mtime
        scratch = cache / run_id
        if managed and (state == "done" or (not finish and age >= 3 * DAY)):
            remove_tree(scratch)
        if not finish and age >= {"done": 7, "failed": 14}.get(state, 3) * DAY:
            if not managed or (not scratch.exists() and not scratch.is_symlink()):
                remove_tree(path)
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    home = Path.home()
    parser.add_argument("--runs", type=Path, default=home / ".local/state/agent-delegate/runs")
    parser.add_argument("--cache", type=Path, default=home / ".cache/agent-tmp/delegate/managed-v1")
    parser.add_argument("--metrics", type=Path, default=home / ".local/state/agent-delegate/metrics")
    parser.add_argument("--finish", type=Path, help="check only a newly published run")
    args = parser.parse_args()
    cache = args.cache.absolute()
    if cache.resolve() != cache or not owned(cache, stat.S_ISDIR):
        # A missing cache root is normal before the first delegation.
        if cache.exists() or cache.is_symlink():
            parser.error("unsafe cache root")
    now = time.time()
    if args.finish:
        prune_run(args.finish, cache, now, finish=True)
        return
    errors = False
    for agent in AGENTS:
        for item in children(args.runs / agent):
            candidates = [item] if item.name.startswith(".pending.") else children(item)
            for run in candidates:
                try:
                    prune_run(run, cache, now)
                except FileNotFoundError:
                    continue
                except OSError as error:
                    print(f"cleanup failed for {run}: {error}", file=os.sys.stderr)
                    errors = True
    for metric in children(args.metrics):
        if re.fullmatch(r"(\.pending-)?delegate-v1-" + RUN_ID + r"\.json", metric.name) and owned(metric, stat.S_ISREG):
            try:
                days = 3 if metric.name.startswith(".pending-") else 90
                if now - metric.stat().st_mtime >= days * DAY:
                    metric.unlink()
                    print(f"removed {metric}")
            except FileNotFoundError:
                continue
            except OSError as error:
                print(f"cleanup failed for {metric}: {error}", file=os.sys.stderr)
                errors = True
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

