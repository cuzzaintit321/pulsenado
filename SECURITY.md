# Security Policy

## Scope and Trust Model

PulseNado is a local Linux desktop monitor built with GTK 4, Libadwaita, WebKitGTK 6.0, Python, and `psutil`. It does not bind any network listening socket, run a local HTTP server, or send telemetry to external services.

Key security controls enforced in the codebase:

- **Hardened SSH Transport (`pulse.py`)**:
  - Destination targets (`alias`, `user@host`, or `user@host:port`) are strictly validated against an allowlist rejecting leading `-`, whitespace, ASCII control characters, `..`, and shell metacharacters.
  - OpenSSH is resolved with `shutil.which("ssh")` and invoked with `shell=False`, `--` separator before the destination, `-T`, `-o BatchMode=yes`, `-o StrictHostKeyChecking=yes`, `-o ConnectTimeout=6`, `-o ClearAllForwardings=yes`, `-o ForwardAgent=no`, and `-o PermitLocalCommand=no`.
  - Remote collector stdout is read with a 2 MiB maximum line cap (`MAX_REMOTE_LINE_BYTES`), a 15-second idle timeout (`REMOTE_SAMPLE_TIMEOUT_S`), UTF-8 validation, `NaN`/`Infinity` rejection, and strict payload schema validation (`validate_sample_payload`).
- **Process Signaling Guardrails (`end_process`)**:
  - Only available in local mode (disabled when monitoring an SSH host).
  - Rejects non-integer PIDs, `pid <= 1`, `os.getpid()`, invalid `create_time`, and non-boolean `force` flags.
  - Verifies both process `create_time` (within `1e-4` s) and `uids().real == os.getuid()` immediately before signaling `SIGTERM` or `SIGKILL`.
- **WebView & DOM Isolation (`index.html`, `app.js`, `pulse.py`)**:
  - Strict Content Security Policy (`default-src 'none'; img-src 'self' file:; style-src 'self' file:; script-src 'self' file:; base-uri 'none'; form-action 'none'; object-src 'none'`) with zero `'unsafe-inline'`.
  - WebKitGTK navigation policy (`decide-policy`) blocks navigation outside the local `index.html` document and disables the context menu.
  - All dynamic values are inserted exclusively via `textContent` (no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, or `eval`).

## Supported Versions

Security fixes are applied to the `main` branch.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report suspected vulnerabilities privately through:

- GitHub Security Advisories on `cuzzaintit321/pulsenado` (if enabled), or
- Direct contact at [https://jasonpauledwards.com/](https://jasonpauledwards.com/).

Include a clear description of the component, reproduction steps, and potential impact. We will acknowledge receipt and investigate promptly.
