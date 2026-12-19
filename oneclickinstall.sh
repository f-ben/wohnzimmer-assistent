#!/usr/bin/env bash
# Ein-Klick-Installation: führt alle Installationsskripte nacheinander aus und zeigt am Ende die Adresse des
# Webinterfaces. Danach braucht es nur noch den Browser: anmelden, API-Schlüssel und Einstellungen eintragen.
#
#   bash oneclickinstall.sh
#
# Reihenfolge: install.sh (Pakete, Python, Stimme, Dienst) → web_einrichten.sh (Webinterface)
#              → pipewire_einrichten.sh (Ton, Bluetooth) → musik_einrichten.sh (Musik vom NAS).
# Das Web-Passwort wird – falls noch keins existiert – zufällig erzeugt und am Ende angezeigt.
# Eigenes Passwort von Anfang an:  WEB_PASSWORT='mein-passwort' bash oneclickinstall.sh   (mind. 7 Zeichen)
# Mehrfach ausführbar: vorhandenes Passwort, config.yaml und .env bleiben unangetastet.
# Weiterreichbar (an install.sh): WAKEWORD, STIMME, EINGANG_KARTE, AUSGANG_KARTE.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"
PY="$DIR/.venv/bin/python"

schritt() { printf '\n\033[1;36m######## %s\033[0m\n' "$*"; }
warnung() { printf '\033[1;33m!!  %s\033[0m\n' "$*"; }
abbruch() { printf '\033[1;31mFEHLER: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || abbruch "Nicht als root starten, sondern als normaler Nutzer (die Skripte rufen sudo selbst auf)."
command -v sudo >/dev/null || abbruch "sudo fehlt."
for datei in install.sh web_einrichten.sh pipewire_einrichten.sh musik_einrichten.sh; do
  [ -f "$DIR/$datei" ] || abbruch "$datei fehlt im Ordner $DIR."
done

# Sudo-Passwort einmal abfragen und im Hintergrund frisch halten, damit die Installation nicht mittendrin wartet
sudo -v
( while true; do sudo -n true 2>/dev/null || exit; sleep 50; kill -0 "$$" 2>/dev/null || exit; done ) &
HALTEN=$!
trap 'kill "$HALTEN" 2>/dev/null || true' EXIT

NEUES_PASSWORT=""

schritt "1/4  Grundinstallation (install.sh)"
bash "$DIR/install.sh"

schritt "2/4  Webinterface (web_einrichten.sh)"
# Passwort ohne Rückfrage setzen, damit web_einrichten.sh nicht auf Eingabe wartet
if [ ! -f "$DIR/daten/web_passwort" ]; then
  if [ -n "${WEB_PASSWORT:-}" ]; then
    [ "${#WEB_PASSWORT}" -ge 7 ] || abbruch "WEB_PASSWORT braucht mindestens 7 Zeichen."
    PW="$WEB_PASSWORT"
  else
    # 12 Zeichen ohne verwechselbare Zeichen (0/O, 1/l/I)
    PW="$("$PY" -c 'import secrets; a="abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"; print("".join(secrets.choice(a) for _ in range(12)))')"
    NEUES_PASSWORT="$PW"
  fi
  PW="$PW" "$PY" -c '
import os
from assistent.config import laden
from assistent.web.server import passwort_hash
cfg = laden()
datei = cfg["daten_ordner"] / "web_passwort"
datei.parent.mkdir(parents=True, exist_ok=True)
datei.write_text(passwort_hash(os.environ["PW"]))
datei.chmod(0o600)
'
  unset PW
  echo "Web-Passwort gesetzt."
else
  echo "Es gibt schon ein Web-Passwort – es bleibt unverändert."
fi
# Auf die Rückfrage „Neu setzen?“ (falls ein Passwort existiert) mit Nein antworten
echo n | bash "$DIR/web_einrichten.sh"

schritt "3/4  Ton und Bluetooth (pipewire_einrichten.sh)"
if ! bash "$DIR/pipewire_einrichten.sh"; then
  warnung "pipewire_einrichten.sh ist fehlgeschlagen – später einzeln wiederholen: bash pipewire_einrichten.sh"
fi

schritt "4/4  Musik vom NAS (musik_einrichten.sh)"
if ! bash "$DIR/musik_einrichten.sh"; then
  warnung "musik_einrichten.sh ist fehlgeschlagen – später einzeln wiederholen: bash musik_einrichten.sh"
fi

# ---------------------------------------------------------------- Abschluss
PORT="$("$PY" -c "from assistent.config import laden; print(laden()['web']['port'])" 2>/dev/null || echo 8080)"
NAME="$(hostname)"
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"

# Dienst kurz prüfen, damit die Adresse nicht ins Leere führt
LAEUFT="nein"
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if systemctl is-active --quiet assistent-web; then LAEUFT="ja"; break; fi
  sleep 1
done
[ "$LAEUFT" = "ja" ] || warnung "Der Dienst assistent-web läuft nicht – Log: journalctl -u assistent-web -e"

printf '\n\033[1;32m======================================================================\033[0m\n'
printf '\033[1;32m  Installation abgeschlossen\033[0m\n'
printf '\033[1;32m======================================================================\033[0m\n\n'
printf '  Webinterface:   \033[1;37mhttp://%s.local:%s\033[0m\n' "$NAME" "$PORT"
[ -z "$IP" ] || printf '  oder:           \033[1;37mhttp://%s:%s\033[0m\n' "$IP" "$PORT"
echo
if [ -n "$NEUES_PASSWORT" ]; then
  printf '  Passwort:       \033[1;37m%s\033[0m\n' "$NEUES_PASSWORT"
  echo "                  (wird nur jetzt angezeigt – bitte notieren; ändern: $PY -m assistent.web --passwort)"
elif [ -n "${WEB_PASSWORT:-}" ]; then
  echo "  Passwort:       das von dir mit WEB_PASSWORT gesetzte"
else
  echo "  Passwort:       das bisherige (neu setzen: $PY -m assistent.web --passwort)"
fi
cat <<EOF

  Nächste Schritte im Browser:
    1. Anmelden.
    2. API-Schlüssel und Einstellungen eintragen (Gehirn, Spracherkennung, Stimme, Home Assistant, Musik …).
    3. Assistent starten (Webinterface oder: sudo systemctl start assistent).

  Hinweis: Wurde die Gruppe "bluetooth/audio" neu zugewiesen, einmal neu starten:  sudo reboot
EOF
