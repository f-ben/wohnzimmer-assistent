"""Hilfen für ein nachvollziehbares Log: wohin geht eine Anfrage (Rechner und IP), was hat sich an den
Einstellungen geändert. Nur Standardbibliothek – auch das Webinterface nutzt das."""
from __future__ import annotations

import ipaddress
import socket
import threading
from urllib.parse import urlparse

_cache: dict[str, str] = {}
_lock = threading.Lock()


def _ip(host: str, aufloesen) -> str:
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    with _lock:
        if host in _cache:
            return _cache[host]
    try:
        ip = aufloesen(host, None, proto=socket.IPPROTO_TCP)[0][4][0]
    except (OSError, IndexError, UnicodeError):
        return "nicht auflösbar"   # nicht merken: beim nächsten Mal ist das Netz vielleicht da
    with _lock:
        _cache[host] = ip
    return ip


def ziel(url: str, aufloesen=socket.getaddrinfo) -> str:
    """http://sprachserver:8091/v1/audio/speech → "sprachserver:8091 (192.168.100.30)"."""
    teile = urlparse(str(url or ""))
    host = teile.hostname or ""
    if not host:
        return str(url or "–")
    port = teile.port or (443 if teile.scheme == "https" else 80)
    ip = _ip(host, aufloesen)
    anzeige = f"[{host}]" if ":" in host else host
    return f"{anzeige}:{port}" if ip == host else f"{anzeige}:{port} ({ip})"


def _flach(d, praefix: str = "") -> dict[str, object]:
    aus: dict[str, object] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            name = f"{praefix}.{k}" if praefix else str(k)
            if isinstance(v, dict) and v:
                aus.update(_flach(v, name))
            else:
                aus[name] = v
    return aus


def _wert(v) -> str:
    if v is None:
        return "–"
    text = str(v).replace("\n", " ")
    return text if len(text) <= 80 else text[:77] + "…"


def unterschiede(alt: dict | None, neu: dict | None) -> list[str]:
    """Geänderte Einstellungen als "abschnitt.schluessel: alt → neu" (neue und entfernte eingeschlossen)."""
    a, n = _flach(alt or {}), _flach(neu or {})
    zeilen = []
    for k in sorted(set(a) | set(n)):
        if k not in n:
            zeilen.append(f"{k}: {_wert(a[k])} → (entfernt)")
        elif k not in a:
            zeilen.append(f"{k}: (neu) {_wert(n[k])}")
        elif a[k] != n[k]:
            zeilen.append(f"{k}: {_wert(a[k])} → {_wert(n[k])}")
    return zeilen
