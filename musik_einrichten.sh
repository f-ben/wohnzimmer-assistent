#!/usr/bin/env bash
# Einmalig für die Musik vom NAS: mpv (Abspieler), cifs-utils (Windows-/NAS-Freigaben), Einhäng-Helfer und die
# sudo-Regel, mit der das Webinterface die Freigabe einhängen darf. Mehrfach ausführbar.
# Danach im Webinterface unter Einstellungen → Musik die Freigabe eintragen.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
NUTZER="$(id -un)"

echo "== 1/3 Pakete (mpv, cifs-utils)"
sudo apt-get install -y -qq --no-install-recommends mpv cifs-utils >/dev/null

echo "== 2/3 Einhäng-Helfer"
# Eine root-eigene Kopie: die Datei im Projektordner gehört $NUTZER und dürfte sonst beliebig geändert werden
sudo install -o root -g root -m 755 "$DIR/musik_einhaengen.sh" /usr/local/sbin/assistent-musik-einhaengen

echo "== 3/3 Rechte: nur der Helfer ohne Passwort"
REGEL=$(mktemp)
cat > "$REGEL" <<RULES
# Wohnzimmer-Assistent Musik (musik_einrichten.sh)
$NUTZER ALL=(root) NOPASSWD: /usr/local/sbin/assistent-musik-einhaengen
RULES
sudo visudo -cf "$REGEL" >/dev/null
sudo install -m 440 "$REGEL" /etc/sudoers.d/assistent-musik
rm -f "$REGEL"

echo
echo "Fertig. Jetzt im Webinterface: Einstellungen → Musik → Freigabe eintragen und „Verbinden“."
if systemctl is-active --quiet mnt-musik.automount 2>/dev/null; then
  echo "Hinweis: Die Freigabe ist schon eingerichtet; der Helfer ist jetzt auf dem neuesten Stand."
fi
