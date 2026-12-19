#!/usr/bin/env bash
# Sprachserver für den Wohnzimmer-Assistenten auf Debian 12 einrichten (z. B. eine VM in Proxmox).
# Läuft NICHT auf dem Pi. Mehrfach ausführbar: aktualisiert Programm und Dienste, die Einstellungen in
# /etc/sprachserver.env bleiben, wie sie sind.
#
#   sudo bash einrichten_debian.sh             Phonon (Sprachausgabe, Port 8091) einrichten und starten
#   sudo bash einrichten_debian.sh --parakeet  zusätzlich Spracherkennung mit Parakeet (Port 8090, ca. 2 GB RAM)
#   sudo bash einrichten_debian.sh --vosk      zusätzlich Spracherkennung mit Vosk, kleines Modell wie auf dem Pi
#                                              (Port 8090, ca. 300 MB RAM)
#
# Die Spracherkennung wird immer mit eingerichtet, läuft aber nur, wenn eingeschaltet:
#   sudo systemctl enable --now spracherkennung     bzw.   sudo systemctl disable --now spracherkennung
# Welche: STT_MOTOR in /etc/sprachserver.env (parakeet oder vosk), danach sudo systemctl restart spracherkennung
set -euo pipefail

ZIEL=/opt/sprachserver
EINSTELLUNGEN=/etc/sprachserver.env
QUELLE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MOTOR=""
case "${1:-}" in
    --parakeet) MOTOR=parakeet ;;
    --vosk) MOTOR=vosk ;;
    "") ;;
    *) echo "Unbekannte Option: $1 (erlaubt: --parakeet, --vosk)" >&2; exit 1 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
    echo "Bitte als root oder mit sudo starten: sudo bash $0 $*" >&2
    exit 1
fi

echo "== Pakete"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip >/dev/null

echo "== Programm nach $ZIEL"
mkdir -p "$ZIEL"
cp "$QUELLE/server.py" "$QUELLE/tts_server.py" "$ZIEL/"
[ -d "$ZIEL/.venv" ] || python3 -m venv "$ZIEL/.venv"
"$ZIEL/.venv/bin/pip" install -q --upgrade pip
"$ZIEL/.venv/bin/pip" install -q "numpy" "ptts>=0.8.5" "onnx-asr[cpu,hub]" "vosk>=0.3.45"

echo "== Einstellungen in $EINSTELLUNGEN"
if [ ! -f "$EINSTELLUNGEN" ]; then
    cat > "$EINSTELLUNGEN" <<'EOF'
# Einstellungen für den Sprachserver. Nach Änderungen:
#   sudo systemctl restart sprachausgabe spracherkennung

# Phonon-Modell: Token vom Typ "Read" von https://huggingface.co/settings/tokens,
# vorher auf huggingface.co/gradium/phonon-40m-de den Bedingungen zustimmen.
HF_TOKEN=
# Oder das Modell als Ordner ablegen (config.json, tokenizer.json, model.q8.gguf, default-voice.safetensors),
# dann ist kein HF_TOKEN nötig:
PHONON_MODELL=

# Optional: Schlüssel, den der Pi mitschicken muss (auf dem Pi gleich in der .env eintragen)
TTS_API_KEY=
STT_API_KEY=

TTS_PORT=8091
STT_PORT=8090
THREADS=4
EOF
    chmod 600 "$EINSTELLUNGEN"
    echo "   neu angelegt – HF_TOKEN eintragen: sudo nano $EINSTELLUNGEN"
else
    echo "   vorhanden, eigene Werte bleiben"
fi
# Neue Einstellungen späterer Fassungen ergänzen, ohne vorhandene anzurühren
if ! grep -q '^STT_MOTOR=' "$EINSTELLUNGEN"; then
    printf '\n# Spracherkennung: parakeet (genauer, ca. 2 GB RAM) oder vosk (kleines Modell wie auf dem Pi, ca. 300 MB RAM)\nSTT_MOTOR=parakeet\n' >> "$EINSTELLUNGEN"
fi
if [ -n "$MOTOR" ]; then
    sed -i "s/^STT_MOTOR=.*/STT_MOTOR=$MOTOR/" "$EINSTELLUNGEN"
fi

echo "== Dienste"
# DynamicUser: beide Dienste laufen als vorübergehender Nutzer "sprachserver" ohne Root-Rechte und ohne Login.
# Derselbe Name in beiden Diensten = dieselbe Nutzerkennung, sonst streiten sie sich um /var/lib/sprachserver.
cat > /etc/systemd/system/sprachausgabe.service <<EOF
[Unit]
Description=Sprachausgabe (Phonon) für den Wohnzimmer-Assistenten
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=$EINSTELLUNGEN
Environment=HF_HOME=/var/lib/sprachserver/hf
DynamicUser=yes
User=sprachserver
StateDirectory=sprachserver
ExecStart=$ZIEL/.venv/bin/python $ZIEL/tts_server.py --port \${TTS_PORT} --threads \${THREADS}
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/spracherkennung.service <<EOF
[Unit]
Description=Spracherkennung (Parakeet oder Vosk) für den Wohnzimmer-Assistenten
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=$EINSTELLUNGEN
Environment=HF_HOME=/var/lib/sprachserver/hf
DynamicUser=yes
User=sprachserver
StateDirectory=sprachserver
ExecStart=$ZIEL/.venv/bin/python $ZIEL/server.py --motor \${STT_MOTOR} --port \${STT_PORT} --threads \${THREADS}
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable sprachausgabe >/dev/null 2>&1
if grep -Eq '^(HF_TOKEN|PHONON_MODELL)=.+' "$EINSTELLUNGEN"; then
    systemctl restart sprachausgabe
else
    systemctl stop sprachausgabe
    echo
    echo "Phonon startet erst, wenn in $EINSTELLUNGEN HF_TOKEN oder PHONON_MODELL steht:"
    echo "   sudo nano $EINSTELLUNGEN   und danach   sudo systemctl restart sprachausgabe"
fi
if [ -n "$MOTOR" ]; then
    systemctl enable spracherkennung >/dev/null 2>&1
fi
if systemctl is-enabled --quiet spracherkennung; then
    systemctl restart spracherkennung
fi

IP="$(hostname -I | awk '{print $1}')"
echo
echo "Fertig. Beim ersten Start lädt der Dienst das Modell, das dauert ein paar Minuten:"
echo "   journalctl -u sprachausgabe -f        (fertig bei: Bereit)"
echo "Im Webinterface des Pi: Stimme → Phonon (eigener Server) → http://$IP:8091/v1"
if systemctl is-enabled --quiet spracherkennung; then
    echo "Spracherkennung → Eigener Server → http://$IP:8090/v1"
else
    echo "Spracherkennung ist eingerichtet, aber aus. Einschalten: sudo systemctl enable --now spracherkennung"
fi
