#!/usr/bin/env bash
# Hängt die Musik-Freigabe (SMB/CIFS) nach /mnt/musik ein – nur lesend, über systemd-Automount.
# Läuft als root. musik_einrichten.sh kopiert es nach /usr/local/sbin/assistent-musik-einhaengen;
# das Webinterface darf nur genau diese Kopie per sudo aufrufen.
#
#   assistent-musik-einhaengen einhaengen //server/freigabe/ordner [benutzer] [optionen]   (Passwort über stdin)
#   assistent-musik-einhaengen aushaengen
#   assistent-musik-einhaengen status
#
# Mehrfach ausführbar: schreibt Zugangsdaten und Units jedes Mal neu und hängt neu ein.
set -euo pipefail

ZIEL=/mnt/musik
UNIT=mnt-musik
ZUGANG=/etc/assistent/musik-zugang
NUTZER="${SUDO_USER:-root}"

fehler() { echo "FEHLER: $*" >&2; exit 2; }

[ "$(id -u)" -eq 0 ] || fehler "muss als root laufen (sudo)"

status() {
  if systemctl is-active --quiet "$UNIT.automount" 2>/dev/null; then
    if timeout 20 ls "$ZIEL" >/dev/null 2>&1 && mountpoint -q "$ZIEL"; then
      echo "OK: eingehängt ($(find "$ZIEL" -maxdepth 1 -mindepth 1 2>/dev/null | wc -l) Einträge oben)"
      return 0
    fi
    echo "FEHLER: Freigabe nicht erreichbar"
    journalctl -u "$UNIT.mount" -n 5 --no-pager -o cat 2>/dev/null | grep -v '^$' || true
    return 1
  fi
  echo "AUS: nicht eingerichtet"
  return 1
}

case "${1:-}" in
  einhaengen)
    FREIGABE="${2:-}"
    BENUTZER="${3:-}"
    EXTRA="${4:-}"
    FREIGABE="${FREIGABE//\\//}"          # \\server\freigabe → //server/freigabe
    FREIGABE="${FREIGABE%/}"
    # Der Wert landet in einer systemd-Unit: keine Zeichen, die dort oder in der Shell etwas bedeuten
    MUSTER='^//[A-Za-z0-9._-]+(/[^/%$`"\\;|&<>*?'"'"']+)+$'
    [[ "$FREIGABE" =~ $MUSTER ]] || fehler "Freigabe '$FREIGABE' ungültig (Form: //server/freigabe/ordner)"
    [[ "$BENUTZER" =~ ^[A-Za-z0-9._@-]*$ ]] || fehler "Benutzername enthält unerlaubte Zeichen"
    [[ "$EXTRA" =~ ^[A-Za-z0-9=.,_-]*$ ]] || fehler "Optionen enthalten unerlaubte Zeichen"
    IFS= read -r PASSWORT || true      # eine Zeile von stdin
    # Leer bei gleichem Benutzer: das bisherige Passwort behalten (das Webinterface kennt es nicht)
    if [ -z "$PASSWORT" ] && [ -n "$BENUTZER" ] && [ -f "$ZUGANG" ] && grep -qxF "username=$BENUTZER" "$ZUGANG"; then
      PASSWORT=$(sed -n 's/^password=//p' "$ZUGANG")
    fi

    UID_N=$(id -u "$NUTZER"); GID_N=$(id -g "$NUTZER")
    install -d -m 700 /etc/assistent
    umask 077
    if [ -n "$BENUTZER" ]; then
      printf 'username=%s\npassword=%s\n' "$BENUTZER" "$PASSWORT" > "$ZUGANG"
      ANMELDUNG="credentials=$ZUGANG"
    else
      rm -f "$ZUGANG"
      ANMELDUNG="guest"
    fi
    chmod 600 "$ZUGANG" 2>/dev/null || true
    umask 022

    OPTIONEN="ro,$ANMELDUNG,uid=$UID_N,gid=$GID_N,file_mode=0444,dir_mode=0555,iocharset=utf8,_netdev,nofail"
    [ -n "$EXTRA" ] && OPTIONEN="$OPTIONEN,$EXTRA"
    WHAT="$FREIGABE"

    systemctl stop "$UNIT.automount" "$UNIT.mount" 2>/dev/null || true
    install -d -m 755 "$ZIEL"
    cat > "/etc/systemd/system/$UNIT.mount" <<UNIT
# Wohnzimmer-Assistent: Musik vom NAS (musik_einhaengen.sh)
[Unit]
Description=Musik vom NAS
After=network-online.target
Wants=network-online.target

[Mount]
What=$WHAT
Where=$ZIEL
Type=cifs
Options=$OPTIONEN
TimeoutSec=20
UNIT
    cat > "/etc/systemd/system/$UNIT.automount" <<UNIT
# Wohnzimmer-Assistent: Musik vom NAS (musik_einhaengen.sh)
[Unit]
Description=Musik vom NAS (bei Bedarf einhängen)

[Automount]
Where=$ZIEL
TimeoutIdleSec=0

[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable --now "$UNIT.automount" >/dev/null
    status
    ;;
  aushaengen)
    systemctl disable --now "$UNIT.automount" >/dev/null 2>&1 || true
    systemctl stop "$UNIT.mount" 2>/dev/null || true
    rm -f "/etc/systemd/system/$UNIT.mount" "/etc/systemd/system/$UNIT.automount" "$ZUGANG"
    systemctl daemon-reload
    echo "AUS: ausgehängt"
    ;;
  status)
    status
    ;;
  *)
    echo "Aufruf: $0 einhaengen //server/freigabe [benutzer] [optionen] | aushaengen | status" >&2
    exit 2
    ;;
esac
