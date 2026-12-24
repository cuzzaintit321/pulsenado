# PulseNado Architecture

PulseNado is a native single-user Linux system monitor built without any local HTTP listener, background daemon, or remote agent installation.

## Component Overview

```mermaid
flowchart LR
    UI["WebKitGTK 6.0 Dashboard (index.html, app.js, style.css)"]
    GTK["GTK 4 / Libadwaita Host (pulse.py)"]
    LOCAL["Local Sampler (collector.Monitor)"]
    SSH["Batch-Mode OpenSSH Client (ssh -T -- host python3 -)"]
    REMOTE["Remote Collector (collector.py over stdin)"]

    UI -- "webkit.messageHandlers.pulse.postMessage" --> GTK
    GTK -- "evaluate_javascript(update / notice)" --> UI
    GTK -- "Local mode (1 Hz)" --> LOCAL
    GTK -- "Remote mode (shell=False)" --> SSH
    SSH -- "JSON lines (bounded 2 MiB, 15 s timeout)" --> GTK
    SSH --> REMOTE
```

## Components

### 1. Desktop Host (`pulse.py`)

- Hosts the `Adw.ApplicationWindow` (`io.github.cuzzaintit321.PulseNado`) and embeds a `WebKit.WebView`.
- Registers the `pulse` script message handler (`connect`, `end`, `ready`) and pushes `update(...)` and `notice(...)` payloads back to the WebView on the GLib main loop (`GLib.idle_add`).
- Enforces WebKit navigation isolation (`decide-policy` blocks navigation away from `index.html`) and disables the default context menu.
- Handles `SIGINT` and `SIGTERM` via `GLib.unix_signal_add` to cancel worker threads and terminate active SSH subprocesses immediately.

### 2. Telemetry Collector (`collector.py`)

- Samples CPU per-core and aggregate utilization, physical memory and swap usage, non-loopback network byte rates/totals, physical block device I/O rates/totals, mounted filesystems, `hwmon` temperatures, and active process metrics via `psutil`.
- Caches slower-changing filesystem and temperature sensor queries for 5 seconds (`self.refresh`) while sampling fast counters every 1 second.
- Can run imported inside `pulse.py` or standalone over stdin (`python3 -`) as a newline-delimited JSON stream with graceful `SIGINT`/`SIGTERM` and `BrokenPipeError` handling.

### 3. Dashboard UI (`index.html`, `app.js`, `style.css`)

- Four views: **Overview** (canvas history charts and per-thread sparklines), **Processes** (searchable/sortable process table), **Storage** (filesystem capacity cards), and **Sensors** (temperature cards).
- Maintains a bounded in-memory ring buffer (`MAX_SAMPLES = 901`, covering 15 minutes at 1 Hz) and an optional frozen snapshot for pause inspection.
- Enforces a strict Content Security Policy without `'unsafe-inline'`, renders all host/process/drive/sensor data strictly via `textContent`, and styles accent themes with `:root[data-accent]` and native `<progress>` meters.

## Security Boundaries

| Boundary | Enforcement Mechanism |
| --- | --- |
| **SSH Destination Input** | Strict allowlist (`user@host[:port]` or alias) rejecting leading `-`, whitespace, control chars, `..`, and shell metacharacters; enforced in both `app.js` and `pulse.py`. |
| **SSH Subprocess Execution** | `shutil.which("ssh")`, `shell=False`, `--` separator before host, `-T`, `BatchMode=yes`, `StrictHostKeyChecking=yes`, `ConnectTimeout=6`, `ClearAllForwardings=yes`, `ForwardAgent=no`, `PermitLocalCommand=no`. |
| **Remote Stream Parsing** | `selectors` non-blocking reads with `15 s` timeout, `2 MiB` line byte cap, strict UTF-8 decoding, `NaN`/`Infinity` rejection, and `validate_sample_payload` schema verification. |
| **Local Process Control** | Disabled in remote mode; requires integer `pid > 1`, `pid != os.getpid()`, boolean `force`, matching `create_time` (`1e-4` s tolerance), and matching real UID. |
| **WebView Surface** | `default-src 'none'` CSP without `'unsafe-inline'`, `decide-policy` URI lock to `index.html`, zero `innerHTML`/unsafe DOM sinks. |

## Telemetry Payload Schema

Each sample JSON object contains:

- `host`, `os`, `model`, `kernel`: `str`
- `uptime`: non-negative `int` (seconds)
- `cpu`: aggregate logical CPU percentage (`float`)
- `cores`: `list[float]` (per-logical-CPU utilization)
- `ram`: `[used_bytes, total_bytes, percent]`
- `cache`: cached memory bytes (`int`)
- `swap`: `[used_bytes, total_bytes, percent]`
- `speed`: `[net_rx_Bps, net_tx_Bps, disk_read_Bps, disk_write_Bps]`
- `totals`: `[net_rx_bytes, net_tx_bytes, disk_read_bytes, disk_write_bytes]`
- `drives`: `[[mountpoint, device, fstype, used, total, percent, free], ...]`
- `temps`: `[[chip, label, celsius], ...]`
- `procs`: `[[pid, name, username, cpu_percent, rss_bytes, create_time], ...]`
