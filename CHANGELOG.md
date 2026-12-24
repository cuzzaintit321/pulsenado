# Changelog

All notable changes to PulseNado are documented in this file.

## [Unreleased]

### Security
- Hardened SSH destination parsing in `pulse.py` (`parse_ssh_target`, `remote_command`) with strict allowlist validation, optional validated `:port` support, `shutil.which("ssh")` resolution, `--` option terminator, `ClearAllForwardings=yes`, `ForwardAgent=no`, and `PermitLocalCommand=no`.
- Added bounded line reading (`2 MiB` max), UTF-8 enforcement, `15 s` stream timeout, `NaN`/`Infinity` rejection, and strict payload schema validation (`validate_sample_payload`) in `stream_remote_samples`.
- Hardened `end_process` validation for `pid`, `created`, and `force`, mapping `NoSuchProcess`/`ProcessLookupError` and `AccessDenied`/`PermissionError` to clear errors.
- Removed `'unsafe-inline'` from `index.html` Content Security Policy, replaced inline progress/accent CSS mutations with `<progress>` and `data-accent`, and restricted WebKitGTK navigation via `decide-policy`.
- Added client-side SSH target validation in `app.js` with inline error feedback (`#target-error`).

### Reliability
- Added explicit child process termination/reaping and selector/pipe cleanup on disconnect, timeout, or error in `pulse.py`.
- Added `SIGINT`/`SIGTERM` graceful shutdown hooks in both `pulse.py` and `collector.py`, and clean `BrokenPipeError` exit handling in `collector.py`.
- Added defensive error handling for `/proc/cpuinfo`, `/etc/os-release`, `disk_partitions()`, `sensors_temperatures()`, `net_io_counters()`, `disk_io_counters()`, empty chart histories, and canvas color parsing.
- Hardened `install.sh` with script-directory resolution, `XDG_DATA_HOME` support, package manager detection, and required-file validation.

### Accessibility & Documentation
- Added skip link (`#main`), responsive viewport meta, accessible headings/labels, `aria-live`, `aria-pressed`, `aria-sort`, `:focus-visible`, and `prefers-reduced-motion` support.
- Added `pyproject.toml`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, and `docs/ARCHITECTURE.md`.
- Expanded `test_monitor.py`, `test_ui.py`, `test_dashboard.cjs`, and `.github/workflows/desktop-tests.yml` (adding `shellcheck`, `compileall`, `ruff`, `bandit`, and `-W error::ResourceWarning`).

## [0.1.0] - 2026-12-23

### Added
- Initial release of PulseNado with GTK 4 / Libadwaita window, WebKitGTK 6.0 dashboard, `collector.py` psutil telemetry sampler, local process management, and read-only SSH remote monitoring.
- User installation script (`install.sh`) and automated regression test suite (`test_monitor.py`, `test_dashboard.cjs`, `test_ui.py`).
