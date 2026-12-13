#!/usr/bin/env bash
# HINWEIS: Überholt – pipewire_einrichten.sh kann das auch und zusätzlich an Bluetooth-Boxen ausgeben.
#          Nur noch nutzen, wenn du bewusst bei bluez-alsa bleiben willst.
# Macht das Gerät zum Bluetooth-Lautsprecher fürs Handy:
#   Handy koppeln mit "Alexa, Bluetooth koppeln" (oder im Webinterface), dann Musik abspielen.
# Die Ausgabe läuft über die bisherige Soundkarte; damit Assistent und Handy-Musik gleichzeitig
# spielen können, wird die Ausgabe auf "dmix" umgestellt (alte ~/.asoundrc wird gesichert).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
NUTZER="$(id -un)"
cd "$DIR"

echo "== 1/6 Pakete"
sudo apt-get update -qq
sudo apt-get install -y -qq bluez bluez-alsa-utils libasound2-plugins bluez-tools >/dev/null
sudo usermod -aG bluetooth,audio "$NUTZER"

echo "== 2/6 Bluetooth als Lautsprecher anmelden"
sudo rfkill unblock bluetooth || true
# Geräteklasse "Audio/Lautsprecher", damit Handys es als Box anzeigen; Wiederkoppeln ohne Nachfrage
sudo sed -i -e 's/^#\?\s*Class\s*=.*/Class = 0x240414/' -e 's/^#\?\s*JustWorksRepairing\s*=.*/JustWorksRepairing = always/' /etc/bluetooth/main.conf
grep -q '^Class = 0x240414' /etc/bluetooth/main.conf || sudo sed -i '/^\[General\]/a Class = 0x240414' /etc/bluetooth/main.conf
DAEMON="$(command -v bluealsad || command -v bluealsa)"
sudo mkdir -p /etc/systemd/system/bluealsa.service.d
sudo tee /etc/systemd/system/bluealsa.service.d/assistent.conf >/dev/null <<UNIT
[Service]
ExecStart=
ExecStart=$DAEMON -S -p a2dp-sink -p a2dp-source
UNIT

echo "== 3/6 Kopplung ohne PIN (nur im Kopplungsfenster möglich)"
sudo tee /etc/systemd/system/bt-agent.service >/dev/null <<UNIT
[Unit]
Description=Bluetooth-Agent ohne PIN (Kopplung nur, wenn das Gerät sichtbar ist)
After=bluetooth.service
Requires=bluetooth.service

[Service]
ExecStart=/usr/bin/bt-agent -c NoInputNoOutput
Restart=always

[Install]
WantedBy=multi-user.target
UNIT

echo "== 4/6 Ausgabe für gleichzeitige Wiedergabe umstellen (dmix)"
[ -f ~/.asoundrc ] && cp ~/.asoundrc ~/.asoundrc.vor-bt-empfaenger
KARTE="$(sed -n 's/.*playback\.pcm[[:space:]]*"[a-z]*:CARD=\([A-Za-z0-9_]*\).*/\1/p' ~/.asoundrc 2>/dev/null | head -1)"
CAPTURE="$(sed -n 's/.*capture\.pcm[[:space:]]*"\([^"]*\)".*/\1/p' ~/.asoundrc 2>/dev/null | head -1)"
if [ -z "$KARTE" ]; then
  echo "In ~/.asoundrc keine Ausgabe-Karte gefunden. Karten:"; cat /proc/asound/cards
  read -rp "Name der Ausgabe-Karte (in eckigen Klammern, z. B. J65): " KARTE
fi
[ -z "$CAPTURE" ] && CAPTURE="plughw:CARD=Series,DEV=0"
# Was kann die Karte? (Rate und Kanäle aus /proc/asound/<karte>/stream0)
STREAM="/proc/asound/$KARTE/stream0"
RATE=48000; KANAELE=2
if [ -f "$STREAM" ]; then
  BLOCK="$(awk '/^Playback:/{p=1} /^Capture:/{p=0} p' "$STREAM")"
  echo "$BLOCK" | grep -q "Rates:.*48000" || RATE="$(echo "$BLOCK" | sed -n 's/.*Rates: *\([0-9]*\).*/\1/p' | head -1)"
  K="$(echo "$BLOCK" | sed -n 's/.*Channels: *\([0-9]*\).*/\1/p' | sort -n | tail -1)"
  [ -n "$K" ] && KANAELE="$K"
fi
cat > ~/.asoundrc <<ASOUND
# wohnzimmer-assistent: Ausgabe über dmix ($KARTE, $RATE Hz, $KANAELE Kanäle), damit der Assistent
# und die Bluetooth-Musik vom Handy gleichzeitig spielen können. Eingang: $CAPTURE
defaults.pcm.rate_converter "speexrate_medium"
pcm.ausgabe_mix {
  type dmix
  ipc_key 4711
  ipc_perm 0666
  slave { pcm "hw:CARD=$KARTE,DEV=0"; rate $RATE; channels $KANAELE; period_size 1024; buffer_size 8192 }
}
pcm.!default {
  type asym
  playback.pcm "plug:ausgabe_mix"
  capture.pcm "$CAPTURE"
}
ctl.!default { type hw card "$KARTE" }
ASOUND

echo "== 5/6 Wiedergabe-Dienst für die Handy-Musik"
sudo systemctl disable --now bluealsa-aplay 2>/dev/null || true
sudo tee /etc/systemd/system/bt-wiedergabe.service >/dev/null <<UNIT
[Unit]
Description=Bluetooth-Musik vom Handy über den Lautsprecher abspielen
After=bluealsa.service sound.target
Requires=bluealsa.service

[Service]
User=$NUTZER
Group=audio
ExecStart=/usr/bin/bluealsa-aplay -S -D default
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bluetooth bluealsa bt-agent bt-wiedergabe
sudo systemctl restart bluetooth bluealsa bt-agent bt-wiedergabe
bluetoothctl power on >/dev/null
bluetoothctl pairable off >/dev/null
bluetoothctl discoverable off >/dev/null

echo "== 6/6 config.yaml: Empfänger einschalten"
if grep -q '^bluetooth:' config.yaml 2>/dev/null; then
  sed -i '/^bluetooth:/,/^[^ ]/ s/^\(\s*\)empfaenger:.*/\1empfaenger: true/' config.yaml
  grep -A5 '^bluetooth:' config.yaml | grep -q 'empfaenger:' || sed -i '/^bluetooth:/a \  empfaenger: true' config.yaml
else
  printf '\nbluetooth:\n  empfaenger: true\n' >> config.yaml
fi
sudo systemctl restart assistent 2>/dev/null || true

echo
echo "Fertig. Test: 'Alexa, Bluetooth koppeln' – dann am Handy '$(.venv/bin/python -c "from assistent.config import laden; print(laden()['bluetooth']['name'])")' wählen."
echo "Hinweis: Die Gruppenrechte (bluetooth) gelten erst nach Ab- und Anmelden bzw. Neustart."
echo "Zurück zur alten Ausgabe: cp ~/.asoundrc.vor-bt-empfaenger ~/.asoundrc"
