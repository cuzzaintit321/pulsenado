# ![PulseNado — Linux System Monitor](assets/pulsenado-cover.png)

[![Desktop regression tests](https://github.com/cuzzaintit321/pulsenado/actions/workflows/desktop-tests.yml/badge.svg)](https://github.com/cuzzaintit321/pulsenado/actions/workflows/desktop-tests.yml)

A native Linux desktop resource monitor for GNOME built with GTK 4, Libadwaita, WebKitGTK 6.0, and Python (`psutil`). PulseNado inspects local CPU, memory, swap, network, disk, filesystem, thermal sensor, and process telemetry, and supports agentless, read-only remote monitoring over OpenSSH—with no local HTTP service, background daemon, account, or cloud backend.

**Copyright © 2026 Jason Paul Edwards. All rights reserved.** See [LICENSE](LICENSE) for terms covering the original code, documentation, and artwork. [Request permission](https://jasonpauledwards.com/) before reusing protected material beyond those terms.

## Features

- **Overview**: 1 Hz sampling with selectable 1-, 5-, or 15-minute in-memory chart history (`MAX_SAMPLES = 901`), per-logical-CPU sparklines, memory/swap/cache breakdown, network and disk throughput rates, pause/freeze inspection, and theme accent cycling.
- **Processes**: Live searchable and sortable process table with per-thread CPU %, resident memory (RSS), and ownership-verified `SIGTERM` / `SIGKILL` controls for local user processes.
- **Storage & Sensors**: Deduplicated mounted filesystem capacity cards and Linux `hwmon` hardware temperature readings (including exposed GPU thermals).
- **Agentless Read-Only SSH Monitoring**: Streams `collector.py` over `ssh -T` stdin to `python3 -` on trusted hosts using existing SSH aliases (`yeet`), `user@host`, or `user@host:port`. Process termination controls are disabled in remote mode.

## Installation on Fedora Workstation

Clone the repository or extract its archive, then run the user installer:

```sh
bash install.sh
~/.local/bin/pulsenado
```

`install.sh` checks runtime dependencies (`python3-gobject`, `python3-psutil`, `gtk4`, `libadwaita`, `webkitgtk6.0`, `openssh-clients`) using `dnf` when missing and installs PulseNado into `${XDG_DATA_HOME:-$HOME/.local/share}/pulsenado`, `~/.local/bin/pulsenado`, and your desktop applications menu. Re-run `install.sh` to update.

To run directly from the repository checkout when dependencies are installed:

```sh
/usr/bin/python3 pulse.py
```

## Usage & Remote SSH Monitoring

- **Overview**: Samples once per second. Choose `Last minute`, `Last 5 minutes`, or `Last 15 minutes` history. `Pause` freezes the displayed snapshot while background sampling continues. Switching hosts clears history.
- **Processes**: Sorts by CPU descending by default. Click or press `Enter`/`Space` on column headings to sort, or filter by name, user, or PID. `End…` prompts for confirmation before sending `SIGTERM` (`Terminate`) or `SIGKILL` (`Force kill`), verifying PID, `create_time`, and real UID ownership.
- **SSH Hosts**: Click `Local ▾` and enter a host alias (`yeet`), `user@host`, or `user@host:port` (for example `ray@yeet:2222`). Remote hosts must have working non-interactive SSH key authentication, an existing `known_hosts` entry, Python 3.10+, and `psutil` (`python3-psutil`). Click `This computer` to return to local monitoring.

## Architecture & Security Boundaries

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [SECURITY.md](SECURITY.md) for the full design and threat model:

- **Strict SSH Input & Execution**: Validates targets against a strict allowlist (rejecting leading `-`, whitespace, control characters, and shell metacharacters) and invokes OpenSSH with `shutil.which("ssh")`, `shell=False`, `--` separator, `BatchMode=yes`, `StrictHostKeyChecking=yes`, `ConnectTimeout=6`, `ClearAllForwardings=yes`, `ForwardAgent=no`, and `PermitLocalCommand=no`.
- **Bounded Remote Streams**: Enforces a `2 MiB` max line limit, `15 s` stream idle timeout, UTF-8 decoding, `NaN`/`Infinity` rejection, and JSON schema validation.
- **WebView & DOM Hardening**: Enforces a strict Content Security Policy (`default-src 'none'` without `'unsafe-inline'`), blocks external WebView navigation via `decide-policy`, and updates the DOM strictly with `textContent`.

## Testing & Verification

Run the automated test, lint, and security suite from the repository root:

```sh
bash -n install.sh
python3 -m compileall -q collector.py pulse.py test_monitor.py test_ui.py
ruff check .
bandit -r . -c pyproject.toml
python3 -W error::ResourceWarning -m unittest -v test_monitor
node --check app.js
python3 -c 'import collector, json; print(json.dumps(collector.Monitor().sample()))' | node test_dashboard.cjs
```

In a graphical desktop session, you can also run the GTK/WebKit smoke test (exits after the first rendered sample or times out after 20 seconds; close any running PulseNado instance first):

```sh
/usr/bin/python3 pulse.py --smoke
```

An optional headless Chromium integration suite (`test_ui.py`) is included for environments with `playwright` and `chromium` installed.

## Uninstall

Close PulseNado and remove the installed user files:

```sh
rm -f ~/.local/bin/pulsenado ~/.local/share/applications/io.github.cuzzaintit321.PulseNado.desktop
rm -rf ~/.local/share/pulsenado
```

## Documentation

- [Architecture Overview](docs/ARCHITECTURE.md)
- [Security Policy](SECURITY.md)
- [Contributing Guide](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [License](LICENSE)
