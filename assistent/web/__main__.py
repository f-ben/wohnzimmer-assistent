"""Webinterface starten oder Passwort setzen.

    python -m assistent.web              Webinterface (Port aus config.yaml, Standard 8080)
    python -m assistent.web --passwort   Passwort für die Anmeldung setzen
"""
from __future__ import annotations

import argparse
import getpass
import logging
import sys

from ..config import laden
from .server import passwort_hash, starten


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--passwort", action="store_true", help="Passwort setzen")
    p.add_argument("--debug", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    cfg = laden()
    if args.passwort:
        pw = getpass.getpass("Neues Passwort fürs Webinterface: ")
        if len(pw) < 7:
            sys.exit("Bitte mindestens 7 Zeichen.")
        if getpass.getpass("Nochmal: ") != pw:
            sys.exit("Die beiden Eingaben stimmen nicht überein.")
        datei = cfg["daten_ordner"] / "web_passwort"
        datei.write_text(passwort_hash(pw))
        datei.chmod(0o600)
        print(f"Gespeichert in {datei}. Angemeldete Browser bleiben bis zum Neustart des Dienstes angemeldet.")
        return
    starten(cfg)


if __name__ == "__main__":
    main()
