#!/usr/bin/env bash
# Installiert den Wohnzimmer-Assistenten auf Raspberry Pi OS (64-bit, Lite empfohlen).
# Aufruf im Projektordner:  ./install.sh
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NUTZER="$(id -un)"
VENV="$DIR/.venv"
PY="$VENV/bin/python"
WAKEWORD="${WAKEWORD:-hey_jarvis}"
STIMME="${STIMME:-de_DE-thorsten-medium}"

schritt() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warnung() { printf '\033[1;33m!!  %s\033[0m\n' "$*"; }

schritt "Systempakete"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-dev libportaudio2 alsa-utils libusb-1.0-0 git libasound2-plugins

schritt "Python-Umgebung in $VENV"
python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip wheel
"$VENV/bin/pip" install -q -r "$DIR/requirements.txt"
"$VENV/bin/pip" install -q --no-deps "openwakeword==0.6.0"

schritt "Wake-Word-Modell ($WAKEWORD) und Stimme ($STIMME) laden"
"$PY" -c "import openwakeword.utils as u; u.download_models(['$WAKEWORD'])"
mkdir -p "$DIR/stimmen" "$DIR/daten" "$DIR/modelle"
if [ ! -f "$DIR/stimmen/$STIMME.onnx" ]; then
  "$PY" -m piper.download_voices "$STIMME" --data-dir "$DIR/stimmen"
fi

schritt "Konfiguration"
[ -f "$DIR/config.yaml" ] || cp "$DIR/config.example.yaml" "$DIR/config.yaml"
if [ ! -f "$DIR/.env" ]; then
  cp "$DIR/.env.example" "$DIR/.env"
  warnung "Trag deine API-Schlüssel in $DIR/.env ein!"
fi
chmod 600 "$DIR/.env"

schritt "Audio: Standardgeräte einrichten"
# Standard: reSpeaker XVF3800 für Ein- und Ausgabe. Andere Karten per Umgebungsvariable,
# Kartenname aus 'arecord -l' / 'aplay -l' bzw. /proc/asound/cards, z. B.:
#   EINGANG_KARTE=DR05X AUSGANG_KARTE=Array ./install.sh
XVF="$(sed -n 's/^ *[0-9]* \[\([^] ]*\) *\]:.*\(XVF3800\|reSpeaker\).*/\1/Ip' /proc/asound/cards | head -n1)"
EIN="${EINGANG_KARTE:-$XVF}"
AUS="${AUSGANG_KARTE:-$XVF}"
if grep -Eq '^\s+system:\s*"?pipewire' "$DIR/config.yaml" 2>/dev/null; then
  # Nach pipewire_einrichten.sh würde eine ~/.asoundrc PipeWire umgehen und die Karten blockieren
  echo "audio.system ist pipewire – ~/.asoundrc bleibt unangetastet (Ausgabe wählst du im Webinterface)."
elif [ -n "$EIN" ] && [ -n "$AUS" ]; then
  if [ -f "$HOME/.asoundrc" ] && ! grep -q "wohnzimmer-assistent" "$HOME/.asoundrc"; then
    cp "$HOME/.asoundrc" "$HOME/.asoundrc.vorher"
    warnung "Vorhandene ~/.asoundrc gesichert als ~/.asoundrc.vorher"
  fi
  cat > "$HOME/.asoundrc" <<EOF
# wohnzimmer-assistent: Standard-Ein- und -Ausgabe
# Saubere Umrechnung z. B. 48 kHz → 16 kHz (statt linear, das verschmiert die Sprache fürs Wake Word)
defaults.pcm.rate_converter "speexrate_medium"
pcm.!default {
  type asym
  playback.pcm "plughw:CARD=$AUS,DEV=0"
  capture.pcm  "plughw:CARD=$EIN,DEV=0"
}
ctl.!default {
  type hw
  card "$AUS"
}
EOF
  echo "Eingang: $EIN   Ausgang: $AUS"
  # Hardware-Lautstärke der Ausgabekarte hochziehen; geregelt wird in der Software.
  amixer -c "$AUS" scontrols 2>/dev/null | sed -n "s/^Simple mixer control '\(.*\)',.*/\1/p" |
    while IFS= read -r regler; do
      amixer -q -c "$AUS" sset "$regler" 100% unmute 2>/dev/null || true
    done
  if [ -z "$XVF" ] || [ "$EIN" != "$XVF" ]; then
    # Mikrofon ohne Echounterdrückung: während der Ausgabe taub schalten
    sed -i 's/^  halbduplex: false/  halbduplex: true/' "$DIR/config.yaml"
    echo "Mikrofon ohne Echounterdrückung erkannt: halbduplex in config.yaml eingeschaltet."
  else
    sed -i 's/^  halbduplex: true/  halbduplex: false/' "$DIR/config.yaml"
  fi
else
  warnung "Keine Audiokarte gefunden (USB eingesteckt?). Später mit ./install.sh erneut einrichten."
fi

schritt "USB-Rechte für den LED-Ring"
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="2886", ATTR{idProduct}=="001a", MODE="0666"' |
  sudo tee /etc/udev/rules.d/60-respeaker-xvf3800.rules >/dev/null
sudo udevadm control --reload-rules && sudo udevadm trigger

schritt "Autostart (systemd-Dienst 'assistent')"
sed -e "s|@NUTZER@|$NUTZER|g" -e "s|@DIR@|$DIR|g" "$DIR/assistent.service" |
  sudo tee /etc/systemd/system/assistent.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable assistent.service >/dev/null

schritt "Fertig"
cat <<EOF
Nächste Schritte:
  1. API-Schlüssel eintragen:     nano $DIR/.env
  2. Ort/Name anpassen:           nano $DIR/config.yaml
  3. Testen:
       $PY -m assistent --test-sprache "Hallo, ich bin dein neuer Assistent."
       $PY -m assistent --test-mikro
       $PY -m assistent --text
  4. Starten:                     sudo systemctl start assistent
     Log ansehen:                 journalctl -u assistent -f
  5. Webinterface (einmalig):     ./web_einrichten.sh
     Nur Passwort fürs Web neu:   $PY -m assistent.web --passwort
     (install.sh selbst setzt kein Web-Passwort – eine Passwortabfrage hier war sudo.)
EOF
