#!/usr/bin/env bash
# Richtet eine Bluetooth-Box als Lautsprecher für den Assistenten ein.
#   ./bluetooth.sh            → Box suchen, koppeln, als Ausgabe einrichten
#   ./bluetooth.sh AA:BB:...  → bekannte MAC direkt verwenden
# Die Box muss dabei im Kopplungsmodus sein (meist BT-Taste lange drücken).
set -euo pipefail
cd "$(dirname "$0")"
MAC="${1:-}"

echo "== 1/6 Pakete (BlueZ + bluez-alsa)"
sudo apt-get update -qq
sudo apt-get install -y bluez bluez-alsa-utils libasound2-plugin-bluez

echo "== 2/6 bluealsa-Dienst (A2DP-Ausgabe, Verbindung 5 s offen halten)"
DAEMON="$(command -v bluealsad || command -v bluealsa)"
sudo mkdir -p /etc/systemd/system/bluealsa.service.d
sudo tee /etc/systemd/system/bluealsa.service.d/assistent.conf >/dev/null <<EOF
[Service]
ExecStart=
ExecStart=$DAEMON -S --keep-alive=5 -p a2dp-source
EOF
sudo rfkill unblock bluetooth || true
sudo systemctl daemon-reload
sudo systemctl enable --now bluetooth bluealsa
sudo systemctl restart bluealsa
bluetoothctl power on >/dev/null

if [ -z "$MAC" ]; then
  echo "== 3/6 Suche 20 s nach Geräten – Box jetzt in den Kopplungsmodus bringen"
  bluetoothctl --timeout 20 scan on >/dev/null || true
  echo; bluetoothctl devices | nl
  read -rp "Nummer der Box: " NR
  MAC="$(bluetoothctl devices | sed -n "${NR}p" | awk '{print $2}')"
fi
[[ "$MAC" =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]] || { echo "Ungültige MAC: '$MAC'"; exit 1; }

echo "== 4/6 Koppeln mit $MAC"
bluetoothctl --timeout 15 pair "$MAC" || true   # schlägt fehl, wenn schon gekoppelt – egal
bluetoothctl trust "$MAC"
bluetoothctl --timeout 15 connect "$MAC"
sleep 2
bluealsactl list-pcms 2>/dev/null || bluealsa-aplay -L || true

echo "== 5/6 Audioausgabe auf die Box legen (~/.asoundrc), Mikrofon bleibt"
[ -f ~/.asoundrc ] && cp ~/.asoundrc ~/.asoundrc.vor-bluetooth
CAPTURE="$(sed -n 's/.*capture\.pcm[[:space:]]*"\([^"]*\)".*/\1/p' ~/.asoundrc 2>/dev/null | head -1)"
CAPTURE="${CAPTURE:-plughw:CARD=Series,DEV=0}"
cat > ~/.asoundrc <<EOF
# Ausgabe: Bluetooth-Box $MAC   Eingang: $CAPTURE
pcm.!default {
  type asym
  playback.pcm "bt_box"
  capture.pcm "$CAPTURE"
}
pcm.bt_box {
  type plug
  slave.pcm "bluealsa:DEV=$MAC,PROFILE=a2dp"
}
EOF

# config.yaml: Box wachhalten, Mikro nach dem Sprechen etwas länger taub (BT-Latenz)
if [ -f config.yaml ]; then
  grep -q '^\s*wachhalten:' config.yaml \
    && sed -i 's/^\(\s*\)wachhalten:.*/\1wachhalten: true/' config.yaml \
    || sed -i 's/^\(\s*\)halbduplex_nachlauf_s:.*/&\n\1wachhalten: true/' config.yaml
  sed -i 's/^\(\s*\)halbduplex_nachlauf_s:.*/\1halbduplex_nachlauf_s: 0.6/' config.yaml
  sed -i 's/^\(\s*\)ausgangskanaele:.*/\1ausgangskanaele: 2/' config.yaml
fi

echo "== 6/6 Box nach Neustart/Ausschalten automatisch wieder verbinden"
sudo tee /etc/systemd/system/bt-box.service >/dev/null <<EOF
[Unit]
Description=Bluetooth-Box $MAC verbunden halten
After=bluetooth.service bluealsa.service
Wants=bluetooth.service

[Service]
ExecStart=/bin/bash -c 'while true; do bluetoothctl info $MAC | grep -q "Connected: yes" || bluetoothctl --timeout 10 connect $MAC >/dev/null 2>&1; sleep 10; done'
Restart=always

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now bt-box

echo
echo "Fertig. Test:  speaker-test -D default -c 2 -t wav -l 1"
echo "Dann:         .venv/bin/python -m assistent --test-sprache 'Hallo, ich spreche jetzt über Bluetooth.'"
