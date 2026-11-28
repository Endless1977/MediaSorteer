# -*- coding: utf-8 -*-
"""MediaSorteer — muziek naar SD-kaart: projecten, ruimte, wissen + schrijven, integriteitscontrole."""
import os
import re
import json
import time
import shutil
import string
import hashlib
import datetime
import subprocess

MANIFEST = ".mediasorteer_manifest.json"
AUDIO_EXT = {".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aiff", ".aif", ".ape", ".wv"}
COVER_NAMES = ("folder.jpg", "cover.jpg", "front.jpg", "folder.png", "cover.png", "albumart.jpg")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
FORMATS = {"orig": ("Origineel kopiëren (FLAC blijft FLAC)", 0),
           "mp3_320": ("Alles wat geen MP3 is → MP3 320 kbps", 320),
           "mp3_192": ("Alles → MP3 192 kbps (meer muziek op de kaart)", 192)}


# ─────────────────────────────── kaart vinden ───────────────────────────────
def removable_drives():
    """[(root, label, filesystem)] van verwisselbare schijven (SD-kaarten, USB-sticks)."""
    out = []
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        for c in string.ascii_uppercase:
            root = f"{c}:\\"
            if k32.GetDriveTypeW(root) != 2:
                continue
            name, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
            ok = k32.GetVolumeInformationW(root, name, 261, None, None, None, fs, 261)
            if ok:                                  # geen kaart in de lezer → GetVolumeInformation faalt
                out.append((root, name.value or "SD-kaart", fs.value))
    else:
        user = os.environ.get("USER", "")
        for base in (f"/media/{user}", f"/run/media/{user}", "/Volumes", "/media"):
            if os.path.isdir(base):
                for d in sorted(os.listdir(base)):
                    p = os.path.join(base, d)
                    if os.path.ismount(p) and p not in [o[0] for o in out]:
                        out.append((p, d, ""))
    return out


def usage_in(folder):
    n = size = 0
    for dp, _, fns in os.walk(folder):
        for f in fns:
            if os.path.splitext(f)[1].lower() in AUDIO_EXT:
                try:
                    size += os.path.getsize(os.path.join(dp, f))
                    n += 1
                except OSError:
                    pass
    return n, size


def card_info(root, sub):
    du = shutil.disk_usage(root)
    n, music = usage_in(os.path.join(root, sub)) if os.path.isdir(os.path.join(root, sub)) else (0, 0)
    return {"total": du.total, "used": du.used, "free": du.free, "music": music, "music_files": n,
            "other": du.used - music}


# ─────────────────────────────── projecten ──────────────────────────────────
def project_dir(app_dir):
    d = os.path.join(app_dir, "sd_projecten")
    os.makedirs(d, exist_ok=True)
    return d


def list_projects(app_dir):
    d = project_dir(app_dir)
    return sorted(os.path.splitext(f)[0] for f in os.listdir(d) if f.endswith(".json"))


def load_project(app_dir, name):
    try:
        with open(os.path.join(project_dir(app_dir), f"{name}.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"name": name, "entries": [], "options": {}}


def save_project(app_dir, proj):
    proj["saved"] = datetime.datetime.now().isoformat(timespec="seconds")
    p = os.path.join(project_dir(app_dir), f"{proj['name']}.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(proj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def needs_convert(e, fmt):
    kbps = FORMATS.get(fmt, ("", 0))[1]
    if not kbps:
        return False
    if e["ext"] != ".mp3":
        return True
    return fmt == "mp3_192" and (e.get("bitrate") or 0) > 200


def est_size(e, fmt):
    if needs_convert(e, fmt):
        return int((e.get("duration") or 240) * FORMATS[fmt][1] * 1000 / 8 * 1.01) + 60_000
    return int(e.get("size") or 0)


# ─────────────────────────────── hashing ────────────────────────────────────
def sha1_file(path, bufsize=1 << 20):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(bufsize), b""):
            h.update(b)
    return h.hexdigest()


def find_cover(src_dir):
    try:
        names = {n.lower(): n for n in os.listdir(src_dir)}
    except OSError:
        return None
    for c in COVER_NAMES:
        if c in names:
            return os.path.join(src_dir, names[c])
    return None


# ─────────────────────────────── schrijven ──────────────────────────────────
def write_card(plan, root, sub, ffmpeg, tmp_dir, progress=lambda *a: None, cancelled=lambda: False,
               wipe=True, playlist_name=None):
    """plan: [{"src","rel","convert":kbps|0,"cover":pad|None}]. Wist root/sub en schrijft opnieuw.
    Geeft rapport-dict."""
    target = os.path.join(root, sub)
    rep = {"written": 0, "bytes": 0, "errors": [], "verified": 0, "bad": []}
    # 1 · kaart schrijfbaar en leesbaar?
    progress(0, 1, "Kaart testen…")
    test = os.path.join(root, ".mediasorteer_test.bin")
    blob = os.urandom(256 * 1024)
    try:
        with open(test, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        with open(test, "rb") as f:
            if f.read() != blob:
                raise OSError("teruggelezen gegevens kloppen niet")
        os.remove(test)
    except OSError as e:
        raise RuntimeError(f"De kaart is niet goed beschrijfbaar ({e}). Staat het schrijfbeveiligingsschuifje aan?")
    # 2 · ruimte
    need = sum(p["est"] for p in plan)
    info = card_info(root, sub)
    avail = info["free"] + (info["music"] if wipe else 0)
    if need > avail * 0.99:
        raise RuntimeError(f"Te weinig ruimte: nodig {need / 1e9:.2f} GB, beschikbaar {avail / 1e9:.2f} GB.")
    # 3 · oude muziek wissen
    if wipe and os.path.isdir(target):
        progress(0, 1, "Oude muziek op de kaart wissen…")
        shutil.rmtree(target, onerror=lambda fn, p, ex: rep["errors"].append(f"wissen {p}: {ex[1]}"))
    os.makedirs(target, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)
    manifest, covers_done = {}, set()
    total = len(plan)
    t0 = time.time()
    for i, p in enumerate(plan):
        if cancelled():
            rep["errors"].append("gestopt door gebruiker")
            break
        eta = ""
        if i > 2:
            left = (time.time() - t0) / i * (total - i)
            eta = f" · nog ±{int(left // 60)}:{int(left % 60):02d}"
        progress(i, total, f"Schrijven {i + 1}/{total}{eta}: {os.path.basename(p['rel'])}")
        dst = os.path.join(target, p["rel"])
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            src = p["src"]
            if p.get("convert"):
                local = os.path.join(tmp_dir, f"sd_{i}.mp3")
                r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", src, "-map", "0:a", "-map", "0:v?",
                                    "-c:v", "copy", "-c:a", "libmp3lame", "-b:a", f"{p['convert']}k",
                                    "-id3v2_version", "3", "-write_id3v1", "1", "-map_metadata", "0", local],
                                   capture_output=True, timeout=900, creationflags=NO_WINDOW)
                if r.returncode != 0 or not os.path.exists(local):
                    raise RuntimeError("omzetten mislukt: " + r.stderr.decode(errors="ignore")[-120:])
                src = local
            h = sha1_file(src)
            part = dst + ".part"
            with open(src, "rb") as fi, open(part, "wb") as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
                fo.flush()
                os.fsync(fo.fileno())
            os.replace(part, dst)
            if p.get("convert"):
                os.remove(src)
            rel = os.path.relpath(dst, target).replace("\\", "/")
            manifest[rel] = {"sha1": h, "size": os.path.getsize(dst)}
            rep["written"] += 1
            rep["bytes"] += manifest[rel]["size"]
            cd = os.path.dirname(dst)
            if p.get("cover") and cd not in covers_done:
                covers_done.add(cd)
                cdst = os.path.join(cd, "folder.jpg")
                shutil.copyfile(p["cover"], cdst)
                manifest[os.path.relpath(cdst, target).replace("\\", "/")] = {"sha1": sha1_file(p["cover"]),
                                                                             "size": os.path.getsize(cdst)}
        except Exception as e:
            rep["errors"].append(f"{os.path.basename(p['src'])}: {e}")
            for x in (dst + ".part",):
                if os.path.exists(x):
                    os.remove(x)
    if playlist_name and manifest:
        m3u = os.path.join(target, re.sub(r'[<>:"/\\|?*]', "_", playlist_name) + ".m3u")
        with open(m3u, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for rel in manifest:
                if os.path.splitext(rel)[1].lower() in AUDIO_EXT:
                    f.write(rel.replace("/", "\\" if os.name == "nt" else "/") + "\n")
    with open(os.path.join(target, MANIFEST), "w", encoding="utf-8") as f:
        json.dump({"project": playlist_name, "written": datetime.datetime.now().isoformat(timespec="seconds"),
                   "files": manifest}, f, ensure_ascii=False)
    # 4 · direct controleren
    v = verify_card(root, sub, progress=progress, cancelled=cancelled)
    rep.update(verified=v["ok"], bad=v["bad"], missing=v["missing"], read_errors=v["read_errors"])
    return rep


def verify_card(root, sub, full=False, progress=lambda *a: None, cancelled=lambda: False):
    """Leest alle bestanden terug en vergelijkt met de controlelijst op de kaart."""
    target = os.path.join(root, sub)
    res = {"ok": 0, "bad": [], "missing": [], "read_errors": [], "extra": [], "has_manifest": False, "checked_other": 0}
    try:
        with open(os.path.join(target, MANIFEST), encoding="utf-8") as f:
            man = json.load(f)["files"]
        res["has_manifest"] = True
    except Exception:
        man = {}
    items = list(man.items())
    for i, (rel, info) in enumerate(items):
        if cancelled():
            break
        progress(i, len(items), f"Controleren {i + 1}/{len(items)}: {os.path.basename(rel)}")
        p = os.path.join(target, rel)
        if not os.path.exists(p):
            res["missing"].append(rel)
            continue
        try:
            if os.path.getsize(p) != info["size"] or sha1_file(p) != info["sha1"]:
                res["bad"].append(rel)
            else:
                res["ok"] += 1
        except OSError as e:
            res["read_errors"].append(f"{rel}: {e}")
    known = {os.path.normcase(os.path.join(target, r)) for r in man}
    others = []
    for dp, _, fns in os.walk(root if full else target):
        for fn in fns:
            p = os.path.join(dp, fn)
            if os.path.normcase(p) in known or fn == MANIFEST:
                continue
            if os.path.normcase(p).startswith(os.path.normcase(target)) and os.path.splitext(fn)[1].lower() in AUDIO_EXT:
                res["extra"].append(os.path.relpath(p, target))
            if full:
                others.append(p)
    for i, p in enumerate(others):
        if cancelled():
            break
        progress(i, len(others), f"Hele kaart lezen {i + 1}/{len(others)}")
        try:
            with open(p, "rb") as f:
                while f.read(1 << 20):
                    pass
            res["checked_other"] += 1
        except OSError as e:
            res["read_errors"].append(f"{os.path.relpath(p, root)}: {e}")
    progress(1, 1, "Controle klaar")
    return res
