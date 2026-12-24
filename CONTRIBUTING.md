# Contributing to PulseNado

Thank you for your interest in PulseNado.

## Licensing Notice

PulseNado is proprietary software (`All rights reserved`; see [LICENSE](LICENSE)). Before submitting substantial patches or reusing protected material beyond what is permitted by applicable law or GitHub terms, review [LICENSE](LICENSE) or contact the copyright holder at [https://jasonpauledwards.com/](https://jasonpauledwards.com/).

## Development Setup

### Fedora Workstation

```sh
sudo dnf install python3-gobject python3-psutil gtk4 libadwaita webkitgtk6.0 openssh-clients
```

### Headless / CI Test Environment (Python + Node)

```sh
python3 -m venv .venv
.venv/bin/pip install --upgrade pip psutil ruff bandit
```

## Code Quality and Security Standards

- Python targets Python 3.10+ and must pass `ruff check .` and `bandit -r . -c pyproject.toml` with no unreviewed issues or blanket ignores.
- Shell scripts (`install.sh`) must use `set -euo pipefail`, quote all variable expansions, and pass both `bash -n` and `shellcheck`.
- Frontend files (`index.html`, `app.js`, `style.css`) must preserve strict CSP (no `'unsafe-inline'`), zero `innerHTML`/unsafe DOM sinks, and accessible semantics (`skip-link`, `:focus-visible`, ARIA labels/live regions).
- Tests must run cleanly under `-W error::ResourceWarning`.

## Verification Checklist

Run all checks locally before opening a pull request:

```sh
bash -n install.sh
python3 -m compileall -q collector.py pulse.py test_monitor.py test_ui.py
ruff check .
bandit -r . -c pyproject.toml
python3 -W error::ResourceWarning -m unittest -v test_monitor
node --check app.js
python3 -c 'import collector, json; print(json.dumps(collector.Monitor().sample()))' | node test_dashboard.cjs
```

When running in a graphical GNOME/Wayland/X11 session, also run the desktop smoke check:

```sh
/usr/bin/python3 pulse.py --smoke
```

## Pull Request Guidelines

- Keep pull requests focused, small, and well-tested.
- Add or update unit tests in `test_monitor.py` and controller tests in `test_dashboard.cjs` for every behavior change or bug fix.
- Update documentation (`README.md`, `docs/ARCHITECTURE.md`, `CHANGELOG.md`) when changing interfaces or security boundaries.
