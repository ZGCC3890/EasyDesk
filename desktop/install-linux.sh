#!/usr/bin/env bash
set -euo pipefail
umask 077
src="$(cd -- "$(dirname -- "$0")/.." && pwd)"
app="$HOME/.local/opt/EasyDesk"
unit="$HOME/.config/systemd/user"
menu="$HOME/.local/share/applications"
first_install=0
if [[ ! -e "$unit/easydesk.service" ]]; then first_install=1; fi
mkdir -p "$app/desktop" "$app/ui" "$app/lib" "$unit" "$menu"
if [[ "${1:-}" != --reuse-deps ]]; then
    python3 -m pip install --upgrade --target "$app/lib" -r "$src/desktop/requirements.txt"
fi
export PYTHONPATH="$app/lib"
export GI_TYPELIB_PATH="$app/lib/girepository-1.0"
python3 -c "import av, aiortc, mss, numpy, websockets, PIL, Xlib, gi; gi.require_version('Gtk','3.0')"
for file in "$src"/desktop/*.py "$src"/desktop/requirements.txt "$src"/desktop/easydesk.service; do
    install -m 600 "$file" "$app/desktop/"
done
for file in "$src"/ui/*; do
    if [[ -f "$file" ]]; then install -m 600 "$file" "$app/ui/"; fi
done
install -m 600 "$app/desktop/easydesk.service" "$unit/easydesk.service"
cat > "$menu/easydesk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=EasyDesk
Exec=env "PYTHONPATH=$app/lib" "GI_TYPELIB_PATH=$GI_TYPELIB_PATH" /usr/bin/python3 "$app/desktop/main.py"
Icon=$app/ui/logo.svg
Terminal=false
Categories=Network;RemoteAccess;
StartupWMClass=EasyDesk
EOF
desktop="$(xdg-user-dir DESKTOP)"
if [[ -d "$desktop" && "$desktop" != "$HOME" ]]; then
    install -m 700 "$menu/easydesk.desktop" "$desktop/EasyDesk.desktop"
    gio set -t string "$desktop/EasyDesk.desktop" metadata::trusted true || true
fi
systemctl --user daemon-reload
if (( first_install )); then systemctl --user enable easydesk.service; fi
systemctl --user restart easydesk.service
systemctl --user is-active easydesk.service
