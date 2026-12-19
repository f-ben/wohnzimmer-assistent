# Sprachserver auf Debian (Phonon, Parakeet, Vosk)

Phonon (Sprachausgabe) und die Spracherkennung (Parakeet oder Vosk) können statt auf dem Pi auf einem Rechner im Heimnetz laufen,
z. B. einer Debian-12-VM in Proxmox. Der Pi spart so Speicher, und der Server rechnet schneller. Text und Aufnahmen
bleiben im Heimnetz und werden auf dem Server weder gespeichert noch protokolliert.

| Dienst | Programm | Port | RAM |
|---|---|---|---|
| `sprachausgabe` | `stt_server/tts_server.py` (Phonon) | 8091 | einige 100 MB |
| `spracherkennung` | `stt_server/server.py`, Parakeet **oder** Vosk | 8090 | Parakeet etwa 2 GB, Vosk etwa 300 MB |

Gemessen (4 Kerne, Container): beide brauchen etwa 0,16 s je Sekunde Ton. Parakeet erkennt aber deutlich besser
(Satzzeichen, Groß/klein, Wake Word richtig statt „herr jahres“) – wenn der RAM reicht, Parakeet nehmen.
Vosk nutzt dasselbe kleine deutsche Modell wie auf dem Pi (`vosk-model-small-de-0.15`, 45 MB) und lädt es beim
ersten Start nach `/var/lib/sprachserver/vosk-de`. Parakeet erkennt freie Fragen und Namen deutlich besser.

Für beide zusammen (plus SearXNG) reichen 4 GB RAM und 4 Kerne.

## Proxmox

**Container (CT/LXC):** nichts am Prozessor einzustellen, der Container nutzt den Prozessor des Hosts direkt.
Arbeitsspeicher unter Ressourcen → Arbeitsspeicher. Die Dienste laufen mit eingeschränkten Rechten, dafür braucht der
Container Optionen → Features → „Verschachtelung“ (bei neuen Containern meist schon an). Fehlt sie, zeigt
`systemctl status sprachausgabe` einen Fehler mit `NAMESPACE`.

**Virtuelle Maschine (VM):** In der VM unter **Hardware → Prozessoren → Bearbeiten** den **Typ** auf `host` stellen. Sonst sieht die VM die
schnellen Rechenbefehle des Prozessors (AVX2) nicht, und Phonon und Parakeet rechnen deutlich langsamer. Danach die
VM ganz herunterfahren und neu starten (ein Neustart von innen reicht nicht). Alternativ auf dem Proxmox-Host:
`qm set <VM-Nummer> --cpu host`.

## Einrichten

1. Ordner `stt_server/` auf den Server kopieren, z. B. `scp -r stt_server ben@<server>:~`.
2. Auf dem Server: `sudo bash ~/stt_server/einrichten_debian.sh` – als root einfach ohne `sudo`
   (mit `--parakeet` oder `--vosk` wird die Spracherkennung gleich mit eingeschaltet).
3. `HF_TOKEN` eintragen: `sudo nano /etc/sprachserver.env`, danach `sudo systemctl restart sprachausgabe`.
   Den Token gibt es unter huggingface.co/settings/tokens (Typ „Read“). Vorher auf
   huggingface.co/gradium/phonon-40m-de den Bedingungen zustimmen. Ohne Token: die Modelldateien in einen Ordner
   legen und dessen Pfad als `PHONON_MODELL` eintragen.
4. Beim ersten Start lädt der Dienst das Modell: `journalctl -u sprachausgabe -f`, fertig bei „Bereit“.

Das Skript lässt sich mehrfach ausführen, z. B. nach einem Update des Ordners. `/etc/sprachserver.env` bleibt dabei,
wie sie ist (Ports, Kerne, Token, Schlüssel).

## Auf dem Pi

- **Stimme:** Webinterface → Einstellungen → Stimme → „Phonon (eigener Server)“ → `http://<server>:8091/v1` →
  Stimme wählen → Testen und übernehmen. Ist der Server aus, spricht der Pi mit Piper und versucht es nach einer
  Minute wieder.
- **Spracherkennung:** in `/etc/sprachserver.env` `STT_MOTOR=parakeet` oder `STT_MOTOR=vosk` wählen, einschalten mit
  `sudo systemctl enable --now spracherkennung` (nach einem Wechsel: `sudo systemctl restart spracherkennung`), dann
  Webinterface → Spracherkennung → „Eigener Server“ → `http://<server>:8090/v1`. Ist der Server aus, versteht der
  Assistent nichts – er weicht bewusst nicht heimlich auf die Cloud aus. Zurück auf Groq oder Vosk jederzeit über
  dasselbe Auswahlfeld. Ausschalten auf dem Server: `sudo systemctl disable --now spracherkennung`.

## Nutzer und Dateien

Das Skript braucht root. Die Dienste selbst laufen nicht als root, sondern als Nutzer `sprachserver`, den systemd nur
für die Laufzeit anlegt (kein Login, kein Passwort, keine Rechte außerhalb seines Ordners).

| Pfad | Inhalt | gehört |
|---|---|---|
| `/opt/sprachserver/` | Programm und Python-Umgebung | root, für die Dienste nur lesbar |
| `/var/lib/sprachserver/` | heruntergeladene Modelle | `sprachserver` |
| `/etc/sprachserver.env` | Einstellungen, Token | root, nur für root lesbar (systemd liest sie vor dem Start) |

## Stimme als Strom

Der Pi holt den Ton stückweise (`"stream": true`) und spielt den Satzanfang, während der Server den Rest noch
rechnet. Der erste Ton kommt so nach wenigen Zehntelsekunden statt nach dem ganzen Satz. Dafür braucht der Server
die neue `tts_server.py` – nach einem Update den Ordner `stt_server/` neu kopieren und das Einrichtungsskript
noch einmal laufen lassen. Ein älterer Server liefert weiter ganze Sätze; der Pi kommt mit beidem zurecht.

## Log

`journalctl -u sprachausgabe -f` bzw. `journalctl -u spracherkennung -f` zeigt jede Anfrage mit der IP des Pi,
Stimme bzw. erkanntem Text und Rechenzeit, z. B. `192.168.100.20: Stimme Nele, 42 Zeichen → 2.9 s Ton in 0.41 s gerechnet`.

## Schlüssel (optional)

Soll nur der Pi die Server benutzen dürfen: in `/etc/sprachserver.env` `TTS_API_KEY` bzw. `STT_API_KEY` setzen,
Dienste neu starten und denselben Wert im Webinterface bei den Schlüsseln eintragen.
