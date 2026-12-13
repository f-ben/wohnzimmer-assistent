#!/usr/bin/env bash
# Richtet das Webinterface ein: Rechte für Neustart/WLAN/Logs, Dienst, Passwort.
# Danach im Browser: http://<name-des-pi>.local:8080
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
NUTZER="$(id -un)"
cd "$DIR"

echo "== 1/4 Pakete"
sudo apt-get install -y -qq network-manager iw >/dev/null

echo "== 2/4 Rechte: nur genau diese Befehle ohne Passwort"
REGEL=$(mktemp)
cat > "$REGEL" <<RULES
# Wohnzimmer-Assistent Webinterface (web_einrichten.sh)
$NUTZER ALL=(root) NOPASSWD: /usr/bin/systemctl start assistent, /usr/bin/systemctl stop assistent, /usr/bin/systemctl restart assistent
$NUTZER ALL=(root) NOPASSWD: /usr/bin/systemctl restart assistent-web, /usr/bin/systemctl reboot
$NUTZER ALL=(root) NOPASSWD: /usr/bin/nmcli, /usr/sbin/iw dev wlan0 station dump
$NUTZER ALL=(root) NOPASSWD: /usr/bin/journalctl -u assistent *
RULES
sudo visudo -cf "$REGEL" >/dev/null
sudo install -m 440 "$REGEL" /etc/sudoers.d/assistent-web
rm -f "$REGEL"

echo "== 3/4 Passwort fürs Webinterface"
if [ -f daten/web_passwort ]; then
  read -rp "Es gibt schon ein Passwort. Neu setzen? [j/N] " A
  [[ "$A" =~ ^[jJ] ]] && .venv/bin/python -m assistent.web --passwort
else
  .venv/bin/python -m assistent.web --passwort
fi

echo "== 4/4 Dienst assistent-web"
sed -e "s|@NUTZER@|$NUTZER|g" -e "s|@DIR@|$DIR|g" assistent-web.service | sudo tee /etc/systemd/system/assistent-web.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now assistent-web
sudo systemctl restart assistent-web

PORT=$(.venv/bin/python -c "from assistent.config import laden; print(laden()['web']['port'])")
echo
echo "Fertig:  http://$(hostname).local:$PORT"
echo "Ohne WLAN öffnet der Pi nach ein paar Minuten den Hotspot – Passwort steht in config.yaml unter web: hotspot_passwort."
