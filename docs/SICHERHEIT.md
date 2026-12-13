# Sicherheit

| Thema | Stand | Was du tun solltest |
|---|---|---|
| `.env` mit API-Schlüsseln | `chmod 600`, nicht im Paket, im Webinterface nur maskiert | nie ins Git/ZIP; bei Verdacht Schlüssel beim Anbieter neu erzeugen |
| Webinterface | Passwort (scrypt), Cookie `HttpOnly; SameSite=Strict`, CSRF-Header, Sperre nach 10 Fehlversuchen/min | starkes Passwort; **nur im Heimnetz**, keine Portfreigabe (nur HTTP, kein TLS) |
| sudo-Rechte | `/etc/sudoers.d/assistent-web` erlaubt nur bestimmte Befehle | nicht erweitern, ohne zu wissen warum |
| Notfall-Hotspot | Standard-Passwort `assistent-einrichten` | `web.hotspot_passwort` ändern |
| Eigener KI-Server | lauscht oft auf `0.0.0.0` | API-Key verlangen (`LOKAL_API_KEY`) oder Firewall nur für den Pi |
| Home Assistant | langlebiges Token mit vollen Rechten | `erlaubte_domains` knapp halten, **kein `lock`**; in HA nur nötige Entitäten für Assist freigeben |
| Bluetooth-Kopplung | ohne PIN, aber nur im Kopplungsfenster (`kopplung_s`) sichtbar | Fenster nicht dauerhaft offen lassen |
| Websuche / Webseiten | Inhalte gelten als fremd, Systemprompt verbietet Anweisungen daraus zu befolgen; `webseite_lesen` blockiert LAN-Adressen | – |
| Update per ZIP | Pfade außerhalb des Projekts werden verworfen, eigene Dateien geschützt | nur eigene/vertrauenswürdige ZIPs einspielen – sie enthalten ausführbaren Code |
| Eigene Wake-Word-Modelle | werden als `.onnx` geladen | nur aus vertrauenswürdiger Quelle |
| Mikrofon | Audio geht nach dem Wake Word an die Spracherkennung (Groq/OpenAI) | wer das nicht will: `stt.anbieter: lokal` (langsam auf dem CM4) |
