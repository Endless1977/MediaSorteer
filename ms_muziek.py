# -*- coding: utf-8 -*-
"""MediaSorteer — muziekherkenning (AcoustID/MusicBrainz), tags, albumhoezen, controle."""
import io
import os
import re
import urllib.error
import json
import time
import gzip
import base64
import shutil
import zipfile
import threading
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import mutagen
    from mutagen.id3 import ID3, APIC, ID3NoHeaderError
    from mutagen.flac import FLAC, Picture
    from mutagen.mp4 import MP4, MP4Cover
except ImportError:  # pragma: no cover
    mutagen = None
try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

USER_AGENT = "MediaSorteer/2.0 ( https://github.com/Endless1977 )"
ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"
MB = "https://musicbrainz.org/ws/2"
FPCALC_WIN_URL = ("https://github.com/acoustid/chromaprint/releases/download/v1.6.1/"
                  "chromaprint-fpcalc-1.6.1-windows-x86_64.zip")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

TAG_KEYS = {"artist": "artist", "title": "title", "album": "album", "albumartist": "albumartist",
            "track": "tracknumber", "disc": "discnumber", "year": "date",
            "mbid": "musicbrainz_trackid", "rel_id": "musicbrainz_albumid"}


# ─────────────────────────────── netwerk ────────────────────────────────────
_locks = {"acoustid": threading.Lock(), "mb": threading.Lock()}
_last = {"acoustid": 0.0, "mb": 0.0}
_gap = {"acoustid": 0.35, "mb": 1.1}   # AcoustID max 3/s, MusicBrainz max 1/s


def _throttle(svc):
    with _locks[svc]:
        wait = _last[svc] + _gap[svc] - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[svc] = time.time()


def http(url, data=None, timeout=25):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
                                                          "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw


def http_json(url, data=None):
    return json.loads(http(url, data).decode("utf-8"))


def download(url, dst):
    raw = http(url, timeout=40)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(raw)
    return dst


# ─────────────────────────────── fpcalc ─────────────────────────────────────
def find_fpcalc(app_dir, script_dir=None):
    exe = "fpcalc.exe" if os.name == "nt" else "fpcalc"
    for p in (shutil.which("fpcalc"), Path(app_dir) / "bin" / exe, script_dir and Path(script_dir) / exe):
        if p and os.path.isfile(p):
            return str(p)
    return None


def download_fpcalc(app_dir):
    """Haalt fpcalc.exe (Chromaprint) op voor Windows. Geeft pad terug."""
    if os.name != "nt":
        raise RuntimeError("Installeer fpcalc via je pakketbeheerder (bijv. 'libchromaprint-tools' of 'chromaprint').")
    raw = http(FPCALC_WIN_URL, timeout=120)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith("fpcalc.exe"))
        dst = Path(app_dir) / "bin" / "fpcalc.exe"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(z.read(name))
    return str(dst)


def fingerprint(fpcalc, path):
    r = subprocess.run([fpcalc, "-json", "-length", "120", path], capture_output=True, timeout=90,
                       creationflags=NO_WINDOW)
    d = json.loads(r.stdout or b"{}")
    if not d.get("fingerprint"):
        raise RuntimeError((r.stderr or b"geen vingerafdruk").decode(errors="ignore").strip()[:150])
    return float(d.get("duration", 0)), d["fingerprint"]


# ─────────────────────────────── AcoustID ───────────────────────────────────
def acoustid_lookup(key, duration, fp):
    _throttle("acoustid")
    data = urllib.parse.urlencode({"client": key, "duration": int(round(duration)), "fingerprint": fp,
                                   "meta": "recordings releasegroups releases tracks", "format": "json"}).encode()
    js = http_json(ACOUSTID_URL, data)
    if js.get("status") != "ok":
        raise RuntimeError(js.get("error", {}).get("message", "AcoustID-fout"))
    return js


def _artists(lst):
    out = ""
    for a in lst or []:
        out += a.get("name", "") + a.get("joinphrase", " & " if a is not lst[-1] else "")
    return out.strip(" &")


def parse_acoustid(js, duration=0.0):
    """Kiest de meest waarschijnlijke opname + uitgave. Geeft dict of None."""
    results = sorted(js.get("results", []), key=lambda r: r.get("score", 0), reverse=True)
    if not results or results[0].get("score", 0) < 0.5:
        return None
    top = results[0]["score"]
    best, best_key = None, None
    for res in results:
        if res.get("score", 0) < top - 0.05:
            break
        for rec in res.get("recordings", []) or []:
            if not rec.get("title"):
                continue
            if duration and rec.get("duration") and abs(rec["duration"] - duration) > 15:
                continue
            base = {"title": rec["title"], "artist": _artists(rec.get("artists")), "mbid": rec.get("id", ""),
                    "score": round(res["score"], 3)}
            rgs = rec.get("releasegroups") or [None]
            for rg in rgs:
                rels = (rg or {}).get("releases") or [None]
                for rel in rels:
                    c = dict(base)
                    pref = 0
                    if rg:
                        c.update(rg_id=rg.get("id", ""), album=rg.get("title", ""),
                                 albumartist=_artists(rg.get("artists")) or c["artist"])
                        t = rg.get("type", "")
                        pref = {"Album": 4, "EP": 2, "Single": 1}.get(t, 0)
                        if rg.get("secondarytypes"):
                            pref -= 3          # compilatie/live/soundtrack lager
                    year = 9999
                    if rel:
                        c["rel_id"] = rel.get("id", "")
                        c["album"] = rel.get("title", c.get("album", ""))
                        y = (rel.get("date") or {}).get("year")
                        if y:
                            year = int(y)
                            c["year"] = str(y)
                        for med in rel.get("mediums", []) or []:
                            for tr in med.get("tracks", []) or []:
                                c["track"] = int(tr.get("position", 0) or 0)
                                c["disc"] = int(med.get("position", 1) or 1)
                                c["tracktotal"] = int(med.get("track_count", 0) or 0)
                                break
                        if rel.get("country") in ("NL", "XE", "XW"):
                            pref += 0.5
                    key = (pref, "track" in c, -year)
                    if best_key is None or key > best_key:
                        best, best_key = c, key
    return best


# ─────────────────────────────── MusicBrainz ────────────────────────────────
INC = "recordings+artist-credits+release-groups+media"


def mb_get(path):
    _throttle("mb")
    sep = "&" if "?" in path else "?"
    return http_json(f"{MB}/{path}{sep}fmt=json")


def mb_release(rel_id):
    return mb_get(f"release/{rel_id}?inc={INC}")


def mb_discid(discid, toc=None):
    q = f"discid/{discid}?inc={INC}"
    if toc:
        q += "&toc=" + urllib.parse.quote(toc)
    try:
        js = mb_get(q)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    return js.get("releases", [])


def mb_barcode(ean):
    ean = re.sub(r"\D", "", ean)
    js = mb_get(f"release/?query=barcode:{ean}&limit=15")
    return js.get("releases", [])


def _credit(ac):
    return "".join(a.get("name", a.get("artist", {}).get("name", "")) + a.get("joinphrase", "") for a in ac or []).strip()


def release_info(rel):
    """Vereenvoudigt een MusicBrainz-release (met inc=recordings) tot een dict."""
    rg = rel.get("release-group") or {}
    date = rel.get("date") or rg.get("first-release-date") or ""
    discs = []
    for m in rel.get("media", []) or []:
        tracks = []
        for t in m.get("tracks", []) or []:
            rec = t.get("recording") or {}
            tracks.append({"position": int(t.get("position") or t.get("number") or 0),
                           "title": t.get("title") or rec.get("title", ""),
                           "artist": _credit(t.get("artist-credit") or rec.get("artist-credit")),
                           "length": (t.get("length") or rec.get("length") or 0) / 1000,
                           "mbid": rec.get("id", "")})
        discs.append({"position": int(m.get("position") or 1), "format": m.get("format", ""),
                      "tracks": tracks, "discids": [d.get("id") for d in m.get("discs", []) or []]})
    return {"rel_id": rel.get("id", ""), "rg_id": rg.get("id", ""), "album": rel.get("title", ""),
            "albumartist": _credit(rel.get("artist-credit")), "year": date[:4],
            "barcode": rel.get("barcode") or "", "country": rel.get("country") or "", "discs": discs,
            "disc_count": len(discs)}


def cover_urls(rel_id="", rg_id=""):
    u = []
    if rel_id:
        u.append(f"https://coverartarchive.org/release/{rel_id}/front-500")
    if rg_id:
        u.append(f"https://coverartarchive.org/release-group/{rg_id}/front-500")
    return u


def fetch_cover(urls, dst):
    last = None
    for u in urls:
        try:
            return download(u, dst)
        except Exception as e:
            last = e
    raise RuntimeError(f"Geen hoes gevonden ({last})")


# ─────────────────────────────── tags ───────────────────────────────────────
PLACEHOLDER_RE = re.compile(r"^\s*(unknown( artist| album| title)?|onbekend(e)?( artiest| album| nummer)?|"
                            r"(audio ?)?track ?\d*|nummer ?\d*|titel ?\d*|untitled|naamloos|no ?name|"
                            r"artist|title|album|-+|\?+|n/?a|\d+)\s*$", re.I)


def is_placeholder(v):
    return not str(v or "").strip() or bool(PLACEHOLDER_RE.match(str(v)))


def _save(f, path):
    """MP3: ID3v2.3 + ID3v1 (leesbaar voor Windows Verkenner, auto's en oude mp3-spelers)."""
    if path.lower().endswith(".mp3"):
        try:
            f.tags.update_to_v23()
        except Exception:
            pass
        f.save(v1=2, v2_version=3)
    else:
        f.save()


def write_tags(path, values):
    """values: tag-sleutel → tekst ('' = veld wissen). Geeft oude waarden terug (None = bestond niet)."""
    f = mutagen.File(path, easy=True)
    if f is None:
        raise RuntimeError("Formaat niet ondersteund voor tags")
    if f.tags is None:
        f.add_tags()
    old, failed = {}, []
    for k, v in values.items():
        try:
            old[k] = list(f[k]) if k in f else None
            if v in ("", None):
                if k in f:
                    del f[k]
            else:
                f[k] = [str(v)]
        except Exception:
            old.pop(k, None)     # sleutel niet ondersteund in dit formaat
            failed.append(k)
    _save(f, path)
    # controle: echt opgeslagen?
    chk = mutagen.File(path, easy=True)
    wrong = [k for k, v in values.items() if k not in failed and v not in ("", None)
             and str((chk.get(k) or [""])[0]) != str(v)]
    if wrong:
        raise RuntimeError("tags niet goed opgeslagen: " + ", ".join(wrong))
    return old


def restore_tags(path, old):
    f = mutagen.File(path, easy=True)
    if f is None:
        return
    if f.tags is None:
        f.add_tags()
    for k, v in old.items():
        try:
            if v is None:
                if k in f:
                    del f[k]
            else:
                f[k] = v
        except Exception:
            pass
    _save(f, path)


def get_art(path):
    """Eerste ingesloten afbeelding als (bytes, mime) of None."""
    try:
        f = mutagen.File(path)
    except Exception:
        return None
    if f is None:
        return None
    if getattr(f, "pictures", None):
        return f.pictures[0].data, f.pictures[0].mime
    t = f.tags
    if t is None:
        return None
    try:
        if hasattr(t, "getall") and t.getall("APIC"):
            a = t.getall("APIC")[0]
            return a.data, a.mime
    except Exception:
        pass
    if "covr" in t and t["covr"]:
        return bytes(t["covr"][0]), "image/jpeg"
    if "metadata_block_picture" in t:
        p = Picture(base64.b64decode(t["metadata_block_picture"][0]))
        return p.data, p.mime
    return None


# ─────────────────────────────── albumhoezen ────────────────────────────────
def has_embedded_art(path):
    try:
        f = mutagen.File(path)
    except Exception:
        return False
    if f is None or f.tags is None:
        return bool(getattr(f, "pictures", None))
    if getattr(f, "pictures", None):
        return True
    t = f.tags
    try:
        if hasattr(t, "getall") and t.getall("APIC"):
            return True
    except Exception:
        pass
    return any(k in t for k in ("covr", "metadata_block_picture", "WM/Picture"))


def _art_bytes(img_path, maxpx=1000):
    data = open(img_path, "rb").read()
    mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    if Image is not None and (len(data) > 900_000 or mime != "image/jpeg"):
        with Image.open(io.BytesIO(data)) as im:
            im = im.convert("RGB")
            im.thumbnail((maxpx, maxpx))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=90)
            data, mime = b.getvalue(), "image/jpeg"
    return data, mime


def embed_art(path, img_path):
    data, mime = _art_bytes(img_path)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".mp3":
        try:
            t = ID3(path)
        except ID3NoHeaderError:
            t = ID3()
        t.delall("APIC")
        t.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))
        t.update_to_v23()
        t.save(path, v2_version=3)
    elif ext == ".flac":
        f = FLAC(path)
        p = Picture()
        p.type, p.mime, p.desc, p.data = 3, mime, "Cover", data
        f.clear_pictures()
        f.add_picture(p)
        f.save()
    elif ext in (".m4a", ".mp4", ".aac", ".alac"):
        f = MP4(path)
        f["covr"] = [MP4Cover(data, imageformat=MP4Cover.FORMAT_JPEG)]
        f.save()
    elif ext in (".ogg", ".opus"):
        f = mutagen.File(path)
        p = Picture()
        p.type, p.mime, p.desc, p.data = 3, mime, "Cover", data
        f["metadata_block_picture"] = [base64.b64encode(p.write()).decode("ascii")]
        f.save()
    else:
        raise RuntimeError(f"Hoes insluiten niet ondersteund voor {ext}")


def remove_art(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".mp3":
        t = ID3(path)
        t.delall("APIC")
        t.update_to_v23()
        t.save(path, v2_version=3)
    elif ext == ".flac":
        f = FLAC(path)
        f.clear_pictures()
        f.save()
    elif ext in (".m4a", ".mp4", ".aac", ".alac"):
        f = MP4(path)
        f.pop("covr", None)
        f.save()
    elif ext in (".ogg", ".opus"):
        f = mutagen.File(path)
        f.pop("metadata_block_picture", None)
        f.save()


# ─────────────────────────────── controle ───────────────────────────────────
def check_audio(ffmpeg, path, timeout=180):
    """Volledige decodeertest. Geeft '' of foutomschrijving."""
    r = subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", path, "-f", "null", "-"],
                       capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    err = (r.stderr or b"").decode(errors="ignore").strip()
    if r.returncode != 0 or err:
        return (err.splitlines() or ["decodeerfout"])[-1][:160]
    return ""
