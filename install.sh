#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

: "${HOME:?HOME environment variable must be set.}"

if [[ "$(id -u)" -eq 0 ]]; then
  echo "Run as your desktop user." >&2
  exit 1
fi

for required in collector.py pulse.py index.html app.js style.css icon.svg; do
  if [[ ! -f "$required" ]]; then
    echo "Missing required file: $required" >&2
    exit 1
  fi
done

if ! /usr/bin/python3 -c 'import gi, psutil; gi.require_version("WebKit", "6.0"); gi.require_version("Adw", "1"); gi.require_version("Gtk", "4.0")' 2>/dev/null; then
  if command -v dnf >/dev/null 2>&1; then
    sudo dnf install python3-gobject python3-psutil gtk4 libadwaita webkitgtk6.0 openssh-clients
  else
    echo "Missing runtime dependencies (GTK 4, Libadwaita, WebKitGTK 6.0, PyGObject, psutil)." >&2
    echo "Install them using your distribution package manager and re-run install.sh." >&2
    exit 1
  fi
fi

base="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$base/pulsenado"
app="io.github.cuzzaintit321.PulseNado"

install -d "$dest" "$base/applications" "$HOME/.local/bin"
install -m644 collector.py index.html app.js style.css icon.svg "$dest/"
install -m755 pulse.py "$dest/"

cat > "$HOME/.local/bin/pulsenado" <<'LAUNCH'
#!/bin/sh
set -eu
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
exec /usr/bin/python3 "$data_home/pulsenado/pulse.py" "$@"
LAUNCH
chmod 755 "$HOME/.local/bin/pulsenado"

cat > "$base/applications/$app.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=PulseNado
Comment=Monitor CPU, memory, storage and network activity
Exec="$HOME/.local/bin/pulsenado"
Icon=$dest/icon.svg
Terminal=false
Categories=System;Monitor;
Keywords=cpu;memory;processes;network;
StartupWMClass=$app
DESKTOP
chmod 644 "$base/applications/$app.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$base/applications" >/dev/null 2>&1 || true
fi

echo "PulseNado installed. Open it from Activities."
