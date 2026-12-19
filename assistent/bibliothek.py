"""Verzeichnis der Musik auf dem NAS: einlesen (Tags) und durchsuchen.

Die Dateien liegen in einem Ordner (Standard /mnt/musik, dort hängt musik_einhaengen.sh die Freigabe ein).
Beim Einlesen werden Künstler, Album, Titel und Nummer aus den Tags gelesen (tinytag, reines Python) und in
daten/musik.db (SQLite) abgelegt. Nur neue oder geänderte Dateien werden gelesen, deshalb ist ein erneutes
Einlesen schnell. Fehlen Tags, gilt die Ordnerstruktur Künstler/Album/Titel.
"""
from __future__ import annotations

import logging
import os
import random
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

log = logging.getLogger(__name__)

ENDUNGEN = {".mp3", ".ogg", ".oga", ".opus", ".flac", ".m4a", ".aac", ".wav", ".wma"}
LISTEN_ENDUNGEN = {".m3u", ".m3u8"}
STOPPWOERTER = {"von", "vom", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "album", "lied",
                "song", "songs", "lieder", "musik", "titel", "band", "gruppe", "playlist", "liste", "mit", "und",
                "bitte", "mal", "etwas", "was", "spiel", "spiele"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS titel (
    id INTEGER PRIMARY KEY,
    pfad TEXT UNIQUE NOT NULL,
    kuenstler TEXT NOT NULL DEFAULT '',
    album TEXT NOT NULL DEFAULT '',
    titel TEXT NOT NULL DEFAULT '',
    nummer INTEGER NOT NULL DEFAULT 0,
    cd INTEGER NOT NULL DEFAULT 0,
    dauer REAL NOT NULL DEFAULT 0,
    mtime REAL NOT NULL DEFAULT 0,
    groesse INTEGER NOT NULL DEFAULT 0,
    n_kuenstler TEXT NOT NULL DEFAULT '',
    n_album TEXT NOT NULL DEFAULT '',
    n_titel TEXT NOT NULL DEFAULT '',
    n_alles TEXT NOT NULL DEFAULT '',
    lauf INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS listen (
    pfad TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    n_name TEXT NOT NULL,
    lauf INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS info (schluessel TEXT PRIMARY KEY, wert TEXT);
"""


def normalisieren(text: str) -> str:
    """'Die Ärzte – Schrei nach Liebe!' → 'die aerzte schrei nach liebe' (für die Suche)."""
    t = str(text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("é", "e"), ("è", "e"), ("á", "a"),
                 ("à", "a"), ("ó", "o"), ("í", "i"), ("ñ", "n"), ("&", " und ")):
        t = t.replace(a, b)
    return " ".join(re.split(r"[^a-z0-9]+", t)).strip()


def _zahl(wert) -> int:
    m = re.match(r"\s*(\d+)", str(wert or ""))
    return int(m.group(1)) if m else 0


def tags_tinytag(pfad: str) -> dict:
    """Tags einer Datei; tinytag erst hier laden (spart RAM, solange nicht eingelesen wird)."""
    from tinytag import TinyTag

    t = TinyTag.get(pfad, duration=True, image=False)
    return {"kuenstler": t.albumartist or t.artist or "", "album": t.album or "", "titel": t.title or "",
            "nummer": _zahl(t.track), "cd": _zahl(t.disc), "dauer": float(t.duration or 0)}


# Version der Auswertung: ändert sie sich, liest der Pi die ganze Sammlung einmal neu ein (sonst nur Neues)
AUSWERTUNG_VERSION = 2

_TRENNER = re.compile(r"\s+[-–—]\s+")
_NUMMER = re.compile(r"^\s*(\d{1,3})(\s*[._-]\s*|\s+)(.+)$")


def kuenstler_und_titel(text: str) -> tuple[str, str] | None:
    """'Police - So Lonely' → ('Police', 'So Lonely'); ohne „ - “ (mit Leerzeichen drumherum) None."""
    teile = _TRENNER.split(str(text or "").strip(), maxsplit=1)
    if len(teile) == 2 and teile[0].strip() and teile[1].strip():
        return teile[0].strip(), teile[1].strip()
    return None


def _ohne_nummer(name: str) -> tuple[int, str]:
    """'01 Inside Out' → (1, 'Inside Out'); '2 Unlimited - No Limit' bleibt (eine Ziffer nur mit . _ - dahinter)."""
    m = _NUMMER.match(name)
    if m and (len(m.group(1)) >= 2 or m.group(2).strip()):
        return int(m.group(1)), m.group(3).strip()
    return 0, name.strip()


def _aus_pfad(rel: str) -> dict:
    """Ohne Tags: was der Pfad hergibt. „Künstler - Titel.mp3“ im Dateinamen geht vor der Ordnerstruktur
    Künstler/Album/01 Titel.mp3 – viele Sammlungen (z. B. aus dem Netz geladen) liegen so in einem Ordner."""
    teile = Path(rel).parts
    nummer, titel = _ohne_nummer(Path(rel).stem)
    kuenstler = teile[-3] if len(teile) >= 3 else ""
    kt = kuenstler_und_titel(titel)
    if kt:
        kuenstler, titel = kt
    return {"kuenstler": kuenstler, "album": teile[-2] if len(teile) >= 2 else "",
            "titel": titel, "nummer": nummer, "cd": 0, "dauer": 0.0}


class Bibliothek:
    def __init__(self, ordner: str | Path, db_pfad: str | Path,
                 tags_lesen: Callable[[str], dict] = tags_tinytag, zeit: Callable[[], float] = time.time):
        self.ordner = Path(ordner)
        self.db_pfad = Path(db_pfad)
        self._tags = tags_lesen
        self._zeit = zeit
        self._lock = threading.Lock()
        self._einlesen_lock = threading.Lock()
        self.status = {"laeuft": False, "gelesen": 0, "fehler": "", "neu": 0}
        self.db_pfad.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.db_pfad), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)

    # ------------------------------------------------------------ Einlesen

    def info(self) -> dict:
        with self._lock:
            n = self._db.execute("SELECT COUNT(*) FROM titel").fetchone()[0]
            listen = self._db.execute("SELECT COUNT(*) FROM listen").fetchone()[0]
            werte = dict(self._db.execute("SELECT schluessel, wert FROM info").fetchall())
        return {"titel": n, "listen": listen, "eingelesen_um": float(werte.get("eingelesen_um") or 0),
                "dauer_s": float(werte.get("dauer_s") or 0), **self.status}

    def veraltet(self) -> bool:
        """Mit einer älteren Auswertung eingelesen (z. B. vor „Künstler aus dem Dateinamen“)? Dann neu einlesen."""
        with self._lock:
            if not self._db.execute("SELECT 1 FROM titel LIMIT 1").fetchone():
                return False
            v = self._db.execute("SELECT wert FROM info WHERE schluessel = 'version'").fetchone()
        return (v[0] if v else None) != str(AUSWERTUNG_VERSION)

    def anzahl(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM titel").fetchone()[0]

    def im_hintergrund_einlesen(self) -> bool:
        """Startet das Einlesen in einem eigenen Thread; False, wenn es schon läuft."""
        if self.status["laeuft"]:
            return False
        threading.Thread(target=self.einlesen, name="musik-einlesen", daemon=True).start()
        return True

    def einlesen(self) -> dict:
        """Ordner durchgehen, neue/geänderte Dateien lesen, verschwundene entfernen."""
        if not self._einlesen_lock.acquire(blocking=False):
            return self.info()
        start = self._zeit()
        self.status = {"laeuft": True, "gelesen": 0, "fehler": "", "neu": 0}
        try:
            if not self.ordner.is_dir():
                raise FileNotFoundError(f"Ordner {self.ordner} nicht gefunden – ist die Freigabe eingehängt?")
            with self._lock:
                # fortlaufend statt Uhrzeit: zwei Läufe in derselben Sekunde müssen sich unterscheiden
                lauf = int(self._db.execute("SELECT COALESCE(MAX(lauf), 0) FROM titel").fetchone()[0]) + 1
                version = self._db.execute("SELECT wert FROM info WHERE schluessel = 'version'").fetchone()
                bekannt = {} if (version or [None])[0] != str(AUSWERTUNG_VERSION) else {
                           r["pfad"]: (r["mtime"], r["groesse"])
                           for r in self._db.execute("SELECT pfad, mtime, groesse FROM titel")}
            stapel: list[tuple] = []
            gesehen: list[str] = []
            listen: list[tuple] = []
            for rel, st in self._dateien():
                endung = Path(rel).suffix.lower()
                if endung in LISTEN_ENDUNGEN:
                    name = Path(rel).stem
                    listen.append((rel, name, normalisieren(name), lauf))
                    continue
                self.status["gelesen"] += 1
                if bekannt.get(rel) == (st.st_mtime, st.st_size):
                    gesehen.append(rel)
                else:
                    stapel.append(self._eintrag(rel, st, lauf))
                if len(stapel) >= 200:
                    self._schreiben(stapel)
                    self.status["neu"] += len(stapel)
                    stapel = []
                if len(gesehen) >= 2000:
                    self._markieren(gesehen, lauf)
                    gesehen = []
            self._schreiben(stapel)
            self.status["neu"] += len(stapel)
            self._markieren(gesehen, lauf)
            with self._lock, self._db:
                self._db.execute("DELETE FROM titel WHERE lauf != ?", (lauf,))
                self._db.execute("DELETE FROM listen")
                self._db.executemany("INSERT OR REPLACE INTO listen VALUES (?, ?, ?, ?)", listen)
                for k, v in (("eingelesen_um", self._zeit()), ("dauer_s", round(self._zeit() - start, 1)),
                             ("version", AUSWERTUNG_VERSION)):
                    self._db.execute("INSERT OR REPLACE INTO info VALUES (?, ?)", (k, str(v)))
            log.info("Musik eingelesen: %d Titel (%d neu/geändert), %d Listen in %.0f s", self.anzahl(),
                     self.status["neu"], len(listen), self._zeit() - start)
        except Exception as e:  # noqa: BLE001
            log.warning("Musik einlesen fehlgeschlagen: %s", e)
            self.status["fehler"] = str(e)
        finally:
            self.status["laeuft"] = False
            self._einlesen_lock.release()
        return self.info()

    def _dateien(self) -> Iterable[tuple[str, os.stat_result]]:
        for wurzel, ordner, dateien in os.walk(self.ordner):
            ordner[:] = sorted(o for o in ordner if not o.startswith((".", "@", "#")))   # @eaDir, #recycle
            for name in sorted(dateien):
                if name.startswith(".") or Path(name).suffix.lower() not in ENDUNGEN | LISTEN_ENDUNGEN:
                    continue
                voll = os.path.join(wurzel, name)
                try:
                    st = os.stat(voll)
                except OSError:
                    continue
                yield Path(os.path.relpath(voll, self.ordner)).as_posix(), st

    def _eintrag(self, rel: str, st, lauf: int) -> tuple:
        daten = _aus_pfad(rel)
        try:
            tags = self._tags(str(self.ordner / rel))
            daten.update({k: v for k, v in tags.items() if v})
            # Titel-Tag „Police - So Lonely“ ohne Künstler-Tag: den Künstler daraus nehmen
            kt = None if tags.get("kuenstler") else kuenstler_und_titel(daten["titel"])
            if kt:
                daten["kuenstler"], daten["titel"] = kt
        except Exception as e:  # noqa: BLE001 – kaputte Datei: nur der Pfad zählt
            log.debug("Tags von %s nicht lesbar: %s", rel, e)
        alles = normalisieren(" ".join([daten["kuenstler"], daten["album"], daten["titel"], rel]))
        return (rel, daten["kuenstler"], daten["album"], daten["titel"], daten["nummer"], daten["cd"],
                daten["dauer"], st.st_mtime, st.st_size, normalisieren(daten["kuenstler"]),
                normalisieren(daten["album"]), normalisieren(daten["titel"]), alles, lauf)

    def _schreiben(self, stapel: list[tuple]):
        if not stapel:
            return
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO titel (pfad, kuenstler, album, titel, nummer, cd, dauer, mtime, groesse, n_kuenstler, "
                "n_album, n_titel, n_alles, lauf) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(pfad) DO UPDATE SET kuenstler=excluded.kuenstler, album=excluded.album, "
                "titel=excluded.titel, nummer=excluded.nummer, cd=excluded.cd, dauer=excluded.dauer, "
                "mtime=excluded.mtime, groesse=excluded.groesse, n_kuenstler=excluded.n_kuenstler, "
                "n_album=excluded.n_album, n_titel=excluded.n_titel, n_alles=excluded.n_alles, lauf=excluded.lauf",
                stapel)

    def _markieren(self, pfade: list[str], lauf: int):
        if not pfade:
            return
        with self._lock, self._db:
            self._db.executemany("UPDATE titel SET lauf = ? WHERE pfad = ?", [(lauf, p) for p in pfade])

    # ------------------------------------------------------------ Suchen

    @staticmethod
    def _als_dict(r) -> dict:
        return {"pfad": r["pfad"], "kuenstler": r["kuenstler"], "album": r["album"], "titel": r["titel"],
                "nummer": r["nummer"], "cd": r["cd"], "dauer": r["dauer"]}

    def _treffer(self, woerter: list[str], limit: int = 5000) -> list:
        if not woerter:
            return []
        bedingung = " AND ".join("(' ' || n_alles || ' ') LIKE ?" for _ in woerter)
        # ganze Wortanfänge: 'ich' findet nicht 'nicht'
        werte = [f"% {w}%" for w in woerter]
        with self._lock:
            return self._db.execute(f"SELECT * FROM titel WHERE {bedingung} LIMIT ?", (*werte, limit)).fetchall()

    def suchen(self, suche: str, art: str = "auto", max_titel: int = 500,
               mischen: bool = False, zufall: random.Random | None = None) -> dict:
        """Findet, was zu „suche“ passt, und liefert eine Abspielliste.

        art: auto | titel | album | kuenstler | liste | alles.
        Ergebnis: {"art": …, "name": „Album X von Y“, "titel": [Einträge in Abspielreihenfolge]} oder {"titel": []}.
        """
        zufall = zufall or random.Random()
        art = (art or "auto").lower()
        if art == "alles" or (not normalisieren(suche) and art in ("auto", "alles")):
            with self._lock:
                zeilen = self._db.execute("SELECT * FROM titel ORDER BY RANDOM() LIMIT ?", (max_titel,)).fetchall()
            return {"art": "alles", "name": "alles", "titel": [self._als_dict(r) for r in zeilen]}
        if art == "liste":
            return self._liste(suche, max_titel)

        q = normalisieren(suche)
        woerter = q.split()
        zeilen = self._treffer(woerter)
        if not zeilen:
            ohne = [w for w in woerter if w not in STOPPWOERTER]
            if not ohne and art == "auto":            # „spiel Musik“, „spiel mal was“: Zufall aus allem
                return self.suchen("", "alles", max_titel, mischen, zufall)
            if ohne and ohne != woerter:
                q, woerter, zeilen = " ".join(ohne), ohne, self._treffer(ohne)
        if not zeilen and art in ("auto",):
            liste = self._liste(suche, max_titel)
            if liste["titel"]:
                return liste
        if not zeilen:
            return {"art": art, "name": suche, "titel": []}

        def in_feld(r, feld: str) -> bool:
            f = f" {r[feld]} "
            return all(f" {w}" in f for w in woerter)

        if art == "auto":
            art = self._art_raten(zeilen, q, in_feld)

        if art == "kuenstler":
            treffer = [r for r in zeilen if in_feld(r, "n_kuenstler")] or zeilen
            name = self._haeufigster(treffer, "kuenstler")
            treffer = [r for r in treffer if r["kuenstler"] == name] or treffer
            liste = [self._als_dict(r) for r in treffer]
            zufall.shuffle(liste)          # ein Künstler: bunt gemischt statt Album für Album
            return {"art": "kuenstler", "name": name or suche, "titel": liste[:max_titel]}
        if art == "album":
            treffer = [r for r in zeilen if in_feld(r, "n_album")]
            if not treffer:   # „Album X von Y“: Teile im Künstler zulassen, aber das Album muss etwas treffen
                treffer = [r for r in zeilen if any(f" {w}" in f" {r['n_album']} " for w in woerter)] or zeilen
            album = self._bestes(treffer, "n_album", q, "album")
            treffer = [r for r in treffer if r["album"] == album] if album else treffer
            treffer.sort(key=lambda r: (r["cd"], r["nummer"], r["pfad"]))
            liste = [self._als_dict(r) for r in treffer]
            if mischen:
                zufall.shuffle(liste)
            kuenstler = self._haeufigster(treffer, "kuenstler")
            return {"art": "album", "name": f"{album} von {kuenstler}" if kuenstler else album,
                    "titel": liste[:max_titel]}
        if art == "titel":
            treffer = [r for r in zeilen if in_feld(r, "n_titel")] or zeilen
            bester = min(treffer, key=lambda r: (r["n_titel"] != q, len(r["n_titel"]), r["pfad"]))
            erster = self._als_dict(bester)
            # danach nicht Stille, sondern mehr vom selben Künstler
            weitere = []
            if bester["kuenstler"]:
                with self._lock:
                    weitere = self._db.execute("SELECT * FROM titel WHERE kuenstler = ? AND pfad != ? "
                                               "ORDER BY RANDOM() LIMIT ?",
                                               (bester["kuenstler"], bester["pfad"], max_titel - 1)).fetchall()
            name = f"{bester['titel']} von {bester['kuenstler']}" if bester["kuenstler"] else bester["titel"]
            return {"art": "titel", "name": name, "titel": [erster] + [self._als_dict(r) for r in weitere]}
        # Ordner, Genre, Teile des Pfads: alles, was passt, in Ordnerreihenfolge
        treffer = sorted(zeilen, key=lambda r: r["pfad"])
        liste = [self._als_dict(r) for r in treffer]
        if mischen:
            zufall.shuffle(liste)
        return {"art": "ordner", "name": suche, "titel": liste[:max_titel]}

    @staticmethod
    def _haeufigster(zeilen, feld: str) -> str:
        zaehler: dict[str, int] = {}
        for r in zeilen:
            if r[feld]:
                zaehler[r[feld]] = zaehler.get(r[feld], 0) + 1
        return max(zaehler, key=lambda k: (zaehler[k], -len(k))) if zaehler else ""

    @staticmethod
    def _bestes(zeilen, n_feld: str, q: str, feld: str) -> str:
        """Genauer Treffer vor Teiltreffer, dann der kürzeste Name (‚Best of‘ verliert gegen das Original)."""
        kandidaten = {r[feld]: r[n_feld] for r in zeilen if r[feld]}
        if not kandidaten:
            return ""
        return min(kandidaten, key=lambda k: (kandidaten[k] != q, len(kandidaten[k]), k))

    @staticmethod
    def _art_raten(zeilen, q: str, in_feld) -> str:
        for feld, art in (("n_kuenstler", "kuenstler"), ("n_album", "album"), ("n_titel", "titel")):
            if any(r[feld] == q for r in zeilen):
                return art
        for feld, art in (("n_kuenstler", "kuenstler"), ("n_album", "album"), ("n_titel", "titel")):
            if any(in_feld(r, feld) for r in zeilen):
                return art
        return "ordner"

    def _liste(self, suche: str, max_titel: int) -> dict:
        """Eine .m3u-Datei aus der Freigabe abspielen (Pfade darin relativ zur Liste oder absolut)."""
        woerter = normalisieren(suche).split()
        with self._lock:
            listen = self._db.execute("SELECT * FROM listen").fetchall()
        passend = [r for r in listen if all(f" {w}" in f" {r['n_name']} " for w in woerter)]
        if not passend:
            return {"art": "liste", "name": suche, "titel": []}
        beste = min(passend, key=lambda r: (r["n_name"] != " ".join(woerter), len(r["n_name"])))
        titel = []
        try:
            text = (self.ordner / beste["pfad"]).read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            log.warning("Liste %s nicht lesbar: %s", beste["pfad"], e)
            return {"art": "liste", "name": beste["name"], "titel": []}
        basis = Path(beste["pfad"]).parent
        for zeile in text.splitlines():
            zeile = zeile.strip().replace("\\", "/")
            if not zeile or zeile.startswith("#"):
                continue
            rel = os.path.normpath((basis / zeile).as_posix()).replace("\\", "/")
            with self._lock:
                r = self._db.execute("SELECT * FROM titel WHERE pfad = ?", (rel,)).fetchone()
                if r is None:   # absolute Pfade aus einem anderen Rechner: am Dateinamen erkennen
                    r = self._db.execute("SELECT * FROM titel WHERE pfad LIKE ? LIMIT 1",
                                         ("%/" + Path(zeile).name,)).fetchone()
            if r is not None:
                titel.append(self._als_dict(r))
            if len(titel) >= max_titel:
                break
        return {"art": "liste", "name": beste["name"], "titel": titel}

    def nach_pfaden(self, pfade: list[str]) -> list[dict]:
        """Titel zu Pfaden (in dieser Reihenfolge); Unbekanntes fällt weg – die App kann nur Gefundenes spielen."""
        aus = []
        with self._lock:
            for p in pfade:
                r = self._db.execute("SELECT * FROM titel WHERE pfad = ?", (str(p),)).fetchone()
                if r is not None:
                    aus.append(self._als_dict(r))
        return aus

    def genau(self, album: str = "", kuenstler: str = "", zufall: random.Random | None = None,
              max_titel: int = 500) -> dict:
        """Ein Album (in Reihenfolge) bzw. alle Titel eines Künstlers (gemischt) – genau so, wie die Suche sie zeigte."""
        if album:
            sql, werte = "SELECT * FROM titel WHERE album = ?", [album]
            if kuenstler:
                sql, werte = sql + " AND kuenstler = ?", werte + [kuenstler]
            with self._lock:
                zeilen = self._db.execute(sql + " ORDER BY cd, nummer, pfad LIMIT ?", (*werte, max_titel)).fetchall()
            name = f"{album} von {kuenstler}" if kuenstler else album
            return {"name": name, "titel": [self._als_dict(r) for r in zeilen]}
        with self._lock:
            zeilen = self._db.execute("SELECT * FROM titel WHERE kuenstler = ? LIMIT ?",
                                      (kuenstler, max_titel)).fetchall()
        liste = [self._als_dict(r) for r in zeilen]
        (zufall or random.Random()).shuffle(liste)
        return {"name": kuenstler, "titel": liste}

    def liste_genau(self, name: str, max_titel: int = 500) -> dict:
        with self._lock:
            r = self._db.execute("SELECT n_name FROM listen WHERE name = ?", (name,)).fetchone()
        return self._liste(name, max_titel) if r is not None else {"name": name, "titel": []}

    def durchsuchen(self, suche: str, limit: int = 30) -> dict:
        """Für die App: passende Künstler, Alben und Titel (zum Antippen)."""
        woerter = normalisieren(suche).split()
        zeilen = self._treffer(woerter, limit=3000)
        kuenstler: dict[str, int] = {}
        alben: dict[tuple, int] = {}
        for r in zeilen:
            if r["kuenstler"] and all(f" {w}" in f" {r['n_kuenstler']} " for w in woerter):
                kuenstler[r["kuenstler"]] = kuenstler.get(r["kuenstler"], 0) + 1
            if r["album"] and all(f" {w}" in f" {r['n_album']} {r['n_kuenstler']} " for w in woerter):
                schluessel = (r["album"], r["kuenstler"])
                alben[schluessel] = alben.get(schluessel, 0) + 1
        titel = sorted(zeilen, key=lambda r: (r["kuenstler"], r["album"], r["cd"], r["nummer"]))[:limit]
        with self._lock:
            listen = [r["name"] for r in self._db.execute("SELECT name, n_name FROM listen ORDER BY name")
                      if all(f" {w}" in f" {r['n_name']} " for w in woerter)][:limit]
        return {
            "kuenstler": [{"name": k, "titel": n} for k, n in sorted(kuenstler.items())][:limit],
            "alben": [{"name": a, "kuenstler": k, "titel": n} for (a, k), n in sorted(alben.items())][:limit],
            "titel": [self._als_dict(r) for r in titel],
            "listen": listen,
        }

    def schliessen(self):
        with self._lock:
            self._db.close()
