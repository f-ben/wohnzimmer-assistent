#!/usr/bin/env bash
# Stellt den Ton auf PipeWire um. Danach kann der Assistent gleichzeitig
#   - Musik vom Handy per Bluetooth empfangen,
#   - Ton an eine Bluetooth-Box senden (oder an den USB-Lautsprecher),
#   - beides mischen – die Ausgabe wählst du im Webinterface oder per Sprache ("spiel über die Küchenbox").
# Ersetzt bluez-alsa/dmix aus bt_empfaenger.sh und bluetooth.sh (deren Einstellungen werden gesichert/abgeschaltet).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
NUTZER="$(id -un)"
UID_NR="$(id -u)"
cd "$DIR"
export XDG_RUNTIME_DIR="/run/user/$UID_NR"

echo "== 1/7 Pakete"
sudo apt-get update -qq
sudo apt-get install -y -qq pipewire pipewire-alsa pipewire-pulse pipewire-bin wireplumber \
     libspa-0.2-bluetooth bluez bluez-tools >/dev/null
sudo usermod -aG bluetooth,audio "$NUTZER"

echo "== 2/7 bluez-alsa und alte Bluetooth-Dienste abschalten (würden sich mit PipeWire streiten)"
for d in bt-wiedergabe bt-box bluealsa bluealsa-aplay; do
  sudo systemctl disable --now "$d" 2>/dev/null || true
done
sudo rm -f /etc/systemd/system/bluealsa.service.d/assistent.conf
sudo systemctl mask bluealsa 2>/dev/null || true

echo "== 3/7 Bluetooth: als Lautsprecher sichtbar, Kopplung ohne PIN nur im Kopplungsfenster"
sudo sed -i -e 's/^#\?\s*Class\s*=.*/Class = 0x240414/' -e 's/^#\?\s*JustWorksRepairing\s*=.*/JustWorksRepairing = always/' /etc/bluetooth/main.conf
grep -q '^Class = 0x240414' /etc/bluetooth/main.conf || sudo sed -i '/^\[General\]/a Class = 0x240414' /etc/bluetooth/main.conf
if [ ! -f /etc/systemd/system/bt-agent.service ]; then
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
fi

echo "== 4/7 PipeWire ohne Anmeldung laufen lassen (kein Bildschirm, kein Login)"
sudo loginctl enable-linger "$NUTZER"
mkdir -p ~/.config/wireplumber/wireplumber.conf.d
cat > ~/.config/wireplumber/wireplumber.conf.d/51-assistent.conf <<'CONF'
# wohnzimmer-assistent: Bluetooth auch ohne angemeldeten Bildschirm-Nutzer,
# nur Musikprofile (A2DP) – Handy als Quelle, Boxen als Ziel
wireplumber.profiles = {
  main = {
    monitor.bluez.seat-monitoring = disabled
  }
}
monitor.bluez.properties = {
  bluez5.roles = [ a2dp_sink a2dp_source ]
  bluez5.auto-connect = [ a2dp_sink a2dp_source ]
}
CONF
systemctl --user daemon-reload
systemctl --user enable --now pipewire pipewire-pulse wireplumber
systemctl --user restart wireplumber

echo "== 5/7 ALSA-Standard auf PipeWire (alte ~/.asoundrc wird gesichert)"
if [ -f ~/.asoundrc ]; then
  mv ~/.asoundrc ~/.asoundrc.vor-pipewire
  echo "   ~/.asoundrc → ~/.asoundrc.vor-pipewire"
fi
# Mikrofon (Tascam) als Standard-Eingang – PipeWire braucht nach dem Start ein paar Sekunden
for i in 1 2 3 4 5 6 7 8 9 10; do wpctl status >/dev/null 2>&1 && break; sleep 1; done
.venv/bin/python - <<'PY' || echo "   Eingang konnte nicht gesetzt werden – später mit 'wpctl status' prüfen"
import json, re, subprocess, time
for versuch in range(10):
    dump = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True).stdout or "[]")
    quellen = [o for o in dump if o.get("type") == "PipeWire:Interface:Node"
               and (o.get("info") or {}).get("props", {}).get("media.class") == "Audio/Source"]
    tascam = [o for o in quellen if re.search(r"tascam|dr.?05|dr series",
              json.dumps(o["info"]["props"]), re.I)]
    if tascam:
        q = tascam[0]
        subprocess.run(["wpctl", "set-default", str(q["id"])], check=True)
        print("   Eingang:", q["info"]["props"].get("node.description", q["id"]))
        break
    time.sleep(1)
else:
    namen = [o["info"]["props"].get("node.description") for o in quellen]
    print("   Tascam nicht gefunden. Eingänge:", ", ".join(map(str, namen)) or "keine")
PY

echo "== 6/7 Dienste: Assistent und Webinterface sprechen mit PipeWire"
for d in assistent assistent-web; do
  sudo mkdir -p "/etc/systemd/system/$d.service.d"
  sudo tee "/etc/systemd/system/$d.service.d/pipewire.conf" >/dev/null <<UNIT
[Unit]
After=user@$UID_NR.service bluetooth.service
Wants=user@$UID_NR.service

[Service]
Environment=XDG_RUNTIME_DIR=/run/user/$UID_NR
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$UID_NR/bus
UNIT
done
sudo systemctl daemon-reload
sudo systemctl enable --now bluetooth bt-agent
sudo systemctl restart bluetooth bt-agent
# bluetoothd braucht nach dem Neustart einen Moment – bluetoothctl stürzt sonst gern ab (Segmentation fault).
# Deshalb warten und die Grundeinstellung direkt über D-Bus setzen; Fehler hier brechen das Skript nicht ab.
ADAPTER=/org/bluez/hci0
for i in $(seq 1 20); do
  busctl --system get-property org.bluez $ADAPTER org.bluez.Adapter1 Powered >/dev/null 2>&1 && break
  sleep 1
done
busctl --system set-property org.bluez $ADAPTER org.bluez.Adapter1 Powered b true 2>/dev/null || echo "   Hinweis: Bluetooth ließ sich nicht einschalten"
busctl --system set-property org.bluez $ADAPTER org.bluez.Adapter1 Pairable b false 2>/dev/null || true
busctl --system set-property org.bluez $ADAPTER org.bluez.Adapter1 Discoverable b false 2>/dev/null || true

echo "== 7/7 config.yaml: audio.system = pipewire, Bluetooth-Empfänger an"
cp config.yaml config.yaml.vor-pipewire
.venv/bin/python - <<'PY'
import re, pathlib
p = pathlib.Path("config.yaml"); s = p.read_text(encoding="utf-8")
def setzen(s, block, schluessel, wert):
    if re.search(rf"^{block}:", s, re.M) is None:
        return s.rstrip() + f"\n\n{block}:\n  {schluessel}: {wert}\n"
    m = re.search(rf"^{block}:\n((?:[ \t]+.*\n|\n)*)", s, re.M)
    inhalt = m.group(1)
    if re.search(rf"^\s+{schluessel}:", inhalt, re.M):
        neu = re.sub(rf"^(\s+){schluessel}:.*$", rf"\g<1>{schluessel}: {wert}", inhalt, count=1, flags=re.M)
    else:
        neu = f"  {schluessel}: {wert}\n" + inhalt
    return s[:m.start(1)] + neu + s[m.end(1):]
s = setzen(s, "audio", "system", "pipewire")
s = setzen(s, "audio", "eingang", "default")
s = setzen(s, "audio", "ausgang", "default")
s = setzen(s, "bluetooth", "empfaenger", "true")
p.write_text(s, encoding="utf-8")
PY
# Standard-Ausgabe: der USB-Lautsprecher (nicht HDMI, das PipeWire sonst gern nimmt)
.venv/bin/python - <<'PY'
from assistent.audioweg import Audioweg
from assistent.config import laden
weg = Audioweg(laden())
lokal = [a for a in weg.ausgaben_pipewire() if a["typ"] == "lokal"]
usb = [a for a in lokal if ".usb-" in a["name"]] or [a for a in lokal if "hdmi" not in a["name"].lower()]
if usb:
    print("   Ausgabe:", weg.waehlen(name=usb[0]["name"]).get("ausgabe"))
else:
    print("   Keine USB-Ausgabe gefunden – im Webinterface unter Bluetooth → Ausgabe wählen")
PY
sudo systemctl restart assistent assistent-web 2>/dev/null || true

echo
echo "Fertig. Ausgabe wählen: Webinterface → Bluetooth → 'Ausgabe', oder 'Alexa, spiel über die <Name der Box>'."
echo "Neue Box: in den Kopplungsmodus bringen, dann im Webinterface 'Neue Box suchen'."
echo "Wichtig: WLAN auf 5 GHz stellen, sonst stören sich WLAN und zwei Bluetooth-Verbindungen."
echo "Zurück: cp config.yaml.vor-pipewire config.yaml; mv ~/.asoundrc.vor-pipewire ~/.asoundrc; sudo systemctl unmask bluealsa"
