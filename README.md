![PulseNado — Linux System Monitor](assets/pulsenado-cover.png)

# PulseNado — Linux System Monitor

[![Automated checks](https://github.com/cuzzaintit321/pulsenado/actions/workflows/desktop-tests.yml/badge.svg)](https://github.com/cuzzaintit321/pulsenado/actions/workflows/desktop-tests.yml)

A Linux desktop resource monitor for GNOME. The GTK 4 and Libadwaita window contains a WebKitGTK dashboard. Python collects data with psutil. No local HTTP service, account, telemetry, or cloud backend.

**Copyright © 2026 Jason Paul Edwards. All rights reserved.** See [LICENSE](LICENSE) for terms covering the original code, documentation, and artwork. [Request permission](https://jasonpauledwards.com/) before reusing protected material beyond those terms.

## Engineering overview

A native GNOME observability application that combines Python/psutil collection with a GTK4/Libadwaita shell and embedded JavaScript visualizations. Local samples and optional SSH-host data are kept distinct so the displayed resource metrics match the selected host.

**Source map**

- [`pulse.py`](pulse.py) — Desktop shell.
- [`collector.py`](collector.py) — Telemetry collection.
- [`app.js`](app.js) — Dashboard behavior.
- [`test_monitor.py`](test_monitor.py) — Collector tests.
- [`test_dashboard.cjs`](test_dashboard.cjs) — Dashboard tests.

## Install on fedora workstation

Clone the repository or extract its ZIP. Open a terminal in the PulseNado folder and run

```sh
bash install.sh
~/.local/bin/pulsenado
```

The installer uses DNF for missing dependencies and installs the app for the current user. Launch it again from Activities. Run the installer again to update it. To run directly from source with dependencies installed, use `/usr/bin/python3 pulse.py`.

## Use

- Overview samples about once per second. The graphs fill from the right as samples arrive. Choose one, five or fifteen minutes of in-memory history. Pause freezes the view while sampling continues. Changing hosts clears history. The circle in the top right cycles accent colors.
- CPU shows the average across logical CPUs. Each thread has its own graph. Memory usage is total minus available. Network excludes loopback and can include virtual interfaces. Disk counters exclude partitions and common virtual block devices. Rates are calculated between samples. Totals are kernel counters, which can reset when devices change.
- Processes sorts by CPU by default. Click column headings to sort, or filter by name, user or PID. CPU is per logical processor so a process can exceed 100%. Memory is resident size. Pause to keep rows stationary. End asks for confirmation. Terminate sends SIGTERM and Force kill sends SIGKILL. Both check identity and ownership before acting.
- Storage shows mounted file systems and capacity. Sensors lists available Linux temperature readings, including GPU readings where the driver exposes them through hwmon. No SMART wear estimate is inferred from disk traffic.
- The Local menu switches to an SSH host such as `yeet`. Use a trusted host with working noninteractive key authentication, an existing known-host entry, Python 3.10+ and psutil. On Ubuntu the remote package is `python3-psutil`. The collector runs via SSH standard input without installing a service or writing a remote script. The host is read-only in the interface. Switch back with This computer. SSH diagnostics appear in the launching terminal.

## Verify

From the project directory, run

```sh
python3 -m unittest -v
python3 -c 'import collector,json;print(json.dumps(collector.Monitor().sample()))' | node test_dashboard.cjs
/usr/bin/python3 pulse.py --smoke
```

The second test uses Node and a simulated DOM. The last test requires a graphical session and exits after the first dashboard render or fails after 20 seconds. Close any existing instance first. An additional browser test, `python3 test_ui.py`, requires Playwright and Chromium.

## Remove

Close PulseNado. Remove only the installed files with

```sh
rm -f ~/.local/bin/pulsenado ~/.local/share/applications/io.github.cuzzaintit321.PulseNado.desktop
rm -f ~/.local/share/pulsenado/{collector.py,pulse.py,index.html,app.js,style.css,icon.svg}
```
