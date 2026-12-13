"""Interne Steuer-Schnittstelle des Assistenten – nur auf 127.0.0.1, für das Webinterface.

GET  /zustand   Zustand, Mikro-Pegel, Wake-Word-Score, letzte Frage/Antwort
POST /sagen     {"text": "..."} – Probesatz sprechen
"""
from __future__ import annotations

import json
import logging
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger(__name__)

# Gegenseite hat aufgelegt (Browser-Tab zu, Webinterface-Timeout, während der Pi ausgelastet war):
# kein Fehler, nur kein Empfänger mehr für die Antwort.
VERBINDUNG_WEG = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)


class RuhigerServer(ThreadingHTTPServer):
    """ThreadingHTTPServer, der abgebrochene Verbindungen nicht als Traceback ins Journal schreibt."""

    daemon_threads = True

    def handle_error(self, request, client_address):
        fehler = sys.exc_info()[1]
        if isinstance(fehler, VERBINDUNG_WEG):
            log.debug("Verbindung von %s abgebrochen: %s", client_address, fehler)
            return
        log.exception("Fehler bei Anfrage von %s", client_address)


def zustand(a) -> dict:
    scores = list(getattr(a, "score_verlauf", []))
    return {
        "zustand": a.zustand,
        "pegel_db": round(float(getattr(a, "pegel_db", -90.0)), 1),
        "wake_score": round(float(max(scores)), 2) if scores else 0.0,   # numpy-Werte → normale Zahl
        "wake_schwelle": float(a.cfg["wakeword"]["schwelle"]),
        "spricht": bool(a.stimme.beschaeftigt()),
        "letzte_frage": getattr(a, "letzte_frage", ""),
        "letzte_antwort": getattr(a, "letzte_antwort", ""),
        "letzte_zeit": getattr(a, "letzte_zeit", 0.0),
        "name": a.cfg["assistent"]["name"],
    }


def steuerung_starten(assistent, port: int) -> RuhigerServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # nicht ins Log des Assistenten
            pass

        def _antwort(self, code: int, daten: dict):
            roh = json.dumps(daten, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def do_GET(self):
            if self.path == "/zustand":
                return self._antwort(200, zustand(assistent))
            self._antwort(404, {"fehler": "unbekannt"})

        def do_POST(self):
            laenge = min(int(self.headers.get("Content-Length") or 0), 10_000)
            try:
                daten = json.loads(self.rfile.read(laenge) or b"{}")
            except ValueError:
                return self._antwort(400, {"fehler": "kein JSON"})
            if self.path == "/sagen":
                text = str(daten.get("text", "")).strip()[:500]
                if not text:
                    return self._antwort(400, {"fehler": "text fehlt"})
                assistent.stimme.sagen(text)
                return self._antwort(200, {"ok": True})
            self._antwort(404, {"fehler": "unbekannt"})

    server = RuhigerServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="steuerung").start()
    log.info("Steuer-Schnittstelle auf 127.0.0.1:%d", port)
    return server
