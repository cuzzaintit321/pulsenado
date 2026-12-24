#!/usr/bin/python3
"""Desktop GTK4/Libadwaita/WebKitGTK host and SSH telemetry controller for PulseNado."""

# subprocess is strictly used with validated batch-mode OpenSSH targets, '--', and shell=False.
import contextlib
import json
import math
import os
import re
import selectors
import shutil
import signal
import subprocess  # noqa: S404  # nosec B404
import sys
import threading
import time
from pathlib import Path

import psutil

from collector import Monitor

ROOT = Path(__file__).resolve().parent
APP_ID = 'io.github.cuzzaintit321.PulseNado'
MAX_SSH_TARGET_LEN = 253
MAX_REMOTE_LINE_BYTES = 2 * 1024 * 1024
REMOTE_SAMPLE_TIMEOUT_S = 15.0
ALLOWED_UI_METHODS = frozenset({'update', 'notice'})

_SSH_USER_RE = re.compile(r'\A[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}\Z')
_SSH_HOST_RE = re.compile(r'\A[a-zA-Z0-9_](?:[a-zA-Z0-9_.-]{0,251}[a-zA-Z0-9_])?\Z')


def _is_finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _reject_json_constant(constant):
    raise ValueError(f'Invalid JSON numeric constant: {constant}')


def parse_ssh_target(target, port=None):
    """Validate and split an SSH alias or user@host[:port] destination."""
    if not isinstance(target, str) or not target or len(target) > MAX_SSH_TARGET_LEN:
        raise ValueError('Enter a host alias or user@hostname')
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) >= 127 for ch in target):
        raise ValueError('Enter a host alias or user@hostname')

    parsed_port = None
    target_host = target
    if port is None and ':' in target:
        target_host, port_text = target.rsplit(':', 1)
        if not port_text or not all('0' <= ch <= '9' for ch in port_text):
            raise ValueError('Enter a valid SSH port (1-65535)')
        parsed_port = int(port_text)
    elif port is not None:
        if type(port) is not int:
            raise ValueError('Enter a valid SSH port (1-65535)')
        parsed_port = port

    if parsed_port is not None and not (1 <= parsed_port <= 65535):
        raise ValueError('Enter a valid SSH port (1-65535)')

    if not target_host or ':' in target_host or target_host.startswith(('-', '.')) or '..' in target_host:
        raise ValueError('Enter a host alias or user@hostname')

    if '@' in target_host:
        if target_host.count('@') != 1:
            raise ValueError('Enter a host alias or user@hostname')
        user, hostname = target_host.split('@', 1)
        if not _SSH_USER_RE.fullmatch(user) or user.endswith(('.', '-')) or '..' in user:
            raise ValueError('Enter a host alias or user@hostname')
    else:
        hostname = target_host

    if not _SSH_HOST_RE.fullmatch(hostname) or '..' in hostname:
        raise ValueError('Enter a host alias or user@hostname')

    return target_host, parsed_port


def remote_command(host, port=None):
    """Build a hardened, non-interactive OpenSSH command list for read-only telemetry."""
    target_host, parsed_port = parse_ssh_target(host, port=port)
    ssh_bin = shutil.which('ssh')
    if not ssh_bin:
        raise RuntimeError('OpenSSH client (ssh) was not found in PATH.')
    cmd = [
        ssh_bin,
        '-T',
        '-o', 'BatchMode=yes',
        '-o', 'StrictHostKeyChecking=yes',
        '-o', 'ConnectTimeout=6',
        '-o', 'ServerAliveInterval=5',
        '-o', 'ServerAliveCountMax=2',
        '-o', 'ClearAllForwardings=yes',
        '-o', 'ForwardAgent=no',
        '-o', 'PermitLocalCommand=no',
    ]
    if parsed_port is not None:
        cmd.extend(['-p', str(parsed_port)])
    cmd.extend(['--', target_host, 'python3 -'])
    return cmd


def validate_sample_payload(data):
    """Verify structure and finite numeric types for local or remote telemetry snapshots."""
    if not isinstance(data, dict):
        raise ValueError('Telemetry payload must be a JSON object')

    for key in ('host', 'os', 'model', 'kernel'):
        val = data.get(key)
        if not isinstance(val, str) or len(val) > 4096:
            raise ValueError(f'Invalid string field: {key}')

    for key in ('uptime', 'cpu', 'cache'):
        val = data.get(key)
        if not _is_finite_number(val) or (key in ('uptime', 'cache') and val < 0):
            raise ValueError(f'Invalid numeric field: {key}')

    cores = data.get('cores')
    if (
        not isinstance(cores, list)
        or not (1 <= len(cores) <= 4096)
        or not all(_is_finite_number(v) for v in cores)
    ):
        raise ValueError('Invalid cores list')

    for key, length in (('ram', 3), ('swap', 3), ('speed', 4), ('totals', 4)):
        seq = data.get(key)
        if not isinstance(seq, list) or len(seq) != length or not all(_is_finite_number(v) for v in seq):
            raise ValueError(f'Invalid vector field: {key}')

    drives = data.get('drives')
    if not isinstance(drives, list) or len(drives) > 1024:
        raise ValueError('Invalid drives list')
    for row in drives:
        if (
            not isinstance(row, list)
            or len(row) != 7
            or not all(isinstance(row[i], str) for i in range(3))
            or not all(_is_finite_number(row[i]) for i in range(3, 7))
        ):
            raise ValueError('Invalid drive entry')

    temps = data.get('temps')
    if not isinstance(temps, list) or len(temps) > 1024:
        raise ValueError('Invalid temps list')
    for row in temps:
        if (
            not isinstance(row, list)
            or len(row) != 3
            or not isinstance(row[0], str)
            or not isinstance(row[1], str)
            or not _is_finite_number(row[2])
        ):
            raise ValueError('Invalid temperature entry')

    procs = data.get('procs')
    if not isinstance(procs, list) or len(procs) > 32768:
        raise ValueError('Invalid procs list')
    for row in procs:
        if (
            not isinstance(row, list)
            or len(row) != 6
            or type(row[0]) is not int
            or row[0] < 0
            or not isinstance(row[1], str)
            or not isinstance(row[2], str)
            or not all(_is_finite_number(row[i]) for i in range(3, 6))
        ):
            raise ValueError('Invalid process entry')

    return data


def parse_sample_json(raw_line):
    """Parse one telemetry JSON line while rejecting NaN/Infinity and invalid schemas."""
    data = json.loads(raw_line, parse_constant=_reject_json_constant)
    return validate_sample_payload(data)


def _terminate_child(child):
    if child.poll() is not None:
        return
    try:
        child.terminate()
        child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=2)
    except OSError:
        pass


def stream_remote_samples(
    host,
    token,
    on_sample,
    *,
    command_builder=remote_command,
    collector_path=None,
    line_limit=MAX_REMOTE_LINE_BYTES,
    read_timeout=REMOTE_SAMPLE_TIMEOUT_S,
):
    """Stream bounded, timeout-enforced JSON telemetry lines from a validated SSH host."""
    cmd = command_builder(host)
    script = collector_path or (ROOT / 'collector.py')
    selector = selectors.DefaultSelector()

    with script.open('rb') as source:
        # cmd is constructed with shutil.which('ssh'), strict allowlisted target, '--', and shell=False.
        child = subprocess.Popen(  # noqa: S603  # nosec B603
            cmd,
            shell=False,
            stdin=source,
            stdout=subprocess.PIPE,
            bufsize=0,
        )

    buf = bytearray()
    try:
        if child.stdout is None:
            raise RuntimeError('SSH stdout stream unavailable')
        fd = child.stdout.fileno()
        selector.register(fd, selectors.EVENT_READ)
        deadline = time.monotonic() + read_timeout

        while not token.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('SSH remote collector timed out waiting for telemetry.')

            events = selector.select(timeout=min(0.25, remaining))
            if not events:
                if child.poll() is not None:
                    break
                continue

            chunk = os.read(fd, 8192)
            if not chunk:
                break

            buf.extend(chunk)
            while not token.is_set():
                nl = buf.find(b'\n')
                if nl < 0:
                    if len(buf) > line_limit:
                        raise ValueError('Remote telemetry line exceeded maximum allowed size.')
                    break
                if nl > line_limit:
                    raise ValueError('Remote telemetry line exceeded maximum allowed size.')
                raw = bytes(buf[:nl])
                del buf[: nl + 1]
                if not raw.strip():
                    continue
                try:
                    line_text = raw.decode('utf-8')
                except UnicodeDecodeError as exc:
                    raise ValueError('Remote telemetry stream produced invalid UTF-8.') from exc
                on_sample(parse_sample_json(line_text))
                deadline = time.monotonic() + read_timeout

        if not token.is_set():
            raise RuntimeError('SSH disconnected. Check SSH keys, known hosts and remote python3-psutil.')
    finally:
        selector.close()
        if child.stdout is not None:
            with contextlib.suppress(OSError):
                child.stdout.close()
        _terminate_child(child)


def end_process(pid, created, force):
    """Terminate or kill an owned, non-protected process after verifying PID and start time."""
    if type(pid) is not int or pid <= 1 or pid == os.getpid():
        raise ValueError('Protected process')
    if type(force) is not bool:
        raise ValueError('Invalid signal option')
    if not _is_finite_number(created) or created <= 0:
        raise ValueError('Protected process')

    try:
        proc = psutil.Process(pid)
        if not math.isclose(proc.create_time(), float(created), rel_tol=0.0, abs_tol=1e-4):
            raise ValueError('Process changed or belongs to another user')
        if proc.uids().real != os.getuid():
            raise ValueError('Process changed or belongs to another user')
        proc.kill() if force else proc.terminate()
    except (psutil.NoSuchProcess, ProcessLookupError) as exc:
        raise ValueError('Process no longer exists') from exc
    except (psutil.AccessDenied, PermissionError) as exc:
        raise ValueError('Permission denied to signal process') from exc


def main():
    """Run the GTK 4 / Libadwaita / WebKitGTK desktop application."""
    import gi

    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    gi.require_version('WebKit', '6.0')
    from gi.repository import Adw, GLib, Gtk, WebKit

    app = Adw.Application(application_id=APP_ID)
    state = {'stop': threading.Event(), 'remote': False, 'closing': False, 'ready': False}
    smoke = '--smoke' in sys.argv
    index_uri = (ROOT / 'index.html').as_uri()

    def request_shutdown():
        state['closing'] = True
        state['stop'].set()
        app.quit()
        return GLib.SOURCE_REMOVE if hasattr(GLib, 'SOURCE_REMOVE') else False

    def activate(gtk_app):
        if gtk_app.get_active_window():
            gtk_app.get_active_window().present()
            return
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        win = Adw.ApplicationWindow(application=gtk_app, title='PulseNado')
        win.set_default_size(1070, 800)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label='PulseNado'))
        box.append(header)
        view = WebKit.WebView(vexpand=True, hexpand=True)
        box.append(view)
        win.set_content(box)
        manager = view.get_user_content_manager()

        def deliver(token, method, data):
            if method not in ALLOWED_UI_METHODS:
                return False
            if not token.is_set() and not state['closing']:
                js = f'{method}({json.dumps(data, allow_nan=False)})'
                view.evaluate_javascript(js, -1, None, None, None, None, None)
            return False

        def run(token, host):
            def post(method, value):
                if not state['closing']:
                    GLib.idle_add(deliver, token, method, value)

            try:
                if host:
                    stream_remote_samples(host, token, lambda sample: post('update', sample))
                    return
                monitor = Monitor()
                while not token.is_set():
                    post('update', monitor.sample())
                    token.wait(1)
            except (
                ValueError,
                OSError,
                RuntimeError,
                TimeoutError,
                json.JSONDecodeError,
                psutil.Error,
            ) as exc:
                post('notice', str(exc))

        def message(_manager, value):
            try:
                msg = json.loads(value.to_string())
                if not isinstance(msg, dict):
                    raise ValueError('Invalid command message')
                action = msg.get('action')
                if action == 'ready' and smoke:
                    state['ready'] = True
                    app.quit()
                elif action == 'connect':
                    host = msg.get('host', '')
                    if not isinstance(host, str):
                        raise ValueError('Invalid host target')
                    if host:
                        parse_ssh_target(host)
                    state['stop'].set()
                    token = threading.Event()
                    state['stop'] = token
                    state['remote'] = bool(host)
                    threading.Thread(target=run, args=(token, host), daemon=True).start()
                elif action == 'end' and not state['remote']:
                    end_process(msg.get('pid'), msg.get('created'), msg.get('force'))
                    deliver(state['stop'], 'notice', 'Signal sent')
            except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError, psutil.Error) as exc:
                deliver(state['stop'], 'notice', str(exc))

        def decide_policy(_webview, decision, decision_type):
            if decision_type == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
                nav_action = decision.get_navigation_action()
                uri = nav_action.get_request().get_uri() if nav_action else ''
                if uri != index_uri:
                    decision.ignore()
                    return True
            return False

        manager.connect('script-message-received::pulse', message)
        manager.register_script_message_handler('pulse', None)
        view.connect('context-menu', lambda *_: True)
        view.connect('decide-policy', decide_policy)
        view.load_uri(index_uri)

        def on_close(*_args):
            state['closing'] = True
            state['stop'].set()
            return False

        win.connect('close-request', on_close)
        win.present()

    for sig in (signal.SIGINT, signal.SIGTERM):
        if hasattr(GLib, 'unix_signal_add'):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, request_shutdown)

    app.connect('activate', activate)
    if smoke:
        GLib.timeout_add_seconds(20, app.quit)
    rc = app.run([sys.argv[0]])
    state['closing'] = True
    state['stop'].set()
    if smoke and not state['ready']:
        print('No rendered sample received', file=sys.stderr)
        return 1
    return rc


if __name__ == '__main__':
    sys.exit(main())
