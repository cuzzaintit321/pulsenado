"""Collect local or remote Linux system telemetry as JSON lines."""

import contextlib
import json
import math
import os
import platform
import signal
import sys
import threading
import time
from pathlib import Path

import psutil as p

_VIRTUAL_DISK_PREFIXES = ('loop', 'ram', 'dm-', 'md', 'zram')


def _finite_float(value, default=0.0):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return default


def rates(current, previous, seconds):
    """Return non-negative per-second deltas for counter sequences."""
    if seconds <= 0:
        return [0.0] * len(current)
    return [max(0.0, a - b) / seconds for a, b in zip(current, previous, strict=False)]


def _cpu_model():
    try:
        cpuinfo = Path('/proc/cpuinfo').read_text(encoding='utf-8', errors='replace')
    except OSError:
        cpuinfo = ''
    for line in cpuinfo.splitlines():
        if line.startswith('model name') and ':' in line:
            model = line.split(':', 1)[1].strip()
            if model:
                return model
    return platform.machine() or 'Unknown CPU'


def _os_name():
    if Path('/etc/os-release').exists():
        try:
            return platform.freedesktop_os_release().get('PRETTY_NAME', 'Linux')
        except OSError:
            return 'Linux'
    return 'Linux'


def hardware():
    """Return static host identity, CPU model, kernel, and OS label."""
    return {
        'host': platform.node() or 'localhost',
        'model': _cpu_model(),
        'kernel': platform.release() or 'Linux',
        'os': _os_name(),
    }


def storage():
    """Return deduplicated mounted filesystem usage rows sorted with '/' first."""
    candidates = [('/', 'root', '')]
    with contextlib.suppress(OSError):
        candidates.extend((i.mountpoint, i.device, i.fstype) for i in p.disk_partitions())

    rows = {}
    for path, dev, fs in candidates:
        try:
            if not os.path.isdir(path):
                continue
            info = p.disk_usage(path)
        except OSError:
            continue
        percent = _finite_float(info.percent)
        rows[path] = [path, dev, fs, info.used, info.total, percent, info.free]
    return sorted(rows.values(), key=lambda row: (row[0] != '/', row[0]))


def sensors():
    """Return valid Linux hardware temperature readings in Celsius."""
    try:
        temps = p.sensors_temperatures()
    except (AttributeError, NotImplementedError, OSError):
        return []
    result = []
    for chip, group in temps.items():
        for reading in group:
            current = reading.current
            if (
                isinstance(current, (int, float))
                and not isinstance(current, bool)
                and math.isfinite(current)
                and -50 < current < 200
            ):
                result.append([chip, reading.label or chip, float(current)])
    return result


def processes():
    """Return running process rows: [pid, name, user, cpu_pct, rss_bytes, create_time]."""
    rows = []
    for proc in p.process_iter(['pid', 'name', 'username', 'memory_info', 'create_time']):
        try:
            info = proc.info
            cpu = max(0.0, _finite_float(proc.cpu_percent()))
            rss = max(0, int(getattr(info.get('memory_info'), 'rss', 0) or 0))
            created = _finite_float(info.get('create_time'))
            rows.append([
                proc.pid,
                info.get('name') or '?',
                info.get('username') or '?',
                cpu,
                rss,
                created,
            ])
        except (p.Error, OSError, ValueError):
            continue
    return rows


def _net_counters():
    try:
        nics = p.net_io_counters(pernic=True) or {}
    except (OSError, RuntimeError):
        return []
    return [v for k, v in nics.items() if k != 'lo']


def _disk_counters():
    try:
        disks = p.disk_io_counters(perdisk=True) or {}
    except (OSError, RuntimeError):
        return []
    return [
        v
        for k, v in disks.items()
        if not k.startswith(_VIRTUAL_DISK_PREFIXES)
        and not Path('/sys/class/block', k, 'partition').exists()
    ]


class Monitor:
    """Stateful Linux telemetry sampler computing interval rates between samples."""

    def __init__(self):
        self.info = hardware()
        self.last = None
        self.slow = {}
        self.refresh = -1.0
        p.cpu_percent(percpu=True)

    def sample(self):
        """Capture one telemetry snapshot dictionary."""
        now = time.monotonic()
        if self.refresh < 0 or now >= self.refresh:
            self.slow = {'drives': storage(), 'temps': sensors()}
            self.refresh = now + 5.0

        net = _net_counters()
        disks = _disk_counters()
        counters = [
            sum(x.bytes_recv for x in net),
            sum(x.bytes_sent for x in net),
            sum(x.read_bytes for x in disks),
            sum(x.write_bytes for x in disks),
        ]
        speed = rates(counters, self.last[1], now - self.last[0]) if self.last else [0.0] * 4
        self.last = (now, counters)

        ram = p.virtual_memory()
        swap = p.swap_memory()
        raw_cores = p.cpu_percent(percpu=True) or [0.0]
        cores = [min(100.0, max(0.0, _finite_float(c))) for c in raw_cores]
        try:
            uptime = max(0, int(time.time() - p.boot_time()))
        except OSError:
            uptime = 0

        return {
            **self.info,
            **self.slow,
            'cores': cores,
            'cpu': sum(cores) / len(cores),
            'ram': [ram.total - ram.available, ram.total, _finite_float(ram.percent)],
            'cache': int(getattr(ram, 'cached', 0) or 0),
            'swap': [swap.used, swap.total, _finite_float(swap.percent)],
            'speed': speed,
            'totals': counters,
            'uptime': uptime,
            'procs': processes(),
        }


def main():
    """Stream telemetry JSON lines once per second until interrupted or pipe closes."""
    stop = threading.Event()

    def _request_stop(_signum, _frame):
        stop.set()

    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)

    monitor = Monitor()
    try:
        while not stop.is_set():
            print(json.dumps(monitor.sample(), allow_nan=False), flush=True)
            stop.wait(1.0)
    except BrokenPipeError:
        with contextlib.suppress(OSError):
            sys.stdout.close()
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
