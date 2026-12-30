#!/usr/bin/env python3
"""Recognize a restricted Linux container before disabling AGY approvals."""

import os
from pathlib import Path
import re
import sys


def isolated(workspace):
    home = Path.home().resolve(strict=True)
    scratch = (home / '.cache' / 'agent-tmp').resolve(strict=True)
    workspace = Path(workspace)
    if not workspace.is_absolute() or workspace.resolve(strict=True) != Path.cwd():
        return False
    workspace = Path.cwd()
    if (workspace == home or workspace in home.parents or workspace == scratch
            or workspace in scratch.parents or scratch in workspace.parents):
        return False

    status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
    if (os.geteuid() == 0 or status['NoNewPrivs'].strip() != '1'
            or status['Seccomp'].strip() != '2'
            or any(int(status[key], 16) for key in ('CapEff', 'CapPrm', 'CapBnd', 'CapAmb'))):
        return False

    # Initial Linux namespace inodes from include/uapi/linux/nsfs.h.
    initial_namespaces = {'ipc': 0xEFFFFFFF, 'pid': 0xEFFFFFFC, 'net': 0xEFFFFFF9}
    if any(os.stat(f'/proc/self/ns/{name}').st_ino == initial
           for name, initial in initial_namespaces.items()):
        return False

    virtual_writes = {
        ('/proc', 'proc', '/'),
        ('/dev', 'tmpfs', '/'),
        ('/dev/pts', 'devpts', '/'),
        ('/dev/shm', 'tmpfs', '/'),
        ('/dev/mqueue', 'mqueue', '/'),
    }
    # Docker masks these proc entries with its private /dev/null.
    masked_proc = {'/proc/interrupts', '/proc/kcore', '/proc/keys',
                   '/proc/latency_stats', '/proc/timer_list'}
    mounts = {}
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        info, fs = line.split(' - ', 1)
        fields = info.split()
        root, mount = (re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), value)
                       for value in fields[3:5])
        kind = fs.split()[0]
        writable = 'rw' in fields[5].split(',')
        if mount in mounts or any(field.startswith('shared:') for field in fields[6:]):
            return False
        mounts[mount] = (kind, writable)
        if mount in ('/', str(workspace), str(scratch)):
            continue
        if (mount, kind, root) in virtual_writes:
            continue
        if mount in masked_proc and kind == 'tmpfs' and root == '/null':
            continue
        if writable:
            return False
        if mount.startswith(('/proc/', '/sys/')) and kind in ('proc', 'sysfs', 'cgroup2', 'tmpfs'):
            continue
        if mount == '/sys' and kind == 'sysfs':
            continue
        if not Path(mount).is_file():
            return False

    return (mounts.get('/') == ('overlay', False)
            and mounts.get('/proc/sys') == ('proc', False)
            and mounts.get('/proc/sysrq-trigger') == ('proc', False)
            and all(mounts.get(str(path), (None, False))[1] for path in (workspace, scratch)))


if __name__ == '__main__':
    try:
        sys.exit(0 if isolated(sys.argv[1]) else 1)
    except (OSError, ValueError, KeyError, IndexError):
        sys.exit(1)
