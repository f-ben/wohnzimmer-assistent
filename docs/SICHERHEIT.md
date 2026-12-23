# Sicherheit

| Thema | Stand | Was du tun solltest |
|---|---|---|
| `.env` mit API-Schlüsseln | `chmod 600`, nicht im Paket, im Webinterface nur maskiert | nie ins Git/ZIP; bei Verdacht Schlüssel beim Anbieter neu erzeugen |
| Webinterface | Passwort (scrypt), Cookie `HttpOnly; SameSite=Strict`, CSRF-Header, Sperre nach 10 Fehlversuchen/min | starkes Passwort; **nur im Heimnetz**, keine Portfreigabe (nur HTTP, kein TLS) |
| Handy-App | eigener Zugangsschlüssel je Handy (256 Bit, gespeichert nur als SHA-256), gilt **nur** für `/api/app/…`; Kopplungscode 10 min, einmalig, max. 5 Versuche | verlorenes Handy unter System → Handy-App **entfernen**; von unterwegs nur per VPN (WireGuard), nie per Portfreigabe. Über die PV-Kachel kann ein gekoppeltes Handy den Wert beliebiger `sensor.…`-Entitäten aus Home Assistant lesen (nur lesen, nur diese Domain). Ein gekoppeltes Handy kann außerdem das Log lesen (`/api/app/logs`) – darin stehen gestellte Fragen und Antworten, Schlüssel und Passwörter schreibt der Assistent nicht ins Log. Es kann auch das KI-Modell umstellen (`/api/app/sprachmodell`, nur das Modell des eingestellten Anbieters – nicht Anbieter, Serveradresse oder Schlüssel) |
| sudo-Rechte | `/etc/sudoers.d/assistent-web` erlaubt nur bestimmte Befehle; `/etc/sudoers.d/assistent-musik` nur den root-eigenen Einhäng-Helfer `/usr/local/sbin/assistent-musik-einhaengen` (nicht die Datei im Projektordner, die gehört `ben`) | nicht erweitern, ohne zu wissen warum; nach einem Update des Helfers `bash musik_einrichten.sh` |
| Musik-Freigabe | Passwort nur in `/etc/assistent/musik-zugang` (root, 600), geht per stdin an den Helfer – nicht in `config.yaml`, `.env`, Log oder Browser; Freigabe wird **nur lesend** eingehängt | für die Musik einen eigenen NAS-Benutzer mit nur Leserechten nehmen |
| Notfall-Hotspot | Standard-Passwort `assistent-einrichten` | `web.hotspot_passwort` ändern |
| Eigener KI-Server | lauscht oft auf `0.0.0.0` | API-Key verlangen (`LOKAL_API_KEY`) oder Firewall nur für den Pi |
| Home Assistant | langlebiges Token mit vollen Rechten | `erlaubte_domains` knapp halten, **kein `lock`** (gilt auch für Sätze an Assist, dort aber nur per Worterkennung); in HA nur nötige Entitäten für Assist freigeben |
| Bluetooth-Kopplung | ohne PIN, aber nur im Kopplungsfenster (`kopplung_s`) sichtbar | Fenster nicht dauerhaft offen lassen |
| Websuche / Webseiten | Inhalte gelten als fremd, Systemprompt verbietet Anweisungen daraus zu befolgen; `webseite_lesen` blockiert LAN-Adressen | – |
| Update per ZIP | Pfade außerhalb des Projekts werden verworfen, eigene Dateien geschützt | nur eigene/vertrauenswürdige ZIPs einspielen – sie enthalten ausführbaren Code |
| Eigene Wake-Word-Modelle | werden als `.onnx` geladen | nur aus vertrauenswürdiger Quelle |
| Mikrofon | Audio geht nach dem Wake Word an die Spracherkennung (Groq/OpenAI) | wer das nicht will: `stt.anbieter: lokal` (langsam auf dem CM4) |
