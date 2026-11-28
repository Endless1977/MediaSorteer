#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MediaSorteer — scant schijven op geluid, video en afbeeldingen, vindt dubbele
bestanden (identiek én bijna-identiek), bepaalt de beste kwaliteit, ruimt op
en deelt muziek/video/foto's opnieuw in in overzichtelijke mappen.

Benodigd:  pip install PySide6 Pillow mutagen send2trash
Optioneel: pillow-heif (HEIC-foto's), ffmpeg/ffprobe in PATH (video-analyse)
"""
import os
import re
import sys
import json
import time
import shutil
import string
import sqlite3
import hashlib
import datetime
import subprocess
from pathlib import Path
from dataclasses import dataclass, fields, replace as dc_replace
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, QThread, Signal, QUrl, QTimer, QSize
from PySide6.QtGui import QIcon, QColor, QBrush, QFont, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QTabWidget, QTreeWidget, QTreeWidgetItem, QListWidget, QListWidgetItem,
    QFileDialog, QProgressBar, QMessageBox, QDialog, QGroupBox, QRadioButton, QCheckBox,
    QLineEdit, QSpinBox, QComboBox, QTableWidget, QTableWidgetItem, QHeaderView, QMenu,
    QSplitter, QStyleFactory, QAbstractItemView, QProgressDialog, QButtonGroup, QFrame, QToolButton,
)

try:
    from PIL import Image
except ImportError:
    Image = None
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass
try:
    import mutagen
except ImportError:
    mutagen = None
try:
    from send2trash import send2trash
except ImportError:
    send2trash = None

import ms_muziek as mz
import ms_cd
import ms_sd
import ms_ui as ui

APP_NAME = "MediaSorteer"
VERSION = "2.2"
APP_DIR = Path.home() / ".mediasorteer"
LOG_DIR = APP_DIR / "logs"
SCRIPT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
IS_WIN = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0
FFPROBE = shutil.which("ffprobe")
FFMPEG = shutil.which("ffmpeg")

AUDIO_EXT = {".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aiff",
             ".aif", ".ape", ".wv", ".alac"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".m4v", ".mpg", ".mpeg", ".webm",
             ".flv", ".ts", ".m2ts", ".mts", ".3gp", ".vob"}
RAW_EXT = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".srw", ".pef"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic",
             ".heif"} | RAW_EXT
LOSSLESS_EXT = {".flac", ".wav", ".aiff", ".aif", ".ape", ".wv", ".alac"}
KIND_OF = {**{e: "audio" for e in AUDIO_EXT}, **{e: "video" for e in VIDEO_EXT},
           **{e: "image" for e in IMAGE_EXT}}
KINDS = ("audio", "video", "image")
KIND_LABEL = {"audio": "Geluid", "video": "Video", "image": "Afbeeldingen"}

SKIP_DIRS = {
    "$recycle.bin", "system volume information", "windows", "program files",
    "program files (x86)", "programdata", "appdata", "$windows.~bt", "$windows.~ws",
    "recovery", "$sysreset", "msocache", "windowsapps", "steamapps", "epic games",
    "node_modules", ".git", "__pycache__", "site-packages", ".cache", ".thumbnails",
    "mediasorteer_quarantaine",
}
# ── spellen & programma's herkennen ──
GAME_DIR_EXACT = {"games", "game", "spellen", "spel", "steam", "steamlibrary", "gog", "gog games", "gog galaxy",
                  "epic games", "origin", "origin games", "ea games", "ea app", "ubisoft", "ubisoft game launcher",
                  "riot games", "battle.net", "blizzard", "xboxgames", "xbox games", "emulators", "emulatoren",
                  "roms", "mods", "itch", "itch.io", "minecraft", ".minecraft", "rockstar games", "bethesda.net",
                  "amazon games", "playnite", "launchbox", "retroarch", "dosbox", "scummvm", "mame", "unity",
                  "unreal projects", "godot", "steamcmd", "battlestate games", "wargaming.net", "my games",
                  "savegames", "saved games", "program files", "programs", "programma's", "software", "apps",
                  "portable apps", "portableapps", "tools", "drivers", "sdk", "node_modules", "venv", ".venv",
                  "vendor", "build", "dist", "bin", "obj", "lib", "libs", "plugins", "addons", "resources",
                  "assets", "texturepacks", "resourcepacks", "shaderpacks"}
GAME_DIR_RE = re.compile(r"(^|[\s_\-])(games|spellen|gaming)$|steamapps|steamlibrary|_data$|\.app$", re.I)
PROG_EXT = {".dll", ".pak", ".assets", ".resource", ".resources", ".bsa", ".ba2", ".vpk", ".upk", ".uasset",
            ".unity3d", ".wad", ".bik", ".bk2", ".ucas", ".utoc", ".gcf", ".forge", ".rpf", ".big", ".esm",
            ".esp", ".sys", ".so", ".dylib", ".jar", ".pyd", ".cab", ".dat_", ".pck", ".arc", ".bnk", ".wem",
            ".pyc", ".class", ".lua", ".json5"}
PROG_FILES = {"unityplayer.dll", "steam_api.dll", "steam_api64.dll", "steam_appid.txt", "unins000.exe",
              "uninstall.exe", "unitycrashhandler64.exe", "goggame.dll", "eossdk-win64-shipping.dll",
              "d3dcompiler_47.dll", "game.exe", "launcher.exe", "package.json", "setup.py", "cmakelists.txt"}

ENGINE_SUBDIRS = {"bin", "bin32", "bin64", "binaries", "engine", "redist", "_commonredist", "x64", "x86", "win64",
                  "win32", "plugins", "managed", "mono", "data", "content", "paks", "lib", "libs", "runtime"}

# ── albumhoezen & generieke mappen ──
COVER_RE = re.compile(r"(cover|folder|front|albumart|album ?art|artwork|thumb|scan|booklet|back|inlay|disc|cd\d?|"
                      r"inside|outside|tray|label)", re.I)
ART_DIRS = {"scans", "scan", "artwork", "art", "covers", "cover", "booklet", "images", "artwork & scans"}
GENERIC_DIRS = {
    "dcim", "camera", "camera roll", "cameraroll", "filmrol", "pictures", "afbeeldingen", "mijn afbeeldingen",
    "my pictures", "foto", "fotos", "foto's", "photos", "photo", "images", "image", "img", "videos", "video's",
    "video", "my videos", "mijn video's", "movies", "films", "downloads", "download", "desktop", "bureaublad",
    "documents", "documenten", "mijn documenten", "new folder", "nieuwe map", "whatsapp images",
    "whatsapp video", "whatsapp", "whatsapp animated gifs", "sent", "verzonden", "private", "screenshots",
    "schermafbeeldingen", "screen recordings", "schermopnamen", "saved pictures", "opgeslagen afbeeldingen",
    "onedrive", "dropbox", "google drive", "google foto's", "google photos", "icloud photos", "icloud",
    "users", "gebruikers", "home", "public", "openbaar", "temp", "tmp", "backup", "backups", "back-up", "misc",
    "overig", "overige", "diversen", "divers", "data", "media", "import", "imports", "export", "exports",
    "sorted", "unsorted", "gesorteerd", "telefoon", "phone", "iphone", "android", "gsm", "sd", "sdcard",
    "card", "camera uploads", "albums", "collecties", "op datum", "eigen video's", "music", "muziek",
    "telegram images", "telegram video", "snapchat", "instagram", "facebook", "messenger", "bluetooth",
    "received", "ontvangen", "recent", "all", "alles", "nieuw", "new", "old", "oud", "series", "camera foto's",
    "mediasorteer", "100apple", "pictures (1)", "foto's en video's", "photos and videos", "storage",
    "internal storage", "interne opslag", "phone storage", "shared", "gedeeld", "gedeelde map"}
MONTHS = ("januari februari maart april mei juni juli augustus september oktober november december "
          "january february march may june july august october").split()
GENERIC_RE = re.compile(r"^(\d+|\d{3}[a-z_]{0,5}\d*|\d{3}_?\d{4}|(19|20)\d{2}([\s._\-]?\d{1,2}){0,2}|"
                        r"(19|20)\d{2}[\s._\-]?(q[1-4]|kw[1-4]))$", re.I)
CAMERA_PREFIX = re.compile(r"^(img|dsc|dscn|dscf|dsc_|p|pxl|vid|mvi|mov|gopr|gh|gx|dji|wa|imag|image|photo|foto|"
                           r"picture|pic|video|screenshot|schermafbeelding|screen ?shot|screen ?recording|bestand|"
                           r"file|scan|snapchat|signal|telegram|received|untitled|naamloos|clip|movie|capture|"
                           r"opname|record|recording|pano|burst|edit|bewerkt|copy|kopie|wp|vid_\d+|img_\d+|"
                           r"photo_\d+|pxl_\d+)$", re.I)

COPY_MARK = re.compile(r"(\s*-\s*(kopie|copy)(\s*\(\d+\))?|\s*\((\d+|kopie|copy)\)|\s*_copy\d*)\s*$", re.I)


# ═════════════════════════════════════════════════════════════════════════════
#  Datamodel
# ═════════════════════════════════════════════════════════════════════════════
@dataclass
class MediaItem:
    path: str
    kind: str
    size: int = 0
    mtime: float = 0.0
    qhash: str = ""
    fhash: str = ""
    phash: int = 0          # afbeeldingen: 64-bit dHash
    vhash: str = ""         # video: 3 frame-hashes, komma-gescheiden hex
    width: int = 0
    height: int = 0
    duration: float = 0.0
    bitrate: int = 0        # kbps
    codec: str = ""
    fmt: str = ""
    bits: int = 0
    samplerate: int = 0
    lossless: bool = False
    artist: str = ""
    albumartist: str = ""
    album: str = ""
    title: str = ""
    genre: str = ""
    track: int = 0
    disc: int = 0
    year: str = ""
    taken: str = ""         # ISO datum opname (EXIF / creation_time)
    error: str = ""
    has_art: bool = False   # albumhoes ingesloten
    tracktotal: int = 0
    broken: str = ""        # kapot/onleesbaar: omschrijving
    checked: bool = False   # grondig gecontroleerd
    # herkenning (AcoustID / MusicBrainz)
    mbid: str = ""
    rel_id: str = ""
    rg_id: str = ""
    rec: str = ""           # json met voorgestelde tags
    rec_status: str = ""
    # runtime (niet in cache)
    score: float = 0.0
    group: int = -1
    best: bool = False
    delete: bool = False
    root: str = ""

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def ext(self):
        return os.path.splitext(self.path)[1].lower()


RUNTIME = {"score", "group", "best", "delete", "path", "kind", "size", "mtime", "root"}
CACHE_FIELDS = [f.name for f in fields(MediaItem) if f.name not in RUNTIME]


class Cache:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INT, mtime REAL, data TEXT)")
        self.db.commit()

    def get(self, it: MediaItem):
        row = self.db.execute("SELECT size, mtime, data FROM files WHERE path=?", (it.path,)).fetchone()
        if not row or row[0] != it.size or abs(row[1] - it.mtime) > 1:
            return False
        try:
            d = json.loads(row[2])
        except Exception:
            return False
        for k in CACHE_FIELDS:
            if k in d:
                setattr(it, k, d[k])
        return True

    def put_many(self, items):
        rows = [(it.path, it.size, it.mtime, json.dumps({k: getattr(it, k) for k in CACHE_FIELDS}))
                for it in items]
        self.db.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", rows)
        self.db.commit()


# ═════════════════════════════════════════════════════════════════════════════
#  Hulpfuncties
# ═════════════════════════════════════════════════════════════════════════════
def ham(a, b):
    return bin(a ^ b).count("1")


def fmt_size(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def fmt_dur(s):
    s = int(round(s or 0))
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def norm_text(s):
    s = (s or "").lower()
    s = COPY_MARK.sub("", s)
    s = re.sub(r"^\s*\d{1,3}\s*[-._)]\s*", "", s)          # tracknummer vooraan
    s = re.sub(r"[\[(]\s*(official|lyrics?|audio|video|hq|hd|remastered)[^\])]*[\])]", "", s)
    s = re.sub(r"[^0-9a-zÀ-ɏ]+", " ", s)
    return " ".join(s.split())


def run(args, timeout=30):
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)


def open_path(p):
    if IS_WIN:
        os.startfile(p)  # noqa
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(p))


def reveal(p):
    if IS_WIN:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(p)))


def list_drives():
    out = []
    if IS_WIN:
        import ctypes
        kinds = {2: "verwisselbaar", 3: "vaste schijf", 4: "netwerk", 6: "RAM-disk"}
        for c in string.ascii_uppercase:
            root = f"{c}:\\"
            t = ctypes.windll.kernel32.GetDriveTypeW(root)
            if t in kinds and os.path.exists(root):
                out.append((root, kinds[t]))
    else:
        out.append(("/", "systeem"))
        for base in ("/media", "/mnt", "/Volumes", f"/run/media/{os.environ.get('USER', '')}"):
            if os.path.isdir(base):
                for d in sorted(os.listdir(base)):
                    p = os.path.join(base, d)
                    if os.path.isdir(p):
                        out.append((p, "schijf"))
    return out


# ═════════════════════════════════════════════════════════════════════════════
#  Hashing
# ═════════════════════════════════════════════════════════════════════════════
CHUNK = 64 * 1024


def quick_hash(path, size):
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(CHUNK))
        if size > 3 * CHUNK:
            f.seek(size // 2)
            h.update(f.read(CHUNK))
            f.seek(max(0, size - CHUNK))
            h.update(f.read(CHUNK))
    return h.hexdigest()


def full_hash(path, size):
    """Volledige SHA-1; voor bestanden > 512 MB een dichte steekproef (32 blokken)."""
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        if size <= 512 * 1024 * 1024:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
        else:
            for i in range(32):
                f.seek(size * i // 32)
                h.update(f.read(256 * 1024))
            f.seek(max(0, size - CHUNK))
            h.update(f.read(CHUNK))
    return h.hexdigest()


def dhash_from_gray(px, w=9, h=8):
    bits = 0
    for y in range(h):
        row = px[y * w:(y + 1) * w]
        for x in range(w - 1):
            bits = (bits << 1) | (1 if row[x] < row[x + 1] else 0)
    return bits


# ═════════════════════════════════════════════════════════════════════════════
#  Metadata uitlezen
# ═════════════════════════════════════════════════════════════════════════════
def _parse_exif_date(s):
    try:
        return datetime.datetime.strptime(str(s).strip()[:19], "%Y:%m:%d %H:%M:%S").isoformat()
    except Exception:
        return ""


def probe_image(it: MediaItem):
    ext = it.ext
    if ext in RAW_EXT:
        it.fmt = "RAW"
    if Image is None:
        return
    try:
        with Image.open(it.path) as im:
            it.width, it.height = im.size
            it.fmt = "RAW" if ext in RAW_EXT else (im.format or ext[1:].upper())
            orient = 1
            try:
                ex = im.getexif()
                orient = ex.get(274, 1)
                dt = ex.get_ifd(0x8769).get(36867) or ex.get(306)
                if dt:
                    it.taken = _parse_exif_date(dt)
            except Exception:
                pass
            if orient in (5, 6, 7, 8):
                it.width, it.height = it.height, it.width
            try:
                im.draft("L", (64, 64))
            except Exception:
                pass
            g = im.convert("L")
            if orient == 3:
                g = g.transpose(Image.Transpose.ROTATE_180)
            elif orient in (6, 5):
                g = g.transpose(Image.Transpose.ROTATE_270)
            elif orient in (8, 7):
                g = g.transpose(Image.Transpose.ROTATE_90)
            g = g.resize((9, 8), Image.Resampling.BILINEAR)
            it.phash = dhash_from_gray(list(g.getdata()))
    except Exception as e:
        if ext not in RAW_EXT:
            it.error = f"Afbeelding niet leesbaar: {e}"[:200]
            it.broken = "afbeelding niet leesbaar / beschadigd"


def _first(tags, key):
    try:
        v = tags.get(key)
        if isinstance(v, list):
            v = v[0] if v else ""
        return str(v).strip() if v is not None else ""
    except Exception:
        return ""


def _num(s):
    m = re.match(r"\s*(\d+)", s or "")
    return int(m.group(1)) if m else 0


def probe_audio(it: MediaItem):
    if mutagen is None:
        return
    try:
        f = mutagen.File(it.path, easy=True)
    except Exception as e:
        it.error = f"Audio niet leesbaar: {e}"[:200]
        it.broken = "niet leesbaar"
        return
    if f is None:
        it.broken = "geen geldig audiobestand"
        return
    info = getattr(f, "info", None)
    if info:
        it.duration = float(getattr(info, "length", 0) or 0)
        br = getattr(info, "bitrate", 0) or 0
        it.bitrate = int(br / 1000) if br > 10000 else int(br)
        it.bits = int(getattr(info, "bits_per_sample", 0) or 0)
        it.samplerate = int(getattr(info, "sample_rate", 0) or 0)
        codec = str(getattr(info, "codec", "") or "")
        it.codec = codec.split(".")[0].upper() if codec else it.ext[1:].upper()
        it.lossless = it.ext in LOSSLESS_EXT or "alac" in codec.lower()
        if it.lossless and it.codec in ("MP4A", "M4A"):
            it.codec = "ALAC"
    tags = f.tags or {}
    it.artist = _first(tags, "artist")
    it.albumartist = _first(tags, "albumartist")
    it.album = _first(tags, "album")
    it.title = _first(tags, "title")
    it.genre = _first(tags, "genre")
    tn = _first(tags, "tracknumber")
    it.track = _num(tn)
    it.tracktotal = _num(tn.split("/")[1]) if "/" in tn else _num(_first(tags, "tracktotal") or _first(tags, "totaltracks"))
    it.disc = _num(_first(tags, "discnumber"))
    m = re.search(r"(19|20)\d{2}", _first(tags, "date") or _first(tags, "year"))
    it.year = m.group(0) if m else ""
    it.mbid = it.mbid or _first(tags, "musicbrainz_trackid")
    it.rel_id = it.rel_id or _first(tags, "musicbrainz_albumid")
    if not it.bitrate and it.duration > 0:
        it.bitrate = int(it.size * 8 / it.duration / 1000)
    try:
        it.has_art = mz.has_embedded_art(it.path)
    except Exception:
        pass
    # snelle gezondheidscheck: duur vs. grootte
    if it.duration <= 0.5:
        it.broken = "geen speelduur (kapot of leeg)"
    elif not it.lossless and it.bitrate and it.duration > 20 and it.size < it.duration * 4000:
        it.broken = "bestand veel te klein voor de speelduur (afgebroken download?)"


def probe_video(it: MediaItem):
    if FFPROBE:
        try:
            r = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
                     "-show_streams", it.path], timeout=40)
            d = json.loads(r.stdout or b"{}")
            fmt = d.get("format", {})
            it.duration = float(fmt.get("duration", 0) or 0)
            it.bitrate = int(float(fmt.get("bit_rate", 0) or 0) / 1000)
            ct = (fmt.get("tags") or {}).get("creation_time", "")
            if ct and not ct.startswith("1970"):
                it.taken = ct[:19]
            for s in d.get("streams", []):
                if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1:
                    it.width = int(s.get("width", 0) or 0)
                    it.height = int(s.get("height", 0) or 0)
                    it.codec = (s.get("codec_name") or "").upper()
                    if not it.duration:
                        it.duration = float(s.get("duration", 0) or 0)
                    break
        except Exception as e:
            it.error = f"ffprobe: {e}"[:200]
    elif mutagen is not None:
        try:
            f = mutagen.File(it.path)
            if f is not None and getattr(f, "info", None):
                it.duration = float(getattr(f.info, "length", 0) or 0)
                it.bitrate = int((getattr(f.info, "bitrate", 0) or 0) / 1000)
        except Exception:
            pass
    if not it.bitrate and it.duration > 0:
        it.bitrate = int(it.size * 8 / it.duration / 1000)
    if FFPROBE and it.duration <= 0 and not it.width:
        it.broken = "video niet leesbaar (geen beeld/speelduur)"
    if FFMPEG and it.duration > 3:
        hs = []
        for frac in (0.2, 0.5, 0.8):
            try:
                r = run([FFMPEG, "-v", "error", "-ss", f"{it.duration * frac:.2f}", "-i", it.path,
                         "-frames:v", "1", "-vf", "scale=9:8,format=gray", "-f", "rawvideo", "-"],
                        timeout=40)
                if len(r.stdout) >= 72:
                    hs.append(f"{dhash_from_gray(list(r.stdout[:72])):016x}")
            except Exception:
                pass
        if len(hs) == 3:
            it.vhash = ",".join(hs)


def probe(it: MediaItem):
    try:
        {"image": probe_image, "audio": probe_audio, "video": probe_video}[it.kind](it)
    except Exception as e:
        it.error = str(e)[:200]
    return it


# ═════════════════════════════════════════════════════════════════════════════
#  Kwaliteit
# ═════════════════════════════════════════════════════════════════════════════
IMG_W = {"RAW": 1.5, "TIFF": 1.15, "PNG": 1.1, "HEIF": 1.05, "JPEG": 1.0, "MPO": 1.0, "BMP": 1.0,
         "WEBP": 0.95, "GIF": 0.6}
AUD_W = {"OPUS": 1.4, "AAC": 1.25, "MP4A": 1.25, "VORBIS": 1.2, "OGG": 1.2, "MP3": 1.0, "WMA": 0.9}
VID_W = {"AV1": 1.6, "HEVC": 1.45, "H265": 1.45, "VP9": 1.35, "H264": 1.0, "VP8": 0.8,
         "MPEG4": 0.7, "MSMPEG4V3": 0.6, "WMV3": 0.6, "WMV2": 0.5, "MPEG2VIDEO": 0.6, "MPEG1VIDEO": 0.4}


def score_item(it: MediaItem):
    if it.broken:
        return -1.0
    if it.kind == "image":
        mp = it.width * it.height / 1e6 or it.size / 3e6
        return round(mp * IMG_W.get(it.fmt, 1.0) * 100 + it.size / 1e7, 2)
    if it.kind == "audio":
        if it.lossless:
            base = 1500 + (it.bits or 16) * 10 + (it.samplerate or 44100) / 1000
        else:
            base = it.bitrate * AUD_W.get(it.codec, 1.0)
        tags = sum(bool(x) for x in (it.artist, it.title, it.album, it.track))
        return round(base + tags * 2, 2)
    px = it.width * it.height
    if not px:
        return round(it.size / 1e6, 2)
    return round(px / 1000 * VID_W.get(it.codec, 1.0) + min(it.bitrate, 60000) / 100, 2)


def quality_text(it: MediaItem):
    if it.kind == "image":
        if it.width:
            return f"{it.width}×{it.height} · {it.fmt} · {it.width * it.height / 1e6:.1f} MP"
        return it.fmt or it.ext[1:].upper()
    if it.kind == "audio":
        if it.lossless:
            return f"{it.codec or it.ext[1:].upper()} · {it.bits or 16}-bit/{(it.samplerate or 44100) / 1000:g} kHz · lossless"
        return f"{it.codec or it.ext[1:].upper()} · {it.bitrate} kbps"
    parts = []
    if it.width:
        parts.append(f"{it.width}×{it.height}")
    if it.codec:
        parts.append(it.codec)
    if it.bitrate:
        parts.append(f"{it.bitrate / 1000:.1f} Mbps")
    return " · ".join(parts) or it.ext[1:].upper()


def detail_text(it: MediaItem):
    if it.kind == "audio":
        a = it.artist or it.albumartist
        s = f"{a} – {it.title}" if (a or it.title) else ""
        if it.album:
            s += f"  ({it.album})"
        return f"{fmt_dur(it.duration)}   {s}".strip()
    if it.kind == "video":
        return fmt_dur(it.duration) if it.duration else ""
    return f"Opname {it.taken[:10]}" if it.taken else ""


def rec_of(it):
    if not it.rec:
        return {}
    try:
        return json.loads(it.rec)
    except Exception:
        return {}


def keeper_key(it: MediaItem):
    """Hoe hoger, hoe liever bewaren."""
    p = it.path.lower()
    copyish = bool(COPY_MARK.search(os.path.splitext(it.name)[0]))
    tmp = any(x in p for x in ("\\downloads\\", "/downloads/", "\\temp\\", "/tmp/", "whatsapp", "\\cache"))
    return (it.score, not copyish, not tmp, it.size, -len(it.path), -it.mtime)


# ═════════════════════════════════════════════════════════════════════════════
#  Groeperen
# ═════════════════════════════════════════════════════════════════════════════
class UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[b] = a


class BKTree:
    def __init__(self):
        self.root = None

    def add(self, h, idx):
        if self.root is None:
            self.root = [h, idx, {}]
            return
        n = self.root
        while True:
            d = ham(h, n[0])
            if d in n[2]:
                n = n[2][d]
            else:
                n[2][d] = [h, idx, {}]
                return

    def query(self, h, t):
        out, stack = [], ([self.root] if self.root else [])
        while stack:
            n = stack.pop()
            d = ham(h, n[0])
            if d <= t:
                out.append(n[1])
            for k, c in n[2].items():
                if d - t <= k <= d + t:
                    stack.append(c)
        return out


def group_items(items, similar=True, img_threshold=6):
    """Geeft lijst van groepen (lijst indices) en zet group/best/delete/score."""
    n = len(items)
    uf = UF(n)
    by_hash = defaultdict(list)
    for i, it in enumerate(items):
        if it.fhash:
            by_hash[it.fhash].append(i)
    for idx in by_hash.values():
        for j in idx[1:]:
            uf.union(idx[0], j)

    if similar and n:
        kind = items[0].kind
        if kind == "image":
            tree = BKTree()
            for i, it in enumerate(items):
                pc = bin(it.phash).count("1")
                if it.phash and 6 <= pc <= 58:
                    tree.add(it.phash, i)
            for i, it in enumerate(items):
                pc = bin(it.phash).count("1")
                if not it.phash or not (6 <= pc <= 58):
                    continue
                ar = it.width / it.height if it.height else 0
                for j in tree.query(it.phash, img_threshold):
                    if j == i:
                        continue
                    o = items[j]
                    ar2 = o.width / o.height if o.height else 0
                    if ar and ar2 and abs(ar - ar2) / max(ar, ar2) > 0.08:
                        continue
                    uf.union(i, j)
        elif kind == "audio":
            keys = defaultdict(list)
            for i, it in enumerate(items):
                r = rec_of(it)
                artist = it.artist or it.albumartist or r.get("artist", "")
                title = it.title or r.get("title", "")
                k = (norm_text(artist) + "|" + norm_text(title)) if title \
                    else "|" + norm_text(os.path.splitext(it.name)[0])
                if len(k) > 2:
                    keys[k].append(i)
                mb = it.mbid or r.get("mbid")
                if mb:
                    keys["mb:" + mb].append(i)
            for idx in keys.values():
                if len(idx) < 2:
                    continue
                idx.sort(key=lambda i: items[i].duration)
                for a, b in zip(idx, idx[1:]):
                    da, db = items[a].duration, items[b].duration
                    if abs(da - db) <= 3 or (da == 0 and db == 0):
                        uf.union(a, b)
        elif kind == "video":
            buckets = defaultdict(list)
            for i, it in enumerate(items):
                if it.duration > 3:
                    buckets[int(it.duration)].append(i)
            for i, it in enumerate(items):
                if it.duration <= 3:
                    continue
                d0 = int(it.duration)
                hs = [int(x, 16) for x in it.vhash.split(",")] if it.vhash else None
                nm = norm_text(os.path.splitext(it.name)[0])
                for d in range(d0 - 2, d0 + 3):
                    for j in buckets.get(d, ()):
                        if j <= i:
                            continue
                        o = items[j]
                        if abs(o.duration - it.duration) > 2:
                            continue
                        if hs and o.vhash:
                            ho = [int(x, 16) for x in o.vhash.split(",")]
                            if sum(ham(a, b) for a, b in zip(hs, ho)) <= 30:
                                uf.union(i, j)
                        elif abs(o.duration - it.duration) <= 1 and nm and nm == norm_text(os.path.splitext(o.name)[0]):
                            uf.union(i, j)

    comp = defaultdict(list)
    for i in range(n):
        comp[uf.find(i)].append(i)
    groups = [g for g in comp.values() if len(g) > 1]
    for it in items:
        it.score = score_item(it)
        it.group, it.best, it.delete = -1, False, False

    def waste(g):
        return sum(items[i].size for i in g) - max(items[i].size for i in g)

    groups.sort(key=waste, reverse=True)
    for gid, g in enumerate(groups):
        g.sort(key=lambda i: keeper_key(items[i]), reverse=True)
        for rank, i in enumerate(g):
            items[i].group = gid
            items[i].best = rank == 0
            items[i].delete = rank > 0
    return groups


# ═════════════════════════════════════════════════════════════════════════════
#  Scannen (kern, zonder GUI — testbaar)
# ═════════════════════════════════════════════════════════════════════════════
def scan_core(roots, opts, progress=lambda *a: None, cancelled=lambda: False):
    min_size = {"audio": opts.get("min_audio_kb", 300) * 1024,
                "video": opts.get("min_video_kb", 1024) * 1024,
                "image": opts.get("min_image_kb", 30) * 1024}
    skip_extra = {s.lower() for s in opts.get("skip_dirs", [])}
    seen = set()
    items = {k: [] for k in KINDS}
    covers = defaultdict(list)          # muziekmap → hoesafbeeldingen
    skipped = []                        # (map, reden)
    audio_dirs = set()
    exe_dirs = set()
    count = 0
    progress(0, 0, "Bestanden zoeken…")
    skip_games = opts.get("skip_games", True)
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
            if cancelled():
                return None
            keep = []
            for d in dirnames:
                dl = d.lower()
                if dl in SKIP_DIRS or dl in skip_extra or d.startswith("."):
                    continue
                if skip_games and (dl in GAME_DIR_EXACT or GAME_DIR_RE.search(d)):
                    skipped.append((os.path.join(dirpath, d), "mapnaam lijkt op spel/programma"))
                    continue
                keep.append(d)
            dirnames[:] = keep
            if skip_games:
                why = program_dir_reason(filenames, dirnames)
                if why:
                    skipped.append((dirpath, why))
                    dirnames[:] = []
                    continue
            if any(f.lower().endswith(".exe") for f in filenames):
                exe_dirs.add(os.path.normcase(dirpath))
            found = defaultdict(list)
            for fn in filenames:
                kind = KIND_OF.get(os.path.splitext(fn)[1].lower())
                if kind:
                    found[kind].append(fn)
            if found["audio"]:
                audio_dirs.add(os.path.normcase(dirpath))
            # hoezen: afbeeldingen naast muziek of in een Scans/Artwork-submap van een muziekmap
            art_parent = None
            if found["image"]:
                if found["audio"]:
                    imgs = found["image"]
                    album_like = len(found["audio"]) >= 3 and len(imgs) <= 3 and not is_generic(os.path.basename(dirpath))
                    cov = [f for f in imgs if COVER_RE.search(os.path.splitext(f)[0])]
                    if album_like:
                        cov = imgs
                    if cov:
                        for fn in cov:
                            covers[os.path.normcase(dirpath)].append(os.path.join(dirpath, fn))
                        found["image"] = [f for f in imgs if f not in cov]
                elif os.path.basename(dirpath).lower() in ART_DIRS and \
                        os.path.normcase(os.path.dirname(dirpath)) in audio_dirs:
                    art_parent = os.path.dirname(dirpath)
            if art_parent:
                for fn in found.pop("image"):
                    covers[os.path.normcase(art_parent)].append(os.path.join(dirpath, fn))
            for kind, names in found.items():
                for fn in names:
                    p = os.path.join(dirpath, fn)
                    key = os.path.normcase(os.path.abspath(p))
                    if key in seen:
                        continue
                    seen.add(key)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    if st.st_size < min_size[kind]:
                        continue
                    items[kind].append(MediaItem(path=p, kind=kind, size=st.st_size, mtime=st.st_mtime, root=root))
                    count += 1
                    if count % 250 == 0:
                        progress(0, 0, f"Bestanden zoeken… {count} gevonden  ({dirpath[:70]})")

    # hele spel-/programmamap wegfilteren (bijv. D:\\Tomb Raider\\bin\\*.dll → D:\\Tomb Raider)
    if skipped:
        roots_n = {os.path.normcase(os.path.abspath(r)) for r in roots}
        prefixes = []
        for d, why in skipped:
            top = d
            for _ in range(2):
                base = os.path.basename(top).lower()
                if not (base in ENGINE_SUBDIRS or base.endswith("_data")):
                    break
                parent = os.path.dirname(top)
                if parent == top or os.path.normcase(os.path.abspath(parent)) in roots_n or is_generic(os.path.basename(parent)):
                    break
                if why.startswith("mapnaam") and os.path.normcase(parent) not in exe_dirs:
                    break
                top = parent
            if top != d:
                prefixes.append(os.path.normcase(os.path.join(top, "")))
        if prefixes:
            pre = tuple(set(prefixes))
            for k in KINDS:
                items[k] = [it for it in items[k] if not os.path.normcase(it.path).startswith(pre)]
            for c in list(covers):
                if os.path.normcase(os.path.join(c, "")).startswith(pre):
                    del covers[c]

    APP_DIR.mkdir(exist_ok=True)
    cache = Cache(APP_DIR / "cache.db")
    allitems = [it for k in KINDS for it in items[k]]
    todo = [it for it in allitems if not cache.get(it)]
    total = len(todo)
    workers = min(12, (os.cpu_count() or 4) + 2)
    with ThreadPoolExecutor(workers) as pool:
        done, batch = 0, []
        for it in pool.map(probe, todo):
            done += 1
            batch.append(it)
            if done % 50 == 0 or done == total:
                progress(done, total, f"Analyseren {done}/{total}: {it.name[:60]}")
                cache.put_many(batch)
                batch = []
            if cancelled():
                pool.shutdown(cancel_futures=True)
                cache.put_many(batch)
                return None
        cache.put_many(batch)

        # identieke inhoud: grootte → snelle hash → volledige hash
        changed = []
        for k in KINDS:
            by_size = defaultdict(list)
            for it in items[k]:
                by_size[it.size].append(it)
            cand = [it for g in by_size.values() if len(g) > 1 for it in g]
            need = [it for it in cand if not it.qhash]
            for i, (it, h) in enumerate(zip(need, pool.map(lambda x: _safe(quick_hash, x), need))):
                it.qhash = h
                changed.append(it)
                if i % 100 == 0:
                    progress(i, len(need), f"{KIND_LABEL[k]}: vingerafdrukken {i}/{len(need)}")
                if cancelled():
                    return None
            by_q = defaultdict(list)
            for it in cand:
                if it.qhash:
                    by_q[it.qhash].append(it)
            cand2 = [it for g in by_q.values() if len(g) > 1 for it in g]
            need = [it for it in cand2 if not it.fhash]
            for i, (it, h) in enumerate(zip(need, pool.map(lambda x: _safe(full_hash, x), need))):
                it.fhash = h
                changed.append(it)
                progress(i + 1, len(need), f"{KIND_LABEL[k]}: inhoud vergelijken {i + 1}/{len(need)}")
                if cancelled():
                    return None
        cache.put_many(changed)

        # grondige controle: alles volledig decoderen (vindt haperende/afgebroken bestanden)
        if opts.get("deep_check") and FFMPEG:
            need = [it for k in ("audio", "video") for it in items[k] if not it.checked and not it.broken]
            for i, (it, err) in enumerate(zip(need, pool.map(lambda x: _safe_check(x), need))):
                it.checked = True
                if err:
                    it.broken = "decodeerfout: " + err
                if i % 20 == 0:
                    progress(i, len(need), f"Grondige controle {i}/{len(need)}: {it.name[:60]}")
                if cancelled():
                    cache.put_many(need[:i])
                    return None
            cache.put_many(need)

    groups = {}
    for k in KINDS:
        progress(0, 0, f"{KIND_LABEL[k]}: dubbele bestanden groeperen…")
        groups[k] = group_items(items[k], opts.get("similar", True), opts.get("img_threshold", 6))
    extra = {"covers": dict(covers), "skipped": skipped}
    return items, groups, extra


def _safe_check(it):
    try:
        return mz.check_audio(FFMPEG, it.path, timeout=600 if it.kind == "video" else 180)
    except Exception as e:
        return str(e)[:120]


def is_generic(name):
    n = (name or "").strip().lower()
    if not n or len(n) <= 2 or n in GENERIC_DIRS or n in MONTHS or GENERIC_RE.match(n):
        return True
    if n == os.path.basename(str(Path.home())).lower():
        return True
    return bool(re.match(r"^(\d{1,2}[\s._\-])?(" + "|".join(MONTHS) + r")([\s._\-]?(19|20)\d{2})?$", n))


def program_dir_reason(filenames, dirnames):
    low = [f.lower() for f in filenames]
    hits = [f for f in low if f in PROG_FILES]
    if hits:
        return f"programmabestand gevonden ({hits[0]})"
    exts = [os.path.splitext(f)[1] for f in low]
    n_prog = sum(1 for e in exts if e in PROG_EXT)
    n_exe = exts.count(".exe")
    if n_prog >= 2 or (n_prog and n_exe):
        return f"programma-/spelbestanden ({n_prog}× {next(e for e in exts if e in PROG_EXT)})"
    dl = {d.lower() for d in dirnames}
    if n_exe and (dl & {"data", "engine", "binaries", "redist", "_commonredist", "content", "maps", "saves"}):
        return "spelmap (exe + datamappen)"
    return ""


def _safe(fn, it):
    try:
        return fn(it.path, it.size)
    except Exception:
        return ""


# ═════════════════════════════════════════════════════════════════════════════
#  Muziekherkenning en albums
# ═════════════════════════════════════════════════════════════════════════════
def needs_recognition(it):
    return any(mz.is_placeholder(x) for x in (it.artist, it.title, it.album)) and not it.rec


def recognize_items(its, key, fpcalc, progress=lambda *a: None, cancelled=lambda: False):
    APP_DIR.mkdir(exist_ok=True)
    cache = Cache(APP_DIR / "cache.db")
    ok = 0
    for i, it in enumerate(its):
        if cancelled():
            break
        progress(i, len(its), f"Herkennen {i + 1}/{len(its)}: {it.name[:60]}")
        try:
            dur, fp = mz.fingerprint(fpcalc, it.path)
            r = mz.parse_acoustid(mz.acoustid_lookup(key, dur, fp), dur)
            if r:
                it.rec = json.dumps(r, ensure_ascii=False)
                it.rec_status = f"herkend ({int(r['score'] * 100)}%)"
                ok += 1
            else:
                it.rec_status = "niet herkend"
        except Exception as e:
            it.rec_status = f"fout: {str(e)[:90]}"
        if i % 10 == 9:
            cache.put_many(its[i - 9:i + 1])
    cache.put_many(its)
    return ok


def eff_audio(it):
    r = rec_of(it)
    g = lambda f: getattr(it, f) or r.get(f) or ("" if f not in ("track", "disc", "tracktotal") else 0)  # noqa
    return {f: g(f) for f in ("artist", "albumartist", "album", "title", "year", "track", "disc", "tracktotal")} | \
        {"rel_id": it.rel_id or r.get("rel_id", ""), "mbid": it.mbid or r.get("mbid", "")}


def album_report(audio_items, tracklists=None):
    """Groepeert muziek per album; zoekt ontbrekende en kapotte nummers."""
    tracklists = tracklists or {}
    albums = defaultdict(list)
    for it in audio_items:
        if it.delete:
            continue
        e = eff_audio(it)
        if not e["album"]:
            continue
        albums[(norm_text(e["albumartist"] or e["artist"]), norm_text(e["album"]))].append((it, e))
    out = []
    for (_, _), lst in albums.items():
        es = [e for _, e in lst]
        rel_ids = [e["rel_id"] for e in es if e["rel_id"]]
        rel_id = max(set(rel_ids), key=rel_ids.count) if rel_ids else ""
        tl = tracklists.get(rel_id)
        discs = defaultdict(dict)
        for it, e in lst:
            if e["track"]:
                d = e["disc"] or 1
                if e["track"] not in discs[d] or discs[d][e["track"]].broken:
                    discs[d][e["track"]] = it
        missing, broken = [], [it for it, _ in lst if it.broken]
        if tl:
            for disc in tl["discs"]:
                for t in disc["tracks"]:
                    have = discs.get(disc["position"], {}).get(t["position"])
                    if have is None:
                        missing.append({"disc": disc["position"], "track": t["position"], "title": t["title"],
                                        "length": t["length"]})
            total = sum(len(d["tracks"]) for d in tl["discs"])
        else:
            total = 0
            for d, tracks in discs.items():
                tt = max([e["tracktotal"] for it, e in lst if (e["disc"] or 1) == d] + [max(tracks)])
                total += tt
                for n in range(1, tt + 1):
                    if n not in tracks:
                        missing.append({"disc": d, "track": n, "title": "", "length": 0})
        first = es[0]
        loose = total and len(lst) < max(2, total * 0.5)
        out.append({"loose": bool(loose), "artist": first["albumartist"] or first["artist"], "album": first["album"],
                    "year": next((e["year"] for e in es if e["year"]), ""), "rel_id": rel_id, "total": total,
                    "present": len(lst), "missing": missing, "broken": broken,
                    "items": sorted((it for it, _ in lst), key=lambda x: (x.disc, x.track, x.name))})
    out.sort(key=lambda a: (-(len(a["missing"]) + len(a["broken"])), a["artist"].lower(), a["album"].lower()))
    return out


def load_tracklists():
    try:
        return json.loads((APP_DIR / "tracklijsten.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def fetch_tracklists(rel_ids, progress=lambda *a: None, cancelled=lambda: False):
    tl = load_tracklists()
    todo = [r for r in rel_ids if r and r not in tl]
    for i, r in enumerate(todo):
        if cancelled():
            break
        progress(i, len(todo), f"Tracklijst ophalen {i + 1}/{len(todo)}")
        try:
            tl[r] = mz.release_info(mz.mb_release(r))
        except Exception:
            pass
    (APP_DIR / "tracklijsten.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    return tl


# ═════════════════════════════════════════════════════════════════════════════
#  SD-kaart
# ═════════════════════════════════════════════════════════════════════════════
def sd_entry(it):
    e = eff_audio(it)
    return {"path": it.path, "artist": e["artist"], "albumartist": e["albumartist"], "album": e["album"],
            "title": e["title"], "track": e["track"], "disc": e["disc"], "year": e["year"], "size": it.size,
            "duration": it.duration, "ext": it.ext, "bitrate": it.bitrate}


def sd_plan(entries, fmt, with_covers=True, covers=None):
    covers = covers or {}
    plan, taken, missing = [], set(), []
    for e in entries:
        if not os.path.exists(e["path"]):
            missing.append(e["path"])
            continue
        conv = ms_sd.needs_convert(e, fmt)
        ext = ".mp3" if conv else e["ext"]
        it = MediaItem(path="x" + ext, kind="audio", artist=e["artist"], albumartist=e["albumartist"],
                       album=e["album"], title=e["title"] or os.path.splitext(os.path.basename(e["path"]))[0],
                       track=e["track"] or 0, disc=e["disc"] or 0, year=e["year"] or "")
        rel = music_dest(it, "", "album").lstrip("\\/")
        base, x = os.path.splitext(rel)
        cand, n = rel, 2
        while cand.lower() in taken:
            cand, n = f"{base} ({n}){x}", n + 1
        taken.add(cand.lower())
        cov = None
        if with_covers:
            sd = os.path.dirname(e["path"])
            cov = best_cover(covers.get(os.path.normcase(sd), [])) or ms_sd.find_cover(sd)
        plan.append({"src": e["path"], "rel": cand, "convert": ms_sd.FORMATS[fmt][1] if conv else 0,
                     "cover": cov, "est": ms_sd.est_size(e, fmt)})
    return plan, missing


# ═════════════════════════════════════════════════════════════════════════════
#  Opruim- en indeelplan
# ═════════════════════════════════════════════════════════════════════════════
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe(s, maxlen=100):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(s or "")).strip().rstrip(". ")
    s = " ".join(s.split())[:maxlen].rstrip(". ")
    if not s:
        return "_"
    return s + "_" if s.upper() in RESERVED else s


def _clean_name(s):
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"\s*[\[(].*?[\])]\s*", " ", s)
    return " ".join(s.split()).strip(" -")


SERIES_RE = [re.compile(r"^(?P<show>.+?)[ ._\-]+[Ss](?P<s>\d{1,2})[ ._\-]?[Ee](?P<e>\d{1,3})"),
             re.compile(r"^(?P<show>.+?)[ ._\-]+(?P<s>\d{1,2})x(?P<e>\d{2,3})\b")]
FILM_RE = re.compile(r"^(?P<title>.+?)[ ._\-\(\[]+(?P<year>(?:19[2-9]|20[0-4])\d)(?!\d)")


FNAME_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})[\-_.]?(0[1-9]|1[0-2])[\-_.]?(0[1-9]|[12]\d|3[01])(?!\d)")
DIR_YEAR = re.compile(r"^((?:19|20)\d{2})(?:[\s._\-]?(0?[1-9]|1[0-2]))?(?:[\s._\-]?\d{1,2})?$")


def item_date(it):
    """Opnamedatum: EXIF/metadata → datum in bestandsnaam → jaar(/maand)-mappen → bestandsdatum."""
    if it.taken:
        try:
            return datetime.datetime.fromisoformat(it.taken.replace("Z", ""))
        except Exception:
            pass
    m = FNAME_DATE.search(os.path.splitext(it.name)[0])
    if m:
        try:
            return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    parts = re.split(r"[\\/]+", os.path.dirname(it.path))
    for i in range(len(parts) - 1, max(-1, len(parts) - 4), -1):
        m = DIR_YEAR.match(parts[i].strip())
        if m:
            month = int(m.group(2)) if m.group(2) else 0
            if not month and i + 1 < len(parts) and re.fullmatch(r"0?[1-9]|1[0-2]", parts[i + 1].strip()):
                month = int(parts[i + 1])
            return datetime.datetime(int(m.group(1)), month or 1, 1)
        low = parts[i].strip().lower()
        m = re.match(r"^((?:19|20)\d{2})[\s._\-]?(0[1-9]|1[0-2])?(?!\d)", low)
        if m:
            return datetime.datetime(int(m.group(1)), int(m.group(2) or 1), 1)
        m = re.search(r"(" + "|".join(MONTHS[:12]) + r")[\s._\-]*((?:19|20)\d{2})", low)
        if m:
            return datetime.datetime(int(m.group(2)), MONTHS.index(m.group(1)) + 1, 1)
    return datetime.datetime.fromtimestamp(it.mtime)


def music_dest(it, root, pattern):
    artist = safe(it.albumartist or it.artist or "Onbekende artiest")
    album = it.album and safe(it.album + (f" ({it.year})" if it.year and it.year not in it.album else ""))
    if it.title:
        nr = ""
        if it.track:
            nr = (f"{it.disc}-" if it.disc and it.disc > 1 else "") + f"{it.track:02d} - "
        tname = f"{nr}{safe(it.title)}"
        if it.albumartist and it.artist and it.artist != it.albumartist:
            tname = f"{nr}{safe(it.artist)} - {safe(it.title)}"
        fname = tname + it.ext
    else:
        fname = safe(os.path.splitext(it.name)[0]) + it.ext
    if pattern == "genre":
        return os.path.join(root, safe(it.genre or "Overig"), artist, album or "Losse nummers", fname)
    if pattern == "artist":
        return os.path.join(root, artist, fname)
    return os.path.join(root, artist, album or "Losse nummers", fname)


def show_dest(it, root):
    """Series/films op naam; None als het geen van beide is."""
    stem = os.path.splitext(it.name)[0]
    for rx in SERIES_RE:
        m = rx.match(stem)
        if m and _clean_name(m.group("show")):
            show = safe(_clean_name(m.group("show")).title())
            return os.path.join(root, "Series", show, f"Seizoen {int(m.group('s')):02d}", safe(stem) + it.ext)
    m = FILM_RE.match(stem)
    if m and _clean_name(m.group("title")) and not is_generic(_clean_name(m.group("title"))):
        t = safe(f"{_clean_name(m.group('title'))} ({m.group('year')})")
        return os.path.join(root, "Films", t, safe(stem) + it.ext)
    return None


def video_dest(it, root, coll=None):
    stem = os.path.splitext(it.name)[0]
    d = show_dest(it, root)
    if d:
        return d
    if coll:
        return os.path.join(root, "Collecties", *coll, safe(stem) + it.ext)
    dt = item_date(it)
    return os.path.join(root, "Eigen video's", f"{dt:%Y}", f"{dt:%Y-%m}", safe(stem) + it.ext)


def image_dest(it, root, coll=None):
    stem = safe(os.path.splitext(it.name)[0]) + it.ext
    if coll:
        return os.path.join(root, "Albums", *coll, stem)
    d = item_date(it)
    return os.path.join(root, "Op datum", f"{d:%Y}", f"{d:%Y-%m}", stem)


ARCHIVE_RE = re.compile(r"(archief|archive|collectie|collection|backup|alle |all |foto's van|photos from|bibliotheek|library)", re.I)
DATE_DIR_RE = re.compile(r"^(19|20)\d{2}([\s._\-]?\d{1,2}){0,2}$|^\d{1,2}$")


def folder_collection(it, stop_dirs=()):
    """Betekenisvolle mapnaam/-namen waarin het bestand nu staat (max 2 niveaus), of []."""
    parent = os.path.dirname(os.path.abspath(it.path))
    base = None
    pn = os.path.normcase(parent)
    for sd in stop_dirs:
        sdn = os.path.normcase(os.path.abspath(sd))
        if pn == sdn or pn.startswith(os.path.join(sdn, "")):
            base = os.path.abspath(sd)
            break
    rel = os.path.relpath(parent, base) if base else os.path.splitdrive(parent)[1]
    parts = [p for p in re.split(r"[\\/]+", rel) if p and p != "."]
    got = []
    for name in reversed(parts):
        n = name.strip()
        if is_generic(n) or ARCHIVE_RE.search(n):
            if got:
                break
            if DATE_DIR_RE.match(n.lower()):
                return []           # datumstructuur → op datum sorteren
            continue
        if n.lower() in GAME_DIR_EXACT:
            break
        got.insert(0, safe(n))
        if len(got) == 2:
            break
    return got


def name_prefix(stem):
    """'Bruiloft Esther 012' → 'Bruiloft Esther'. Leeg voor cameranamen/datums."""
    if re.search(r"(19|20)\d{2}[\-_.]?\d{2}[\-_.]?\d{2}", stem):
        return ""
    m = re.match(r"^(.*?)[\s_\-.#]*[(\[]?\d+[)\]]?$", stem)
    if not m:
        return ""
    p = m.group(1).strip(" _-.#")
    if len(re.sub(r"[^A-Za-z\u00c0-\u024f]", "", p)) < 3 or CAMERA_PREFIX.match(p) or is_generic(p):
        return ""
    return safe(_clean_name(p))


def best_cover(files):
    if not files:
        return None

    def key(f):
        n = os.path.basename(f).lower()
        pri = 3 if re.match(r"^(folder|cover|front)\b", n) else 2 if COVER_RE.search(n) and "back" not in n else 1
        try:
            sz = os.path.getsize(f)
        except OSError:
            sz = 0
        return (pri, sz)
    return max(files, key=key)


FIELD_MAP = [("artist", "artist"), ("title", "title"), ("album", "album"), ("albumartist", "albumartist"),
             ("track", "tracknumber"), ("disc", "discnumber"), ("year", "date"), ("genre", "genre")]
EMBED_EXT = {".mp3", ".flac", ".m4a", ".mp4", ".aac", ".ogg", ".opus"}


def proposed_tags(it, overwrite=False):
    r = rec_of(it)
    out = {}
    if not r:
        return out
    for f, tk in FIELD_MAP:
        nv = r.get(f)
        if not nv:
            continue
        cur = getattr(it, f)
        if (not overwrite and cur and not mz.is_placeholder(cur)) or str(cur) == str(nv):
            continue
        out[tk] = f"{nv}/{r['tracktotal']}" if f == "track" and r.get("tracktotal") else str(nv)
    if out:
        if r.get("mbid"):
            out["musicbrainz_trackid"] = r["mbid"]
        if r.get("rel_id"):
            out["musicbrainz_albumid"] = r["rel_id"]
    return out


def apply_tag_values(it, tags):
    """Kopie van het item met de nieuwe tagwaarden (voor bestemmingsnamen)."""
    if not tags:
        return it
    ch = {}
    for f, tk in FIELD_MAP:
        if tk in tags:
            v = tags[tk]
            ch[f] = _num(v) if f in ("track", "disc") else v
    if "tracknumber" in tags and "/" in tags["tracknumber"]:
        ch["tracktotal"] = _num(tags["tracknumber"].split("/")[1])
    return dc_replace(it, **ch)


def quarantine_dest(src, qroot):
    p = os.path.abspath(src)
    drive, rest = os.path.splitdrive(p)
    drive = drive.replace(":", "").replace("\\", "_").replace("/", "_") or "root"
    return os.path.join(qroot, drive, rest.lstrip("\\/"))


def unique(dst, taken):
    base, ext = os.path.splitext(dst)
    cand, n = dst, 2
    while os.path.normcase(cand) in taken or os.path.exists(cand):
        cand = f"{base} ({n}){ext}"
        n += 1
    taken.add(os.path.normcase(cand))
    return cand


def build_plan(items, o, covers=None):
    """items: dict kind->list. o: opties. covers: muziekmap → hoesbestanden. Geeft lijst ops."""
    covers = covers or {}
    ops, taken = [], set()

    def deleting(it):
        return it.delete and o.get(f"dedupe_{it.kind}", True)

    kept = {k: [it for it in items[k] if not deleting(it)] for k in KINDS}
    healthy = [it for it in kept["audio"] if not it.broken]

    # 1 · tags aanvullen
    eff = {it.path: it for it in kept["audio"]}
    for it in healthy:
        tags = proposed_tags(it, o.get("overwrite_tags")) if o.get("write_tags") else {}
        if tags and it.ext in EMBED_EXT | {".wav", ".aiff", ".aif", ".wv", ".ape"}:
            e = apply_tag_values(it, tags)
            ops.append({"op": "tag", "src": it.path, "tags": tags, "kind": "audio",
                        "info": f"{e.artist} – {e.title}" + (f"  ({e.album})" if e.album else "")})
            eff[it.path] = e
        else:
            eff[it.path] = it

    # 2 · albumhoezen: lokaal, of downloaden via Cover Art Archive
    cover_for, fetch = {}, {}
    for it in healthy:
        c = best_cover(covers.get(os.path.normcase(os.path.dirname(it.path)), []))
        if c:
            cover_for[it.path] = c
        elif o.get("fetch_covers") and not it.has_art:
            r = rec_of(it)
            rel, rg = r.get("rel_id") or it.rel_id, r.get("rg_id") or it.rg_id
            if rel or rg:
                dst = str(APP_DIR / "covers" / f"{rel or rg}.jpg")
                if dst not in fetch:
                    fetch[dst] = {"op": "fetch_cover", "src": f"Cover Art Archive: {eff[it.path].album or rel}",
                                  "urls": mz.cover_urls(rel, rg), "dst": dst, "kind": "audio"}
                cover_for[it.path] = dst
    ops += list(fetch.values())
    if o.get("embed_art"):
        for it in healthy:
            if not it.has_art and it.path in cover_for and it.ext in EMBED_EXT:
                ops.append({"op": "embed", "src": it.path, "cover": cover_for[it.path], "kind": "audio"})

    # 3 · dubbele bestanden weg
    dmode = o["delete_mode"]
    for k in KINDS:
        for it in items[k]:
            if deleting(it):
                op = {"op": dmode, "src": it.path, "kind": k}
                if dmode == "quarantine":
                    op["dst"] = unique(quarantine_dest(it.path, o["quarantine_dir"]), taken)
                ops.append(op)

    # 4 · opnieuw indelen (slim: wat bij elkaar staat blijft bij elkaar)
    mode = o.get("org_mode", "move")
    stop_dirs = [o.get(f"org_{k}_dir") for k in KINDS if o.get(f"org_{k}_dir")]
    smart = o.get("smart_groups", True)
    coll = {}
    if smart:
        seq = defaultdict(int)
        pref = {}
        for k in ("image", "video"):
            for it in kept[k]:
                p = name_prefix(os.path.splitext(it.name)[0])
                pref[it.path] = p
                if p:
                    seq[(os.path.normcase(os.path.dirname(it.path)), p.lower())] += 1
        years = defaultdict(list)
        for k in ("image", "video"):
            for it in kept[k]:
                c = folder_collection(it, stop_dirs)
                if not c:
                    p = pref[it.path]
                    if p and seq[(os.path.normcase(os.path.dirname(it.path)), p.lower())] >= 3:
                        c = [p]
                coll[it.path] = c
                if c:
                    years[tuple(c)].append(item_date(it).year)
        archive = {key for key, ys in years.items() if len(ys) > 300 and max(ys) - min(ys) > 2}
        for pth, c in coll.items():
            if c and tuple(c) in archive:
                coll[pth] = []
    img_dirs = {os.path.normcase(os.path.dirname(it.path)) for it in kept["image"]}
    dest_of = {}
    for k in KINDS:
        if not o.get(f"org_{k}"):
            continue
        root = o[f"org_{k}_dir"]
        for it in kept[k]:
            if k == "audio":
                if o.get("org_audio_mp3_only") and it.ext != ".mp3":
                    continue
                dst = music_dest(eff[it.path], root, o.get("org_audio_pattern", "album"))
            elif k == "video":
                c = coll.get(it.path)
                if o.get("videos_with_photos", True) and o.get("org_image") and \
                        os.path.normcase(os.path.dirname(it.path)) in img_dirs and not show_dest(it, root):
                    dst = image_dest(it, o["org_image_dir"], c)
                else:
                    dst = video_dest(it, root, c)
            else:
                dst = image_dest(it, root, coll.get(it.path))
            if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(it.path)):
                continue
            dst = unique(dst, taken)
            dest_of[it.path] = dst
            ops.append({"op": mode, "src": it.path, "dst": dst, "kind": k})

    # 5 · hoezen meeverhuizen naar de nieuwe albummappen (als folder.jpg)
    if o.get("org_audio") and o.get("move_covers", True):
        by_src, real = defaultdict(set), {}
        for it in kept["audio"]:
            if it.path in dest_of:
                sd = os.path.normcase(os.path.dirname(it.path))
                by_src[sd].add(os.path.dirname(dest_of[it.path]))
                real[sd] = os.path.dirname(it.path)
        audio_in = defaultdict(list)
        for it in items["audio"]:
            audio_in[os.path.normcase(os.path.dirname(it.path))].append(it)
        fetched_to = {}
        for sd, dests in by_src.items():
            dests = sorted(dests)
            files = covers.get(sd, [])
            all_gone = mode == "move" and all(x.path in dest_of or deleting(x) for x in audio_in[sd])
            if files:
                main = best_cover(files)
                for di, d in enumerate(dests):
                    last = di == len(dests) - 1
                    for f in files:
                        name = os.path.basename(f)
                        if f == main and not re.match(r"^(folder|cover)\.", name, re.I):
                            name = "folder" + os.path.splitext(name)[1].lower()
                        sub = os.path.relpath(os.path.dirname(f), real[sd])
                        dst = os.path.join(d, name) if sub == "." else os.path.join(d, sub, name)
                        if os.path.normcase(dst) == os.path.normcase(f) or os.path.normcase(dst) in taken \
                                or os.path.exists(dst):
                            continue
                        taken.add(os.path.normcase(dst))
                        ops.append({"op": "move" if (all_gone and last) else "copy", "src": f, "dst": dst,
                                    "kind": "cover"})
            else:
                for it in kept["audio"]:
                    c = cover_for.get(it.path)
                    if it.path in dest_of and c and c.startswith(str(APP_DIR)):
                        d = os.path.dirname(dest_of[it.path])
                        if d not in fetched_to and not os.path.exists(os.path.join(d, "folder.jpg")):
                            fetched_to[d] = c
        for d, c in fetched_to.items():
            dst = os.path.join(d, "folder.jpg")
            if os.path.normcase(dst) not in taken:
                taken.add(os.path.normcase(dst))
                ops.append({"op": "copy", "src": c, "dst": dst, "kind": "cover"})
    return ops


OP_LABEL = {"trash": "Naar prullenbak", "quarantine": "Naar quarantaine", "delete": "Definitief verwijderen",
            "move": "Verplaatsen", "copy": "Kopiëren", "tag": "Tags aanvullen", "fetch_cover": "Hoes downloaden",
            "embed": "Hoes insluiten", "untag": "Tags terugzetten", "unembed": "Hoes verwijderen",
            "remove_copy": "Kopie verwijderen"}


class OpsWorker(QThread):
    prog = Signal(int, int, str)
    finished_ops = Signal(list, list, str)

    def __init__(self, ops, stop_dirs=(), remove_empty=True, undo=False, log_src=None):
        super().__init__()
        self.ops, self.stop_dirs, self.remove_empty = ops, stop_dirs, remove_empty
        self.undo, self.log_src, self.cancel = undo, log_src, False

    def run(self):
        done, errors, touched = [], [], set()
        stops = {os.path.normcase(os.path.abspath(d)) for d in self.stop_dirs}
        n = len(self.ops)
        for i, op in enumerate(self.ops):
            if self.cancel:
                break
            self.prog.emit(i, n, f"{OP_LABEL.get(op['op'], op['op'])}: {os.path.basename(op['src'])}")
            try:
                src = op["src"]
                if op["op"] == "trash":
                    if send2trash is None:
                        raise RuntimeError("send2trash ontbreekt")
                    send2trash(src)
                elif op["op"] == "delete":
                    os.remove(src)
                elif op["op"] in ("move", "quarantine", "copy"):
                    dst = op["dst"]
                    if os.path.exists(dst):
                        dst = unique(dst, set())
                        op = {**op, "dst": dst}
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if op["op"] == "copy":
                        shutil.copy2(src, dst)
                    else:
                        shutil.move(src, dst)
                elif op["op"] == "remove_copy":
                    os.remove(src)
                elif op["op"] == "tag":
                    op = {**op, "old": mz.write_tags(src, op["tags"])}
                elif op["op"] == "untag":
                    mz.restore_tags(src, op["old"])
                elif op["op"] == "fetch_cover":
                    if not os.path.exists(op["dst"]):
                        mz.fetch_cover(op["urls"], op["dst"])
                elif op["op"] == "embed":
                    if not os.path.exists(op["cover"]):
                        raise RuntimeError("hoesafbeelding niet beschikbaar")
                    prev = mz.get_art(src)
                    if prev:
                        bk = APP_DIR / "hoes_backup" / (hashlib.sha1(prev[0]).hexdigest() + ".jpg")
                        bk.parent.mkdir(parents=True, exist_ok=True)
                        bk.write_bytes(prev[0])
                        op = {**op, "backup": str(bk)}
                    mz.embed_art(src, op["cover"])
                elif op["op"] == "unembed":
                    mz.remove_art(src)
                    if op.get("backup") and os.path.exists(op["backup"]):
                        mz.embed_art(src, op["backup"])
                done.append(op)
                if op["op"] in ("trash", "delete", "move", "quarantine", "remove_copy"):
                    touched.add(os.path.dirname(src))
            except Exception as e:
                errors.append((op, str(e)))
        if self.remove_empty:
            for d in sorted(touched, key=len, reverse=True):
                cur = d
                while cur and os.path.normcase(os.path.abspath(cur)) not in stops:
                    parent = os.path.dirname(cur)
                    if parent == cur:
                        break
                    try:
                        if os.listdir(cur):
                            break
                        os.rmdir(cur)
                    except OSError:
                        break
                    cur = parent
        log = ""
        if self.undo and self.log_src:
            try:
                os.replace(self.log_src, self.log_src.replace(".json", ".ongedaan.json"))
            except OSError:
                pass
        elif done:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            log = str(LOG_DIR / f"opruiming_{datetime.datetime.now():%Y%m%d_%H%M%S}.json")
            with open(log, "w", encoding="utf-8") as f:
                json.dump({"tijd": datetime.datetime.now().isoformat(), "ops": done}, f, indent=1, ensure_ascii=False)
        self.prog.emit(n, n, "Klaar")
        self.finished_ops.emit(done, errors, log)



# ═════════════════════════════════════════════════════════════════════════════
#  GUI
# ═════════════════════════════════════════════════════════════════════════════
class ScanWorker(QThread):
    prog = Signal(int, int, str)
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, roots, opts):
        super().__init__()
        self.roots, self.opts, self.cancel = roots, opts, False

    def run(self):
        try:
            r = scan_core(self.roots, self.opts, lambda a, b, m: self.prog.emit(a, b, m), lambda: self.cancel)
            self.result.emit(r)
        except Exception as e:
            import traceback
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


GREEN, RED, GREY, BLUE, AMBER = QColor("#5fd38d"), QColor("#ff7b7b"), QColor("#9aa4b2"), QColor("#7fb2ff"), QColor("#ffcc66")


class FuncWorker(QThread):
    """Draait fn(progress, cancelled) op de achtergrond."""
    prog = Signal(int, int, str)
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.cancel = fn, False

    def run(self):
        try:
            self.result.emit(self.fn(lambda a, b, m: self.prog.emit(a, b, m), lambda: self.cancel))
        except Exception as e:
            import traceback
            self.failed.emit(f"{e}\n\n{traceback.format_exc()[-1500:]}")


VIEWS = {"audio": [("dup", "Dubbele bestanden"), ("albums", "Albums: ontbrekend / kapot"), ("tags", "Zonder (volledige) tags"),
                   ("broken", "Kapotte bestanden"), ("all", "Alle bestanden")],
         "video": [("dup", "Dubbele bestanden"), ("broken", "Kapotte bestanden"), ("all", "Alle bestanden")],
         "image": [("dup", "Dubbele bestanden"), ("broken", "Kapotte bestanden"), ("all", "Alle bestanden")]}
MAX_ROWS = 20000


TAG_FIELDS = [("artist", "Artiest"), ("title", "Titel"), ("album", "Album"), ("albumartist", "Albumartiest"),
              ("track", "Track"), ("disc", "Disc"), ("year", "Jaar"), ("genre", "Genre")]
TAG_KEY = dict(FIELD_MAP)
DIFF = "‹verschillend›"


class TagEditor(QWidget):
    save = Signal(list)

    def __init__(self):
        super().__init__()
        self.items, self.init, self.cover = [], {}, None
        g = QGridLayout(self)
        g.setContentsMargins(4, 4, 4, 4)
        self.ed = {}
        for r, (f, lbl) in enumerate(TAG_FIELDS):
            e = QLineEdit()
            if f in ("track", "disc", "year"):
                e.setMaximumWidth(90)
            self.ed[f] = e
            g.addWidget(QLabel(lbl), r, 0)
            g.addWidget(e, r, 1)
        r = len(TAG_FIELDS)
        self.thumb = QLabel("geen hoes")
        self.thumb.setFixedSize(110, 110)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("background:#11151c;border-radius:6px;color:#5c6672")
        bc = QPushButton("Hoes kiezen…")
        bc.clicked.connect(self.pick_cover)
        hb = QVBoxLayout()
        hb.addWidget(bc)
        hb.addStretch()
        g.addWidget(self.thumb, r, 0)
        g.addLayout(hb, r, 1)
        self.brec = QPushButton("← Herkenning invullen")
        self.brec.clicked.connect(self.fill_rec)
        self.bsave = QPushButton("💾 Opslaan in bestand")
        self.bsave.setObjectName("primary")
        self.bsave.clicked.connect(self.do_save)
        brst = QPushButton("Herstel")
        brst.clicked.connect(lambda: self.load(self.items))
        g.addWidget(self.brec, r + 1, 0, 1, 2)
        h2 = QHBoxLayout()
        h2.addWidget(brst)
        h2.addWidget(self.bsave, 1)
        g.addLayout(h2, r + 2, 0, 1, 2)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#9aa4b2")
        g.addWidget(self.note, r + 3, 0, 1, 2)
        g.setRowStretch(r + 4, 1)
        self.load([])

    def load(self, items):
        self.items, self.cover = [it for it in items if it.kind == "audio"], None
        n = len(self.items)
        self.setEnabled(n > 0)
        for f, _ in TAG_FIELDS:
            vals = {str(getattr(it, f) or "") for it in self.items}
            v = vals.pop() if len(vals) == 1 else ""
            if v == "0":
                v = ""
            e = self.ed[f]
            e.setText(v)
            e.setPlaceholderText(DIFF if len(vals) >= 1 else "")
            e.setEnabled(not (n > 1 and f in ("title", "track")))
            self.init[f] = v
        art = mz.get_art(self.items[0].path) if n == 1 else None
        if art:
            pm = QPixmap()
            pm.loadFromData(art[0])
            self.thumb.setPixmap(pm.scaled(110, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.thumb.setPixmap(QPixmap())
            self.thumb.setText("geen hoes" if n <= 1 else f"{n} nummers")
        self.brec.setEnabled(any(it.rec for it in self.items))
        self.note.setText("" if n <= 1 else f"{n} nummers geselecteerd — alleen velden die je wijzigt worden aangepast.")

    def fill_rec(self):
        recs = [rec_of(it) for it in self.items if it.rec]
        if not recs:
            return
        for f, _ in TAG_FIELDS:
            vals = {str(r.get(f, "")) for r in recs if r.get(f)}
            if len(vals) == 1 and self.ed[f].isEnabled():
                self.ed[f].setText(vals.pop())

    def pick_cover(self):
        p, _ = QFileDialog.getOpenFileName(self, "Albumhoes kiezen", "", "Afbeeldingen (*.jpg *.jpeg *.png *.webp *.bmp)")
        if p:
            self.cover = p
            self.thumb.setPixmap(QPixmap(p).scaled(110, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def do_save(self):
        changed = {f: self.ed[f].text().strip() for f, _ in TAG_FIELDS
                   if self.ed[f].isEnabled() and self.ed[f].text().strip() != self.init[f]}
        ops = []
        for it in self.items:
            if it.ext not in EMBED_EXT | {".wav", ".aiff", ".aif", ".wv", ".ape"}:
                continue
            tags = {}
            for f, v in changed.items():
                if f in ("track", "disc") and v and not v.split("/")[0].isdigit():
                    QMessageBox.warning(self, APP_NAME, f"{dict(TAG_FIELDS)[f]} moet een getal zijn.")
                    return
                tags[TAG_KEY[f]] = v
            if tags:
                e = apply_tag_values(it, {k: v for k, v in tags.items() if v})
                ops.append({"op": "tag", "src": it.path, "tags": tags, "kind": "audio",
                            "info": f"{e.artist} – {e.title}"})
            if self.cover and it.ext in EMBED_EXT:
                ops.append({"op": "embed", "src": it.path, "cover": self.cover, "kind": "audio"})
        if not ops:
            self.note.setText("Niets gewijzigd.")
            return
        self.save.emit(ops)


class RecApplyDialog(QDialog):
    def __init__(self, parent, its):
        super().__init__(parent)
        self.setWindowTitle("Herkende tags opslaan")
        self.resize(1150, 640)
        self.its, self.ops = its, []
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Controleer de herkenning. Aangevinkte nummers krijgen de nieuwe tags direct in het bestand "
                           "(terugdraaien kan met 'Laatste opruiming ongedaan maken')."))
        self.t = QTableWidget(len(its), 4)
        self.t.setHorizontalHeaderLabels(["Bestand", "Nu", "Wordt", "Zekerheid"])
        hh = self.t.horizontalHeader()
        for c, mode in enumerate((QHeaderView.Interactive, QHeaderView.Stretch, QHeaderView.Stretch, QHeaderView.ResizeToContents)):
            hh.setSectionResizeMode(c, mode)
        self.t.setColumnWidth(0, 260)
        self.t.verticalHeader().hide()
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for r, it in enumerate(its):
            rc = rec_of(it)
            c = QTableWidgetItem(it.name)
            c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
            c.setCheckState(Qt.Checked if rc.get("score", 0) >= 0.75 else Qt.Unchecked)
            c.setToolTip(it.path)
            self.t.setItem(r, 0, c)
            now = f"{it.artist or '—'} – {it.title or '—'}" + (f"  ({it.album})" if it.album else "")
            new = f"{rc.get('artist', '')} – {rc.get('title', '')}" + (f"  ({rc.get('album')}"
                                                                         + (f", {rc['year']}" if rc.get("year") else "") + ")" if rc.get("album") else "")
            self.t.setItem(r, 1, QTableWidgetItem(now))
            ni = QTableWidgetItem(new)
            ni.setForeground(QBrush(BLUE))
            self.t.setItem(r, 2, ni)
            sc = QTableWidgetItem(f"{int(rc.get('score', 0) * 100)}%")
            sc.setForeground(QBrush(GREEN if rc.get("score", 0) >= 0.85 else AMBER))
            self.t.setItem(r, 3, sc)
        v.addWidget(self.t, 1)
        hb = QHBoxLayout()
        self.over = QCheckBox("Bestaande tags overschrijven")
        self.over.setChecked(True)
        self.over.setToolTip("Uit: alleen lege velden en nep-tags (Unknown Artist, Track 01…) worden aangevuld")
        self.cov = QCheckBox("Ontbrekende hoes downloaden en insluiten")
        self.cov.setChecked(True)
        ba = QPushButton("Alles aan")
        ba.clicked.connect(lambda: [self.t.item(r, 0).setCheckState(Qt.Checked) for r in range(self.t.rowCount())])
        bn = QPushButton("Alles uit")
        bn.clicked.connect(lambda: [self.t.item(r, 0).setCheckState(Qt.Unchecked) for r in range(self.t.rowCount())])
        bok = QPushButton("💾 Opslaan in bestanden")
        bok.setObjectName("primary")
        bok.clicked.connect(self.build)
        bc = QPushButton("Annuleren")
        bc.clicked.connect(self.reject)
        for w in (self.over, self.cov, ba, bn):
            hb.addWidget(w)
        hb.addStretch()
        hb.addWidget(bc)
        hb.addWidget(bok)
        v.addLayout(hb)

    def build(self):
        ops, fetch, embeds = [], {}, []
        for r, it in enumerate(self.its):
            if self.t.item(r, 0).checkState() != Qt.Checked:
                continue
            tags = proposed_tags(it, self.over.isChecked())
            if tags and it.ext in EMBED_EXT | {".wav", ".aiff", ".aif", ".wv", ".ape"}:
                e = apply_tag_values(it, tags)
                ops.append({"op": "tag", "src": it.path, "tags": tags, "kind": "audio", "info": f"{e.artist} – {e.title}"})
            rc = rec_of(it)
            if self.cov.isChecked() and not it.has_art and it.ext in EMBED_EXT and (rc.get("rel_id") or rc.get("rg_id")):
                dst = str(APP_DIR / "covers" / f"{rc.get('rel_id') or rc.get('rg_id')}.jpg")
                fetch.setdefault(dst, {"op": "fetch_cover", "src": f"Cover Art Archive: {rc.get('album', '')}",
                                       "urls": mz.cover_urls(rc.get("rel_id", ""), rc.get("rg_id", "")), "dst": dst,
                                       "kind": "audio"})
                embeds.append({"op": "embed", "src": it.path, "cover": dst, "kind": "audio"})
        self.ops = ops + list(fetch.values()) + embeds
        if not self.ops:
            QMessageBox.information(self, APP_NAME, "Niets te wijzigen: de tags zijn al gelijk.")
            return
        self.accept()


class MediaTab(QWidget):
    changed = Signal()
    recognize = Signal(list)
    tracklists = Signal(list)
    applyRec = Signal(list)
    saveTags = Signal(list)

    def __init__(self, kind):
        super().__init__()
        self.kind, self.items, self.groups, self.tl = kind, [], [], {}
        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.view = QComboBox()
        for key, lbl in VIEWS[kind]:
            self.view.addItem(lbl, key)
        self.view.currentIndexChanged.connect(self.populate)
        self.view.currentIndexChanged.connect(lambda *_: hasattr(self, "loose") and
                                              self.loose.setVisible(self.view.currentData() == "albums"))
        self.search = QLineEdit(placeholderText="Zoek op naam, artiest, album, map…")
        self.search.setMinimumWidth(240)
        self.search.textChanged.connect(self.apply_filter)
        b1 = QPushButton("★ Beste bewaren")
        b1.setToolTip("In elke groep dubbelen: beste versie bewaren, de rest markeren")
        b1.clicked.connect(self.select_auto)
        b2 = QPushButton("Niets verwijderen")
        b2.clicked.connect(self.select_none)
        bar.addWidget(self.view)
        bar.addWidget(self.search, 2)
        if kind == "audio":
            self.brec = QPushButton("🎧 Nummers herkennen")
            m = QMenu(self)
            m.addAction("Nummers zonder (volledige) tags", lambda: self.recognize.emit(
                [it for it in self.items if needs_recognition(it) and not it.broken]))
            m.addAction("Alle nummers (ook al getagde)", lambda: self.recognize.emit(
                [it for it in self.items if not it.broken]))
            m.addAction("Alleen het geselecteerde nummer", self._rec_selected)
            self.brec.setMenu(m)
            bar.addWidget(self.brec)
            bsr = QPushButton("💾 Herkenning opslaan…")
            bsr.setToolTip("Herkende tags (blauw) bekijken en direct in de bestanden opslaan")
            bsr.clicked.connect(lambda: self.applyRec.emit([it for it in (self.selected_items() or self.items) if it.rec]))
            bar.addWidget(bsr)
            self.btl = QPushButton("📋 Tracklijsten ophalen")
            self.btl.setToolTip("Haalt bij MusicBrainz de volledige tracklijst op van albums die herkend zijn,\n"
                                "zodat je ziet welke nummers precies ontbreken (met titel).")
            self.btl.clicked.connect(lambda: self.tracklists.emit(
                [a["rel_id"] for a in album_report(self.items, self.tl) if a["rel_id"]]))
            bar.addWidget(self.btl)
            self.loose = QCheckBox("ook losse nummers")
            self.loose.setToolTip("Toon ook albums waarvan je maar enkele nummers hebt")
            self.loose.toggled.connect(self.populate)
            self.loose.setVisible(False)
            bar.addWidget(self.loose)
        bar.addWidget(b1)
        bar.addWidget(b2)
        v.addLayout(bar)
        self.stats = QLabel()
        self.stats.setStyleSheet("color:#9aa4b2")
        v.addWidget(self.stats)

        split = QSplitter(Qt.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Verwijderen? / Bestand", "Kwaliteit", "Details", "Grootte", "Gewijzigd", "Map"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection if kind == "audio"
                                   else QAbstractItemView.SingleSelection)
        self.tree.itemSelectionChanged.connect(self.on_selection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.menu)
        self.tree.itemChanged.connect(self.on_check)
        self.tree.itemDoubleClicked.connect(lambda i, c: self._item(i) and open_path(self._item(i).path))
        self.tree.currentItemChanged.connect(self.on_current)
        self.empty = ui.EmptyState(self.tree.viewport(), "folder_search", "Klik op Scannen om dubbele bestanden te zoeken…")
        h = self.tree.header()
        for c, w in enumerate((330, 290, 300, 80, 95, 300)):
            h.resizeSection(c, w)
        split.addWidget(self.tree)

        side = QFrame()
        side.setMinimumWidth(250)
        sv = QVBoxLayout(side)
        self.preview = QLabel()
        self.preview.setObjectName("preview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(150)
        self.info = QLabel()
        self.info.setContentsMargins(10, 8, 10, 8)
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.setAlignment(Qt.AlignTop)
        sv.addWidget(self.preview)
        if kind == "audio":
            self.side = QTabWidget()
            self.side.addTab(self.info, "Info")
            self.editor = TagEditor()
            self.editor.save.connect(self.saveTags.emit)
            from PySide6.QtWidgets import QScrollArea
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.NoFrame)
            sc.setWidget(self.editor)
            sc.setStyleSheet("QScrollArea{background:transparent} QScrollArea > QWidget > QWidget{background:transparent}")
            self.side.addTab(sc, "✎ Tags bewerken")
            sv.addWidget(self.side, 1)
        else:
            sv.addWidget(self.info, 1)
        split.addWidget(side)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_shown", False):
            self._shown = True
            self.on_current(None, None)
            self.empty.setVisible(self.tree.topLevelItemCount() == 0)

    def selected_items(self):
        return [x for x in (self._item(t) for t in self.tree.selectedItems()) if x]

    def reselect(self, its):
        ids = {id(x) for x in its}
        if not ids:
            return
        self.tree.blockSignals(True)
        first = None
        for k in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(k)
            for ti in [gi] + [gi.child(c) for c in range(gi.childCount())]:
                it = self._item(ti)
                if it is not None and id(it) in ids:
                    ti.setSelected(True)
                    first = first or ti
        self.tree.blockSignals(False)
        if first:
            self.tree.scrollToItem(first)
        self.on_selection()

    def on_selection(self):
        if self.kind == "audio":
            self.editor.load(self.selected_items())

    def _rec_selected(self):
        it = self._item(self.tree.currentItem())
        if it:
            self.recognize.emit([it])

    # — data —
    def set_data(self, items, groups, tl=None):
        self.items, self.groups = items, groups
        if tl is not None:
            self.tl = tl
        self.populate()

    def _file_row(self, i):
        it = self.items[i]
        r = rec_of(it)
        details = detail_text(it)
        if r and self.kind == "audio":
            details = f"→ {r.get('artist', '')} – {r.get('title', '')}" + (f"  ({r['album']})" if r.get("album") else "")
        elif it.rec_status and not r:
            details = f"{details}   [{it.rec_status}]".strip()
        qual = ("★ BESTE  " if it.best else "") + quality_text(it)
        if it.broken:
            qual = "⚠ KAPOT  " + qual
        ci = QTreeWidgetItem([it.name, qual, details, fmt_size(it.size),
                              datetime.datetime.fromtimestamp(it.mtime).strftime("%Y-%m-%d"),
                              os.path.dirname(it.path)])
        ci.setData(0, Qt.UserRole, i)
        ci.setFlags(ci.flags() | Qt.ItemIsUserCheckable)
        ci.setCheckState(0, Qt.Checked if it.delete else Qt.Unchecked)
        ci.setToolTip(0, it.path)
        ci.setToolTip(5, it.path)
        if it.broken:
            ci.setToolTip(1, it.broken)
        if r:
            ci.setForeground(2, QBrush(BLUE))
            ci.setToolTip(2, f"Herkend via AcoustID/MusicBrainz ({int(r.get('score', 0) * 100)}%). "
                             "Wordt opgeslagen bij Opruimen als 'Herkende tags opslaan' aan staat.")
        self._style(ci, it)
        return ci

    def _group_row(self, texts, bold=True, color=None):
        gi = QTreeWidgetItem(texts)
        f = QFont()
        f.setBold(bold)
        gi.setFont(0, f)
        gi.setData(0, Qt.UserRole, -1)
        gi.setFlags(gi.flags() & ~Qt.ItemIsUserCheckable)
        if color:
            gi.setForeground(0, QBrush(color))
        return gi

    def populate(self, *_):
        t = self.tree
        mode = self.view.currentData()
        t.blockSignals(True)
        t.setUpdatesEnabled(False)
        t.clear()
        idx = {id(it): i for i, it in enumerate(self.items)}
        if mode == "dup":
            for gid, g in enumerate(self.groups):
                exact = len({self.items[i].fhash for i in g}) == 1 and self.items[g[0]].fhash
                waste = sum(self.items[i].size for i in g) - max(self.items[i].size for i in g)
                gi = self._group_row([f"Groep {gid + 1} · {len(g)} bestanden", "identiek" if exact else "vergelijkbaar",
                                      "", f"−{fmt_size(waste)}", "", ""])
                gi.setForeground(1, QBrush(GREY))
                for i in g:
                    gi.addChild(self._file_row(i))
                t.addTopLevelItem(gi)
                gi.setExpanded(True)
        elif mode == "albums":
            show_loose = self.loose.isChecked()
            for a in album_report(self.items, self.tl):
                if not (a["missing"] or a["broken"]) or (a["loose"] and not show_loose and not a["broken"]):
                    continue
                parts = [f"{a['present']}/{a['total'] or '?'} aanwezig"]
                if a["missing"]:
                    parts.append(f"mist {len(a['missing'])}")
                if a["broken"]:
                    parts.append(f"{len(a['broken'])} kapot")
                gi = self._group_row([f"{a['artist']} – {a['album']}" + (f" ({a['year']})" if a["year"] else ""),
                                      " · ".join(parts), "Tip: 💿 CD digitaliseren rip alleen deze nummers" if a["missing"] else "",
                                      "", "", ""], color=AMBER if a["missing"] else RED)
                rows = [(m["disc"], m["track"], None, m) for m in a["missing"]] + \
                       [(x.disc or 1, x.track, x, None) for x in a["items"]]
                for disc, tr, it, miss in sorted(rows, key=lambda r: (r[0], r[1], r[2] is not None)):
                    if it is not None:
                        gi.addChild(self._file_row(idx[id(it)]))
                    else:
                        lbl = f"{'%d-' % disc if disc > 1 else ''}{tr:02d}  {miss['title'] or '(titel onbekend)'}"
                        ci = self._group_row([f"✗ {lbl}", "ONTBREEKT", fmt_dur(miss["length"]) if miss["length"] else "",
                                              "", "", ""], bold=False, color=AMBER)
                        ci.setForeground(1, QBrush(AMBER))
                        gi.addChild(ci)
                t.addTopLevelItem(gi)
                gi.setExpanded(True)
        else:
            sel = {"all": lambda it: True, "broken": lambda it: bool(it.broken),
                   "tags": lambda it: needs_recognition(it) or bool(it.rec)}[mode]
            rows = [i for i, it in enumerate(self.items) if sel(it)]
            rows.sort(key=lambda i: self.items[i].path.lower())
            for i in rows[:MAX_ROWS]:
                t.addTopLevelItem(self._file_row(i))
            if len(rows) > MAX_ROWS:
                t.addTopLevelItem(self._group_row([f"… nog {len(rows) - MAX_ROWS} bestanden (gebruik zoeken)", "", "", "", "", ""]))
        t.setUpdatesEnabled(True)
        if not self.items:
            self.empty.setText("Klik op Scannen om dubbele bestanden te zoeken…")
        else:
            self.empty.setText({"dup": "Geen dubbele bestanden gevonden.", "albums": "Alle albums zijn compleet.",
                                "broken": "Geen kapotte bestanden gevonden.", "tags": "Alle nummers hebben tags.",
                                "all": "Geen bestanden."}.get(mode, ""))
        self.empty.setVisible(t.topLevelItemCount() == 0)
        t.blockSignals(False)
        self.apply_filter()
        self.update_stats()

    def _style(self, ci, it):
        if it.best:
            ci.setForeground(1, QBrush(GREEN))
        if it.broken:
            ci.setForeground(1, QBrush(RED))
        ci.setForeground(0, QBrush(RED if it.delete else QColor("#e6e9ef")))

    def _item(self, ti):
        i = ti.data(0, Qt.UserRole) if ti else -1
        return self.items[i] if i is not None and i >= 0 else None

    def on_check(self, ti, col):
        it = self._item(ti)
        if it is None or col != 0:
            return
        want = ti.checkState(0) == Qt.Checked
        if want and it.group >= 0:
            others = [x for x in self.items if x.group == it.group and x is not it]
            if others and all(o.delete for o in others):
                self.tree.blockSignals(True)
                ti.setCheckState(0, Qt.Unchecked)
                self.tree.blockSignals(False)
                QMessageBox.information(self, APP_NAME, "Minstens één exemplaar per groep blijft altijd bewaard.")
                return
        it.delete = want
        self._style(ti, it)
        self.update_stats()

    def keep_only(self, it):
        for x in self.items:
            if x.group == it.group:
                x.delete = x is not it
        self.populate()

    def select_auto(self):
        for it in self.items:
            if it.group >= 0:
                it.delete = not it.best
        self.populate()

    def select_none(self):
        for it in self.items:
            it.delete = False
        self.populate()

    def apply_filter(self):
        q = self.search.text().lower().strip()

        def match(ti):
            it = self._item(ti)
            if it is None:
                return q in ti.text(0).lower()
            return q in it.path.lower() or q in f"{it.artist} {it.title} {it.album} {it.rec}".lower()

        for k in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(k)
            hit = not q or match(gi) or any(match(gi.child(c)) for c in range(gi.childCount()))
            gi.setHidden(not hit)

    def update_stats(self):
        dl = [it for it in self.items if it.delete]
        dup = sum(len(g) for g in self.groups)
        br = sum(1 for it in self.items if it.broken)
        extra = f" · {br} kapot" if br else ""
        if self.kind == "audio":
            rec = sum(1 for it in self.items if it.rec)
            nt = sum(1 for it in self.items if needs_recognition(it))
            extra += f" · {nt} zonder volledige tags · {rec} herkend"
        self.stats.setText(f"{len(self.items)} bestanden · {len(self.groups)} groepen dubbele ({dup} bestanden){extra} · "
                           f"{len(dl)} gemarkeerd om te verwijderen → {fmt_size(sum(i.size for i in dl))} vrij")
        self.changed.emit()

    def menu(self, pos):
        ti = self.tree.itemAt(pos)
        it = self._item(ti)
        if not it:
            return
        m = QMenu(self)
        m.addAction("▶ Openen", lambda: open_path(it.path))
        m.addAction("📂 Toon in map", lambda: reveal(it.path))
        m.addSeparator()
        if it.group >= 0:
            m.addAction("★ Bewaar alléén deze versie", lambda: self.keep_only(it))
        if self.kind == "audio":
            m.addAction("🎧 Dit nummer herkennen", lambda: self.recognize.emit([it]))
            if it.rec:
                m.addAction("✗ Herkenning negeren", lambda: (setattr(it, "rec", ""), setattr(it, "rec_status", "genegeerd"),
                                                           self.populate()))
        m.addAction("Pad kopiëren", lambda: QApplication.clipboard().setText(it.path))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def on_current(self, ti, _prev):
        it = self._item(ti)
        if not it:
            self.preview.setPixmap(ui.placeholder({"audio": "music", "video": "play"}.get(self.kind, "image"),
                                                  "Selecteer een bestand"))
            self.info.setText(ui.info_table([(k, "-") for k in ("Bestandsnaam", "Grootte", "Gewijzigd", "Locatie", "Type")]))
            return
        pm = QPixmap()
        if it.kind == "image" and it.ext not in RAW_EXT:
            pm = QPixmap(it.path)
        elif it.kind == "audio":
            c = best_cover(MAIN.covers.get(os.path.normcase(os.path.dirname(it.path)), [])) if MAIN else None
            if c:
                pm = QPixmap(c)
            else:
                art = mz.get_art(it.path)
                if art:
                    pm.loadFromData(art[0])
        if not pm.isNull():
            self.preview.setPixmap(pm.scaled(max(120, self.preview.width() - 16), 250, Qt.KeepAspectRatio,
                                             Qt.SmoothTransformation))
        else:
            self.preview.setPixmap(ui.placeholder({"audio": "music", "video": "play"}.get(it.kind, "image"),
                                                  "Geen voorbeeld"))
        typ = {"audio": "Geluid", "video": "Video", "image": "Afbeelding"}[it.kind] + f" ({it.ext[1:].upper()})"
        rows = [("Bestandsnaam", it.name), ("Grootte", fmt_size(it.size)),
                ("Gewijzigd", datetime.datetime.fromtimestamp(it.mtime).strftime("%Y-%m-%d %H:%M")),
                ("Locatie", os.path.dirname(it.path)), ("Type", typ),
                ("Kwaliteit", quality_text(it) + (f"  <span style='color:{ui.GREEN}'>★ beste</span>" if it.best else "")),
                ("Score", f"{it.score:g}")]
        if it.broken:
            rows.append(("Probleem", f"<span style='color:{ui.RED}'>{it.broken}</span>"))
        if it.kind == "audio":
            rows += [("Artiest", it.artist), ("Album", it.album), ("Titel", it.title),
                     ("Track", f"{it.track}" + (f"/{it.tracktotal}" if it.tracktotal else "") if it.track else ""),
                     ("Jaar", it.year), ("Duur", fmt_dur(it.duration)),
                     ("Hoes", "ingesloten" if it.has_art else "niet ingesloten")]
            r = rec_of(it)
            if r:
                rows.append(("Herkend", f"<span style='color:#7fb2ff'>{r.get('artist', '')} – {r.get('title', '')}<br>"
                                        f"{r.get('album', '')} {('(' + r['year'] + ')') if r.get('year') else ''} · "
                                        f"{int(r.get('score', 0) * 100)}%</span>"))
            elif it.rec_status:
                rows.append(("Herkenning", it.rec_status))
        elif it.kind == "video":
            rows += [("Duur", fmt_dur(it.duration))]
        rows.append(("Datum (sortering)", item_date(it).strftime("%Y-%m-%d")))
        if it.error:
            rows.append(("Let op", it.error))
        self.info.setText(ui.info_table([(k, v) for k, v in rows if v not in ("", None)]))

MAIN = None


class CleanupDialog(QDialog):
    def __init__(self, parent, items, settings, covers=None):
        super().__init__(parent)
        self.setWindowTitle("Opruimen en opnieuw indelen")
        self.resize(1100, 820)
        self.items, self.s, self.ops, self.covers = items, settings, [], covers or {}
        v = QVBoxLayout(self)

        g1 = QGroupBox("1 · Dubbele bestanden (gemarkeerd in de tabs)")
        l1 = QGridLayout(g1)
        self.r_trash = QRadioButton("Naar de Prullenbak (aanbevolen, terug te zetten)")
        self.r_quar = QRadioButton("Verplaatsen naar quarantainemap:")
        self.r_del = QRadioButton("Definitief verwijderen (niet terug te halen!)")
        self.r_del.setStyleSheet("color:#ff7b7b")
        bg = QButtonGroup(self)
        for r in (self.r_trash, self.r_quar, self.r_del):
            bg.addButton(r)
        if send2trash is None:
            self.r_trash.setEnabled(False)
            self.r_trash.setText("Naar de Prullenbak (installeer 'send2trash')")
        {"trash": self.r_trash, "quarantine": self.r_quar, "delete": self.r_del}.get(
            settings.get("delete_mode", "trash" if send2trash else "quarantine"), self.r_quar).setChecked(True)
        self.q_dir = self._dir_edit(settings.get("quarantine_dir", str(Path.home() / "MediaSorteer_Quarantaine")))
        l1.addWidget(self.r_trash, 0, 0, 1, 3)
        l1.addWidget(self.r_quar, 1, 0)
        l1.addLayout(self.q_dir[0], 1, 1, 1, 2)
        l1.addWidget(self.r_del, 2, 0, 1, 3)
        self.dd = {}
        hb = QHBoxLayout()
        hb.addWidget(QLabel("Toepassen op:"))
        for k in KINDS:
            n = sum(1 for it in items[k] if it.delete)
            c = QCheckBox(f"{KIND_LABEL[k]} ({n})")
            c.setChecked(settings.get(f"dedupe_{k}", True))
            self.dd[k] = c
            hb.addWidget(c)
        hb.addStretch()
        l1.addLayout(hb, 3, 0, 1, 3)
        v.addWidget(g1)

        g2 = QGroupBox("2 · Opnieuw indelen in overzichtelijke mappen")
        l2 = QGridLayout(g2)
        self.org, self.org_dir = {}, {}
        defaults = {"audio": Path.home() / "Music", "video": Path.home() / "Videos", "image": Path.home() / "Pictures"}
        desc = {"audio": "Muziek", "video": "Video's", "image": "Foto's / afbeeldingen"}
        for r, k in enumerate(KINDS):
            c = QCheckBox(desc[k] + " →")
            c.setChecked(settings.get(f"org_{k}", k != "image"))
            self.org[k] = c
            self.org_dir[k] = self._dir_edit(settings.get(f"org_{k}_dir", str(defaults[k])))
            l2.addWidget(c, r, 0)
            l2.addLayout(self.org_dir[k][0], r, 1)
        self.pattern = QComboBox()
        self.pattern.addItem("Artiest / Album (Jaar) / 01 - Titel", "album")
        self.pattern.addItem("Artiest / Titel", "artist")
        self.pattern.addItem("Genre / Artiest / Album / 01 - Titel", "genre")
        self.pattern.setCurrentIndex(max(0, self.pattern.findData(settings.get("org_audio_pattern", "album"))))
        self.mp3only = QCheckBox("Alleen MP3-bestanden")
        self.mp3only.setChecked(settings.get("org_audio_mp3_only", False))
        hb2 = QHBoxLayout()
        hb2.addWidget(QLabel("Muziekindeling:"))
        hb2.addWidget(self.pattern)
        hb2.addWidget(self.mp3only)
        hb2.addStretch()
        l2.addLayout(hb2, 3, 0, 1, 2)
        l2.addWidget(QLabel("<span style='color:#9aa4b2'>Video: <b>Series/Naam/Seizoen 01</b>, <b>Films/Titel (Jaar)</b>, "
                            "<b>Collecties/&lt;mapnaam&gt;</b>, overige → <b>Eigen video's/Jaar/Jaar-Maand</b>.  "
                            "Foto's: <b>Albums/&lt;mapnaam&gt;</b> of <b>Op datum/Jaar/Jaar-Maand</b>.</span>"), 4, 0, 1, 2)
        self.smart = QCheckBox("Slim groeperen: wat nu bij elkaar staat (mapnaam of naamreeks) blijft bij elkaar → Albums/<naam>")
        self.smart.setChecked(settings.get("smart_groups", True))
        self.vwp = QCheckBox("Video's die tussen foto's staan bij de foto's houden")
        self.vwp.setChecked(settings.get("videos_with_photos", True))
        hb6 = QHBoxLayout()
        hb6.addWidget(self.smart)
        hb6.addWidget(self.vwp)
        hb6.addStretch()
        l2.addLayout(hb6, 6, 0, 1, 2)
        self.r_move = QRadioButton("Verplaatsen")
        self.r_copy = QRadioButton("Kopiëren (origineel blijft staan)")
        (self.r_copy if settings.get("org_mode") == "copy" else self.r_move).setChecked(True)
        self.rm_empty = QCheckBox("Lege mappen opruimen na verplaatsen")
        self.rm_empty.setChecked(settings.get("remove_empty", True))
        hb3 = QHBoxLayout()
        for w in (self.r_move, self.r_copy, self.rm_empty):
            hb3.addWidget(w)
        hb3.addStretch()
        l2.addLayout(hb3, 5, 0, 1, 2)
        v.addWidget(g2)

        g3 = QGroupBox("3 · Muziek: tags en albumhoezen")
        l3 = QHBoxLayout(g3)
        n_rec = sum(1 for it in items["audio"] if it.rec)
        self.wtags = QCheckBox(f"Herkende tags opslaan ({n_rec} nummers)")
        self.wtags.setChecked(settings.get("write_tags", True))
        self.otags = QCheckBox("ook bestaande tags overschrijven")
        self.otags.setChecked(settings.get("overwrite_tags", False))
        self.embed = QCheckBox("Hoes insluiten als die ontbreekt")
        self.embed.setToolTip("Zet de albumhoes ín het bestand, zodat mp3-spelers, telefoons en auto's hem tonen.")
        self.embed.setChecked(settings.get("embed_art", True))
        self.fetch = QCheckBox("Ontbrekende hoes downloaden")
        self.fetch.setToolTip("Voor herkende nummers zonder hoes: ophalen bij Cover Art Archive (MusicBrainz).")
        self.fetch.setChecked(settings.get("fetch_covers", True))
        self.mcov = QCheckBox("Hoezen/scans meenemen (folder.jpg)")
        self.mcov.setChecked(settings.get("move_covers", True))
        for w in (self.wtags, self.otags, self.embed, self.fetch, self.mcov):
            l3.addWidget(w)
        l3.addStretch()
        v.addWidget(g3)

        hb4 = QHBoxLayout()
        bprev = QPushButton("🔍 Voorbeeld maken")
        bprev.clicked.connect(self.make_preview)
        self.summary = QLabel("Maak eerst een voorbeeld; er gebeurt nog niets.")
        hb4.addWidget(bprev)
        hb4.addWidget(self.summary, 1)
        v.addLayout(hb4)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Actie", "Van", "Naar"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        v.addWidget(self.table, 1)
        hb5 = QHBoxLayout()
        hb5.addStretch()
        bc = QPushButton("Annuleren")
        bc.clicked.connect(self.reject)
        self.bgo = QPushButton("✔ Uitvoeren")
        self.bgo.setObjectName("primary")
        self.bgo.setEnabled(False)
        self.bgo.clicked.connect(self.execute)
        hb5.addWidget(bc)
        hb5.addWidget(self.bgo)
        v.addLayout(hb5)
        for w in [self.r_trash, self.r_quar, self.r_del, self.pattern, self.mp3only, self.r_move,
                  self.r_copy, *self.dd.values(), *self.org.values(), self.smart, self.vwp, self.wtags,
                  self.otags, self.embed, self.fetch, self.mcov]:
            sig = getattr(w, "toggled", None) or w.currentIndexChanged
            sig.connect(self.invalidate)

    def _dir_edit(self, val):
        h = QHBoxLayout()
        e = QLineEdit(val)
        e.textChanged.connect(self.invalidate)
        b = QPushButton("…")
        b.setFixedWidth(34)
        b.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(self, "Kies map", e.text())) and e.setText(d))
        h.addWidget(e, 1)
        h.addWidget(b)
        return h, e

    def invalidate(self, *_):
        self.bgo.setEnabled(False)
        if hasattr(self, "summary"):
            self.summary.setText("Instellingen gewijzigd — maak opnieuw een voorbeeld.")

    def options(self):
        o = {"delete_mode": "trash" if self.r_trash.isChecked() else "quarantine" if self.r_quar.isChecked() else "delete",
             "quarantine_dir": self.q_dir[1].text().strip(),
             "org_audio_pattern": self.pattern.currentData(), "org_audio_mp3_only": self.mp3only.isChecked(),
             "org_mode": "copy" if self.r_copy.isChecked() else "move", "remove_empty": self.rm_empty.isChecked(),
             "smart_groups": self.smart.isChecked(), "videos_with_photos": self.vwp.isChecked(),
             "write_tags": self.wtags.isChecked(), "overwrite_tags": self.otags.isChecked(),
             "embed_art": self.embed.isChecked(), "fetch_covers": self.fetch.isChecked(),
             "move_covers": self.mcov.isChecked()}
        for k in KINDS:
            o[f"dedupe_{k}"] = self.dd[k].isChecked()
            o[f"org_{k}"] = self.org[k].isChecked()
            o[f"org_{k}_dir"] = self.org_dir[k][1].text().strip()
        return o

    def make_preview(self):
        o = self.options()
        for k in KINDS:
            if o[f"org_{k}"] and not o[f"org_{k}_dir"]:
                return QMessageBox.warning(self, APP_NAME, f"Kies een doelmap voor {KIND_LABEL[k]}.")
        self.ops = build_plan(self.items, o, self.covers)
        t = self.table
        t.setRowCount(0)
        shown = self.ops[:5000]
        t.setRowCount(len(shown))
        for r, op in enumerate(shown):
            a = QTableWidgetItem(OP_LABEL[op["op"]] + (" (hoes)" if op.get("kind") == "cover" else ""))
            a.setForeground(QBrush(RED if op["op"] in ("trash", "delete", "quarantine") else
                                   BLUE if op["op"] in ("tag", "embed", "fetch_cover") else GREEN))
            t.setItem(r, 0, a)
            t.setItem(r, 1, QTableWidgetItem(op["src"]))
            t.setItem(r, 2, QTableWidgetItem(op.get("info") or op.get("dst") or op.get("cover", "")))
        cnt = defaultdict(int)
        for op in self.ops:
            cnt[op["op"]] += 1
        freed = sum(os.path.getsize(op["src"]) for op in self.ops
                    if op["op"] in ("trash", "delete", "quarantine") and os.path.exists(op["src"]))
        txt = " · ".join(f"{OP_LABEL[k]}: {n}" for k, n in cnt.items()) or "Niets te doen."
        if freed:
            txt += f"   →  {fmt_size(freed)} vrij"
        if len(self.ops) > len(shown):
            txt += f"   (eerste {len(shown)} getoond)"
        self.summary.setText(txt)
        self.bgo.setEnabled(bool(self.ops))

    def execute(self):
        o = self.options()
        n_del = sum(1 for op in self.ops if op["op"] in ("trash", "delete", "quarantine"))
        warn = "\n\n⚠ Definitief verwijderen kan NIET ongedaan worden gemaakt!" if o["delete_mode"] == "delete" else ""
        if QMessageBox.question(self, APP_NAME, f"{len(self.ops)} acties uitvoeren, waarvan {n_del} "
                                f"verwijderingen?{warn}") != QMessageBox.Yes:
            return
        self.s.update(o)
        self.accept()


# ═════════════════════════════════════════════════════════════════════════════
#  CD digitaliseren
# ═════════════════════════════════════════════════════════════════════════════
def natural_key(s):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", s)]


def track_in_library(lib, rel, disc, t):
    """'ok' / 'kapot' / '' — staat dit nummer al (gezond) in de bibliotheek?"""
    status = ""
    alb, title = norm_text(rel["album"]), norm_text(t["title"])
    for it in lib:
        if it.delete:
            continue
        e = eff_audio(it)
        same = (t.get("mbid") and e["mbid"] == t["mbid"]) or \
               (norm_text(e["album"]) == alb and e["track"] == t["position"] and (e["disc"] or 1) == disc) or \
               (title and norm_text(e["title"]) == title and (not t["length"] or abs(it.duration - t["length"]) < 4))
        if same:
            if not it.broken:
                return "ok"
            status = "kapot"
    return status


def rip_job(drive, files, rel, disc, picks, target, pattern, fmts, cover, replace_broken, lib,
            progress=lambda *a: None, cancelled=lambda: False):
    """picks: lijst track-dicts; files: None (CD) of lijst bronbestanden in dezelfde volgorde als picks."""
    if not FFMPEG:
        raise RuntimeError("ffmpeg is nodig om te converteren (winget install Gyan.FFmpeg).")
    tmp = APP_DIR / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    total_tracks = len(next((d["tracks"] for d in rel["discs"] if d["position"] == disc), picks))
    made, problems, taken, album_dirs = [], [], set(), set()
    cd = ms_cd.AudioCD(drive).__enter__() if drive else None
    try:
        for n, t in enumerate(picks):
            if cancelled():
                break
            label = f"{t['position']:02d} {t['title']}"
            if cd:
                src = str(tmp / f"track{t['position']:02d}.wav")
                errs = cd.rip_track(t["position"], src, cancelled=cancelled,
                                    progress=lambda f, n=n: progress(int((n + f) * 100), len(picks) * 100,
                                                                     f"Rippen {n + 1}/{len(picks)}: {label}"))
                if errs:
                    problems.append(f"{label}: {errs} onleesbare sectoren (kras?) — opgevuld met stilte")
            else:
                src = files[n]
                progress(n * 100, len(picks) * 100, f"Converteren {n + 1}/{len(picks)}: {label}")
            tags = {"artist": t["artist"] or rel["albumartist"], "title": t["title"], "album": rel["album"],
                    "albumartist": rel["albumartist"], "tracknumber": f"{t['position']}/{total_tracks}",
                    "discnumber": f"{disc}/{rel['disc_count']}" if rel.get("disc_count", 1) > 1 else "",
                    "date": rel["year"], "musicbrainz_trackid": t.get("mbid", ""),
                    "musicbrainz_albumid": rel.get("rel_id", "")}
            tags = {k: v for k, v in tags.items() if v}
            for fmt in fmts:
                ext = ".flac" if fmt == "flac" else ".mp3"
                root = target if fmt == "flac" or len(fmts) == 1 else target.rstrip("\\/") + "_MP3"
                it = MediaItem(path="x" + ext, kind="audio", artist=tags.get("artist", ""), title=t["title"],
                               album=rel["album"], albumartist=rel["albumartist"], track=t["position"],
                               disc=disc if rel.get("disc_count", 1) > 1 else 0, year=rel["year"])
                dst = unique(music_dest(it, root, pattern), taken)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                codec = ["-c:a", "flac", "-compression_level", "8"] if fmt == "flac" else \
                        ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"]
                r = run([FFMPEG, "-v", "error", "-y", "-i", src, "-map", "0:a", "-map_metadata", "-1", *codec, dst],
                        timeout=900)
                if r.returncode != 0:
                    problems.append(f"{label}: converteren mislukt ({r.stderr.decode(errors='ignore')[-120:]})")
                    continue
                mz.write_tags(dst, tags)
                if cover and os.path.exists(cover):
                    try:
                        mz.embed_art(dst, cover)
                    except Exception as e:
                        problems.append(f"{label}: hoes insluiten mislukt ({e})")
                    album_dirs.add(os.path.dirname(dst))
                made.append(dst)
            if cd:
                try:
                    os.remove(src)
                except OSError:
                    pass
            if replace_broken and made:
                for it in lib:
                    if it.broken and track_in_library([it], rel, disc, t) == "kapot":
                        try:
                            (send2trash or os.remove)(it.path)
                            it.delete = True
                            problems.append(f"{label}: kapotte versie vervangen ({it.name} → Prullenbak)")
                        except Exception as e:
                            problems.append(f"{label}: kapotte versie niet verwijderd ({e})")
        for d in album_dirs:
            dst = os.path.join(d, "folder.jpg")
            if not os.path.exists(dst):
                shutil.copy2(cover, dst)
    finally:
        if cd:
            cd.__exit__(None, None, None)
    progress(1, 1, "Klaar")
    return made, problems


class CdDialog(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main, s = main, main.settings
        self.setWindowTitle("CD digitaliseren")
        self.resize(1050, 760)
        self.releases, self.rel, self.disc, self.files, self.cover, self.cd_info = [], None, 1, None, None, None
        v = QVBoxLayout(self)
        g = QGroupBox("1 · Bron")
        gl = QGridLayout(g)
        self.drive = QComboBox()
        drives = ms_cd.cd_drives()
        for d in drives:
            self.drive.addItem(f"{d}\\", d)
        bread = QPushButton("📀 CD lezen en herkennen")
        bread.clicked.connect(self.read_cd)
        bread.setEnabled(bool(drives))
        gl.addWidget(QLabel("Station:"), 0, 0)
        gl.addWidget(self.drive, 0, 1)
        gl.addWidget(bread, 0, 2)
        if not drives:
            gl.addWidget(QLabel("<span style='color:#ffcc66'>Geen cd-station gevonden"
                                f"{'' if IS_WIN else ' (direct rippen kan alleen op Windows)'}.</span>"), 0, 3, 1, 2)
        self.ean = QLineEdit(placeholderText="barcode van de CD (EAN/UPC, 12–13 cijfers)")
        bean = QPushButton("🔎 Zoek op barcode")
        bean.clicked.connect(self.search_barcode)
        self.ean.returnPressed.connect(self.search_barcode)
        gl.addWidget(QLabel("of barcode:"), 1, 0)
        gl.addWidget(self.ean, 1, 1)
        gl.addWidget(bean, 1, 2)
        bdir = QPushButton("📁 Map met al geripte nummers…")
        bdir.setToolTip("Bijv. Track01.wav … uit een ander ripprogramma: krijgen titels, tags en hoes")
        bdir.clicked.connect(self.pick_folder)
        gl.addWidget(bdir, 1, 3)
        gl.addWidget(QLabel("<span style='color:#9aa4b2'>Tip: de CD zelf herkennen (disc-ID) is het nauwkeurigst; "
                            "de barcode helpt kiezen tussen persingen.</span>"), 2, 0, 1, 4)
        v.addWidget(g)

        g2 = QGroupBox("2 · Album")
        h2 = QHBoxLayout(g2)
        self.cov = QLabel("geen hoes")
        self.cov.setFixedSize(180, 180)
        self.cov.setAlignment(Qt.AlignCenter)
        self.cov.setStyleSheet("background:#11151c;border-radius:8px;color:#5c6672")
        h2.addWidget(self.cov)
        r = QVBoxLayout()
        self.rel_box = QComboBox()
        self.rel_box.currentIndexChanged.connect(self.choose_release)
        self.info = QLabel("Lees een CD, zoek op barcode of kies een map.")
        self.info.setWordWrap(True)
        r.addWidget(self.rel_box)
        r.addWidget(self.info)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Rippen", "Titel", "Artiest", "Duur", "In je bibliotheek"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.verticalHeader().hide()
        r.addWidget(self.table, 1)
        hb = QHBoxLayout()
        for lbl, fn in (("Alles", lambda: self.check(lambda st: True)),
                        ("Alleen ontbrekend/kapot", lambda: self.check(lambda st: st != "ok")),
                        ("Niets", lambda: self.check(lambda st: False))):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            hb.addWidget(b)
        hb.addStretch()
        r.addLayout(hb)
        h2.addLayout(r, 1)
        v.addWidget(g2, 1)

        g3 = QGroupBox("3 · Opslaan")
        gl3 = QGridLayout(g3)
        self.fmt = QComboBox()
        self.fmt.addItem("FLAC — verliesvrij, beste kwaliteit (aanbevolen)", ["flac"])
        self.fmt.addItem("MP3 320 kbps — voor oudere mp3-spelers", ["mp3"])
        self.fmt.addItem("Beide (MP3 in map '<doel>_MP3')", ["flac", "mp3"])
        self.fmt.setCurrentIndex(max(0, self.fmt.findText(s.get("cd_fmt", ""), Qt.MatchStartsWith)))
        self.target = QLineEdit(s.get("org_audio_dir", str(Path.home() / "Music")))
        bt = QPushButton("…")
        bt.setFixedWidth(34)
        bt.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(self, "Muziekmap", self.target.text()))
                           and self.target.setText(d))
        self.repl = QCheckBox("Kapotte versie in je bibliotheek vervangen (oude → Prullenbak)")
        self.repl.setChecked(True)
        gl3.addWidget(QLabel("Formaat:"), 0, 0)
        gl3.addWidget(self.fmt, 0, 1)
        gl3.addWidget(QLabel("Muziekmap:"), 1, 0)
        gl3.addWidget(self.target, 1, 1)
        gl3.addWidget(bt, 1, 2)
        gl3.addWidget(self.repl, 2, 0, 1, 2)
        v.addWidget(g3)
        hb = QHBoxLayout()
        self.pbar = QProgressBar()
        self.status = QLabel()
        self.status.setStyleSheet("color:#9aa4b2")
        self.bgo = QPushButton("💿 Rippen en opslaan")
        self.bgo.setObjectName("primary")
        self.bgo.setEnabled(False)
        self.bgo.clicked.connect(self.rip)
        self.bstop = QPushButton("Stoppen")
        self.bstop.setEnabled(False)
        hb.addWidget(self.status, 1)
        hb.addWidget(self.pbar)
        hb.addWidget(self.bstop)
        hb.addWidget(self.bgo)
        v.addLayout(hb)

    # — helpers —
    def work(self, fn, done, label):
        self.status.setText(label)
        self.pbar.setRange(0, 0)
        self.w = FuncWorker(fn)
        self.w.prog.connect(lambda a, b, m: (self.pbar.setRange(0, b or 0), self.pbar.setValue(a), self.status.setText(m)))
        self.w.failed.connect(lambda m: (self.pbar.setRange(0, 1), self.status.setText(""),
                                         QMessageBox.warning(self, APP_NAME, m.split("\n\n")[0])))
        self.w.result.connect(lambda r: (self.pbar.setRange(0, 1), self.pbar.setValue(1), done(r)))
        self.bstop.setEnabled(True)
        try:
            self.bstop.clicked.disconnect()
        except Exception:
            pass
        self.bstop.clicked.connect(lambda: setattr(self.w, "cancel", True))
        self.w.start()

    def read_cd(self):
        drive = self.drive.currentData()
        self.files = None

        def job(p, c):
            with ms_cd.AudioCD(drive) as cd:
                info = {"disc_id": cd.disc_id, "toc": cd.toc, "tracks": cd.tracks}
            try:
                info["releases"] = [mz.release_info(r) for r in mz.mb_discid(info["disc_id"], info["toc"])]
            except Exception as e:
                info["releases"], info["error"] = [], str(e)
            return info
        self.work(job, self.cd_read, "CD lezen en opzoeken bij MusicBrainz…")

    def cd_read(self, info):
        self.cd_info = info
        rels = info["releases"]
        n = len(info["tracks"])
        if not rels:
            msg = "Deze CD staat (nog) niet in MusicBrainz." if "error" not in info else \
                f"MusicBrainz niet bereikbaar ({info['error'][:80]})."
            self.info.setText(f"{msg} Vul de barcode in, of rip met algemene namen (Track 01…).")
            rels = [self.generic_release(n)]
        self.set_releases(rels)

    def generic_release(self, n, names=None):
        tracks = [{"position": i + 1, "title": (names[i] if names else f"Track {i + 1:02d}"), "artist": "",
                   "length": (self.cd_info["tracks"][i]["seconds"] if self.cd_info else 0), "mbid": ""}
                  for i in range(n)]
        label = self.cd_info["disc_id"] if self.cd_info else datetime.date.today().isoformat()
        return {"rel_id": "", "rg_id": "", "album": f"Onbekend album {label}", "albumartist": "Onbekende artiest",
                "year": "", "barcode": "", "country": "", "disc_count": 1,
                "discs": [{"position": 1, "format": "CD", "tracks": tracks, "discids": []}]}

    def search_barcode(self):
        ean = re.sub(r"\D", "", self.ean.text())
        if len(ean) < 8:
            return QMessageBox.information(self, APP_NAME, "Vul de barcode in (de cijfers onder de streepjescode).")

        def job(p, c):
            found = mz.mb_barcode(ean)[:6]
            out = []
            for i, r in enumerate(found):
                p(i, len(found), f"Uitgave {i + 1}/{len(found)} ophalen…")
                out.append(mz.release_info(mz.mb_release(r["id"])))
            return out
        self.work(job, lambda rels: self.set_releases(rels) if rels else
                  self.info.setText(f"Geen CD gevonden met barcode {ean}."), f"Zoeken op barcode {ean}…")

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Map met geripte nummers")
        if not d:
            return
        files = sorted((os.path.join(d, f) for f in os.listdir(d) if os.path.splitext(f)[1].lower() in AUDIO_EXT),
                       key=lambda x: natural_key(os.path.basename(x)))
        if not files:
            return QMessageBox.information(self, APP_NAME, "Geen audiobestanden in deze map.")
        self.files, self.cd_info = files, None
        self.info.setText(f"{len(files)} bestanden. Zoek het album via barcode, of laat het eerste nummer herkennen.")
        key, fp = self.main.akey.text().strip(), self.main.fpcalc
        if key and fp:
            def job(p, c):
                dur, f = mz.fingerprint(fp, files[0])
                r = mz.parse_acoustid(mz.acoustid_lookup(key, dur, f), dur)
                return [mz.release_info(mz.mb_release(r["rel_id"]))] if r and r.get("rel_id") else []
            self.work(job, lambda rels: self.set_releases(rels or [self.generic_release(
                len(files), [os.path.splitext(os.path.basename(x))[0] for x in files])]), "Eerste nummer herkennen…")
        else:
            self.set_releases([self.generic_release(len(files), [os.path.splitext(os.path.basename(x))[0] for x in files])])

    def set_releases(self, rels):
        self.releases = rels
        self.rel_box.blockSignals(True)
        self.rel_box.clear()
        want = re.sub(r"\D", "", self.ean.text())
        best = 0
        n_need = len(self.cd_info["tracks"]) if self.cd_info else len(self.files or [])
        for i, r in enumerate(rels):
            fmt = "+".join(sorted({d["format"] for d in r["discs"] if d["format"]}))
            self.rel_box.addItem(f"{r['albumartist']} – {r['album']}  ({', '.join(x for x in (r['year'], r['country'], fmt, r['barcode']) if x)})")
            if (want and r["barcode"] == want) or any(len(d["tracks"]) == n_need for d in r["discs"]) and best == 0:
                best = i
        self.rel_box.blockSignals(False)
        self.rel_box.setCurrentIndex(best)
        self.choose_release(best)

    def choose_release(self, i):
        if i < 0 or i >= len(self.releases):
            return
        rel = self.rel = self.releases[i]
        disc = rel["discs"][0]
        if self.cd_info:
            disc = next((d for d in rel["discs"] if self.cd_info["disc_id"] in d.get("discids", [])),
                        next((d for d in rel["discs"] if len(d["tracks"]) == len(self.cd_info["tracks"])), disc))
        self.disc = disc["position"]
        lib = self.main.items.get("audio", [])
        tracks = disc["tracks"]
        self.table.setRowCount(len(tracks))
        for r, t in enumerate(tracks):
            st = track_in_library(lib, rel, self.disc, t)
            c = QTableWidgetItem(f"{t['position']:02d}")
            c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
            c.setCheckState(Qt.Unchecked if st == "ok" else Qt.Checked)
            c.setData(Qt.UserRole, t)
            self.table.setItem(r, 0, c)
            self.table.setItem(r, 1, QTableWidgetItem(t["title"]))
            self.table.setItem(r, 2, QTableWidgetItem(t["artist"]))
            self.table.setItem(r, 3, QTableWidgetItem(fmt_dur(t["length"]) if t["length"] else ""))
            si = QTableWidgetItem({"ok": "✓ aanwezig", "kapot": "⚠ kapot → vervangen", "": "ontbreekt"}[st])
            si.setForeground(QBrush({"ok": GREEN, "kapot": RED, "": AMBER}[st]))
            si.setData(Qt.UserRole, st)
            self.table.setItem(r, 4, si)
        multi = f" · schijf {self.disc} van {rel['disc_count']}" if rel["disc_count"] > 1 else ""
        src = f"{len(self.files)} bestanden in map" if self.files else \
              f"CD met {len(self.cd_info['tracks'])} nummers" if self.cd_info else ""
        warn = ""
        if self.files and len(self.files) != len(tracks):
            warn = f"<br><span style='color:#ffcc66'>Let op: {len(self.files)} bestanden maar {len(tracks)} nummers op dit album.</span>"
        self.info.setText(f"<b>{rel['albumartist']} – {rel['album']}</b> {('(' + rel['year'] + ')') if rel['year'] else ''}"
                          f"{multi}<br><span style='color:#9aa4b2'>{src}</span>{warn}")
        self.bgo.setEnabled(bool(self.cd_info or self.files))
        self.cover = None
        self.cov.setPixmap(QPixmap())
        self.cov.setText("geen hoes")
        if rel.get("rel_id") or rel.get("rg_id"):
            dst = str(APP_DIR / "covers" / f"{rel['rel_id'] or rel['rg_id']}.jpg")
            if os.path.exists(dst):
                self.show_cover(dst)
            else:
                self.work(lambda p, c: mz.fetch_cover(mz.cover_urls(rel["rel_id"], rel["rg_id"]), dst),
                          self.show_cover, "Hoes ophalen…")

    def show_cover(self, path):
        self.status.setText("")
        if path and os.path.exists(path):
            self.cover = path
            self.cov.setPixmap(QPixmap(path).scaled(180, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def check(self, pred):
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.Checked if pred(self.table.item(r, 4).data(Qt.UserRole)) else Qt.Unchecked)

    def rip(self):
        picks, files = [], []
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).checkState() == Qt.Checked:
                picks.append(self.table.item(r, 0).data(Qt.UserRole))
                if self.files:
                    if r >= len(self.files):
                        return QMessageBox.warning(self, APP_NAME, f"Geen bestand voor nummer {r + 1}.")
                    files.append(self.files[r])
        if not picks:
            return QMessageBox.information(self, APP_NAME, "Vink minstens één nummer aan.")
        target = self.target.text().strip()
        if not target:
            return QMessageBox.information(self, APP_NAME, "Kies een muziekmap.")
        self.main.settings["cd_fmt"] = self.fmt.currentText()
        drive = None if self.files else self.drive.currentData()
        args = (drive, files or None, self.rel, self.disc, picks, target,
                self.main.settings.get("org_audio_pattern", "album"), self.fmt.currentData(), self.cover,
                self.repl.isChecked(), self.main.items.get("audio", []))
        self.bgo.setEnabled(False)
        self.work(lambda p, c: rip_job(*args, progress=p, cancelled=c), self.ripped,
                  "Rippen…" if drive else "Converteren…")

    def ripped(self, res):
        made, problems = res
        self.bgo.setEnabled(True)
        self.status.setText(f"{len(made)} bestanden opgeslagen.")
        msg = f"{len(made)} bestanden opgeslagen in {self.target.text()}."
        if problems:
            msg += "\n\n" + "\n".join("• " + p for p in problems[:15])
        msg += "\n\nScan opnieuw om ze in het overzicht te zien."
        QMessageBox.information(self, APP_NAME, msg)


class SpaceBar(QWidget):
    """Gestapelde balk: overige bestanden | nieuwe muziek | vrij  (t.o.v. kaartcapaciteit)."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(30)
        self.parts = []

    def set_parts(self, parts):
        self.parts = parts          # [(bytes, QColor, label)]
        self.update()

    def paintEvent(self, _):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#141920"))
        p.drawRoundedRect(r, 6, 6)
        total = sum(b for b, _, _ in self.parts) or 1
        x = r.x()
        for b, col, _ in self.parts:
            w = int(r.width() * min(b, total) / total)
            if w > 0:
                p.setBrush(col)
                p.drawRect(x, r.y(), w, r.height())
                x += w
        p.end()


class SdTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.items = []
        self.selected = {}          # pad → entry
        self.drives = []
        self.loading = False
        v = QHBoxLayout(self)
        split = QSplitter(Qt.Horizontal)
        v.addWidget(split)

        # links: bibliotheek
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        hb = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Zoek artiest, album of nummer…")
        self.search.textChanged.connect(self.apply_filter)
        self.only_sel = QCheckBox("alleen geselecteerd")
        self.only_sel.toggled.connect(self.apply_filter)
        hb.addWidget(self.search, 1)
        hb.addWidget(self.only_sel)
        lv.addLayout(hb)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Artiest / album / nummer", "Duur", "Formaat", "Grootte"])
        self.tree.setUniformRowHeights(True)
        self.tree.header().resizeSection(0, 430)
        self.tree.itemChanged.connect(self.on_changed)
        lv.addWidget(self.tree, 1)
        self.lib_note = QLabel()
        self.lib_note.setStyleSheet("color:#9aa4b2")
        lv.addWidget(self.lib_note)
        split.addWidget(left)

        # rechts: project + kaart
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        gp = QGroupBox("Project")
        gl = QGridLayout(gp)
        self.proj = QComboBox()
        self.proj.setEditable(False)
        self.proj.currentIndexChanged.connect(self.switch_project)
        bn = QPushButton("+ Nieuw")
        bn.clicked.connect(self.new_project)
        bd = QPushButton("Verwijderen")
        bd.clicked.connect(self.delete_project)
        gl.addWidget(self.proj, 0, 0)
        gl.addWidget(bn, 0, 1)
        gl.addWidget(bd, 0, 2)
        self.sel_lbl = QLabel()
        self.sel_lbl.setWordWrap(True)
        gl.addWidget(self.sel_lbl, 1, 0, 1, 3)
        self.saved_lbl = QLabel()
        self.saved_lbl.setStyleSheet("color:#9aa4b2")
        gl.addWidget(self.saved_lbl, 2, 0, 1, 3)
        rv.addWidget(gp)

        gc = QGroupBox("SD-kaart")
        cl = QGridLayout(gc)
        self.drive = QComboBox()
        self.drive.currentIndexChanged.connect(self.update_space)
        br = QPushButton("🔄")
        br.setFixedWidth(40)
        br.setToolTip("Opnieuw zoeken naar kaarten")
        br.clicked.connect(lambda: self.refresh_drives(force=True))
        cl.addWidget(self.drive, 0, 0, 1, 2)
        cl.addWidget(br, 0, 2)
        self.card_lbl = QLabel()
        self.card_lbl.setWordWrap(True)
        cl.addWidget(self.card_lbl, 1, 0, 1, 3)
        self.bar = SpaceBar()
        cl.addWidget(self.bar, 2, 0, 1, 3)
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        cl.addWidget(self.legend, 3, 0, 1, 3)
        cl.addWidget(QLabel("Muziekmap op kaart:"), 4, 0)
        self.sub = QLineEdit()
        self.sub.editingFinished.connect(self.options_changed)
        cl.addWidget(self.sub, 4, 1, 1, 2)
        cl.addWidget(QLabel("Formaat:"), 5, 0)
        self.fmt = QComboBox()
        for k, (lbl, _) in ms_sd.FORMATS.items():
            self.fmt.addItem(lbl, k)
        self.fmt.currentIndexChanged.connect(self.options_changed)
        cl.addWidget(self.fmt, 5, 1, 1, 2)
        self.cov = QCheckBox("Albumhoes (folder.jpg) meekopiëren")
        self.pls = QCheckBox("Afspeellijst (.m3u) maken")
        for w in (self.cov, self.pls):
            w.toggled.connect(self.options_changed)
        cl.addWidget(self.cov, 6, 0, 1, 3)
        cl.addWidget(self.pls, 7, 0, 1, 3)
        warn = QLabel("<span style='color:#ffcc66'>⚠ De muziekmap op de kaart wordt helemaal gewist en opnieuw "
                      "geschreven. Foto's en andere bestanden op de kaart blijven staan.</span>")
        warn.setWordWrap(True)
        cl.addWidget(warn, 8, 0, 1, 3)
        rv.addWidget(gc)
        hb2 = QHBoxLayout()
        self.bver = QPushButton("🔍 Kaart controleren")
        self.bver.setToolTip("Leest alle muziek op de kaart terug en vergelijkt met de controlelijst.\n"
                             "Tip: haal de kaart eerst even uit de lezer voor een echte leestest.")
        self.bver.clicked.connect(self.verify)
        self.bgo = QPushButton("💾 Project naar SD-kaart kopiëren")
        self.bgo.setObjectName("primary")
        self.bgo.setMinimumHeight(44)
        self.bgo.clicked.connect(self.copy_to_card)
        hb2.addWidget(self.bver)
        hb2.addWidget(self.bgo, 1)
        rv.addLayout(hb2)
        self.pbar = QProgressBar()
        self.pbar.setTextVisible(False)
        self.pbar.setMaximumHeight(8)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#9aa4b2")
        rv.addWidget(self.pbar)
        rv.addWidget(self.status)
        rv.addStretch()
        from PySide6.QtWidgets import QScrollArea
        rsc = QScrollArea()
        rsc.setWidgetResizable(True)
        rsc.setFrameShape(QFrame.NoFrame)
        rsc.setWidget(right)
        rsc.setStyleSheet("QScrollArea{background:transparent} QScrollArea > QWidget > QWidget{background:transparent}")
        split.addWidget(rsc)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_drives)
        self.timer.start(3000)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save)
        self.sum_timer = QTimer(self)
        self.sum_timer.setSingleShot(True)
        self.sum_timer.timeout.connect(self.update_summary)
        self.load_projects()
        self.refresh_drives(force=True)

    # — projecten —
    def load_projects(self, select=None):
        names = ms_sd.list_projects(APP_DIR)
        if not names:
            ms_sd.save_project(APP_DIR, {"name": "Mijn SD-kaart", "entries": [], "options": {}})
            names = ["Mijn SD-kaart"]
        self.proj.blockSignals(True)
        self.proj.clear()
        self.proj.addItems(names)
        self.proj.blockSignals(False)
        sel = select or self.main.settings.get("sd_project") or names[0]
        self.proj.setCurrentIndex(max(0, self.proj.findText(sel)))
        self.switch_project()

    def switch_project(self, *_):
        name = self.proj.currentText()
        if not name:
            return
        self.main.settings["sd_project"] = name
        p = ms_sd.load_project(APP_DIR, name)
        self.selected = {e["path"]: e for e in p.get("entries", [])}
        o = p.get("options", {})
        self.loading = True
        self.sub.setText(o.get("sub", "Muziek"))
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(o.get("fmt", "mp3_320"))))
        self.cov.setChecked(o.get("covers", True))
        self.pls.setChecked(o.get("playlist", True))
        self.loading = False
        self.saved_lbl.setText(f"Laatst opgeslagen: {p.get('saved', '—').replace('T', ' ')}"
                               + (f" · laatst gekopieerd: {p['copied'].replace('T', ' ')}" if p.get("copied") else ""))
        self.relink()
        self.build_tree()

    def new_project(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, APP_NAME, "Naam van het project (bijv. 'Auto' of 'Hardloop-mp3'):")
        name = safe(name).strip() if ok else ""
        if not name:
            return
        if name not in ms_sd.list_projects(APP_DIR):
            ms_sd.save_project(APP_DIR, {"name": name, "entries": [], "options": self.options()})
        self.load_projects(select=name)

    def delete_project(self):
        name = self.proj.currentText()
        if QMessageBox.question(self, APP_NAME, f"Project '{name}' verwijderen? (De muziek zelf blijft staan.)") != QMessageBox.Yes:
            return
        try:
            os.remove(os.path.join(ms_sd.project_dir(APP_DIR), f"{name}.json"))
        except OSError:
            pass
        self.main.settings["sd_project"] = ""
        self.load_projects()

    def options(self):
        return {"sub": self.sub.text().strip().strip("\\/") or "Muziek", "fmt": self.fmt.currentData(),
                "covers": self.cov.isChecked(), "playlist": self.pls.isChecked()}

    def options_changed(self, *_):
        if not self.loading:
            self.schedule_save()
            self.update_space()

    def schedule_save(self):
        self.save_timer.start(600)

    def save(self):
        name = self.proj.currentText()
        if not name:
            return
        old = ms_sd.load_project(APP_DIR, name)
        old.update(name=name, entries=list(self.selected.values()), options=self.options())
        ms_sd.save_project(APP_DIR, old)
        self.saved_lbl.setText(f"✓ Automatisch opgeslagen {datetime.datetime.now():%H:%M:%S}"
                               + (f" · laatst gekopieerd: {old['copied'].replace('T', ' ')}" if old.get("copied") else ""))

    def relink(self):
        """Verplaatste nummers terugvinden via artiest/album/titel."""
        if not self.items:
            return
        by_path = {it.path: it for it in self.items}
        idx = {}
        for it in self.items:
            e = eff_audio(it)
            idx.setdefault((norm_text(e["artist"] or e["albumartist"]), norm_text(e["album"]), norm_text(e["title"])), it)
        new = {}
        for p, e in self.selected.items():
            it = by_path.get(p)
            if it is None and not os.path.exists(p):
                it = idx.get((norm_text(e["artist"] or e["albumartist"]), norm_text(e["album"]), norm_text(e["title"])))
            if it is not None:
                new[it.path] = sd_entry(it)
            else:
                new[p] = e
        self.selected = new

    # — bibliotheek —
    def set_library(self, items):
        self.items = [it for it in items if not it.delete]
        self.relink()
        self.build_tree()

    def build_tree(self):
        t = self.tree
        t.blockSignals(True)
        t.setUpdatesEnabled(False)
        t.clear()
        lib = {it.path: sd_entry(it) for it in self.items}
        for p, e in self.selected.items():        # projectnummers die (nog) niet gescand zijn
            lib.setdefault(p, e)
        artists = defaultdict(lambda: defaultdict(list))
        for p, e in lib.items():
            artists[e["albumartist"] or e["artist"] or "Onbekende artiest"][e["album"] or "Losse nummers"].append(e)
        bold = QFont()
        bold.setBold(True)
        broken = {it.path for it in self.items if it.broken}
        for a in sorted(artists, key=str.lower):
            ai = QTreeWidgetItem([a, "", "", ""])
            ai.setFlags(ai.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            ai.setFont(0, bold)
            asz = 0
            for alb in sorted(artists[a], key=str.lower):
                es = sorted(artists[a][alb], key=lambda e: (e["disc"] or 0, e["track"] or 0, e["title"] or ""))
                yr = next((e["year"] for e in es if e["year"]), "")
                bi = QTreeWidgetItem([f"{alb}" + (f" ({yr})" if yr else ""), "", f"{len(es)} nrs", ""])
                bi.setFlags(bi.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
                bsz = 0
                for e in es:
                    nm = (f"{e['track']:02d} " if e["track"] else "") + (e["title"] or os.path.basename(e["path"]))
                    ti = QTreeWidgetItem([nm, fmt_dur(e["duration"]), e["ext"][1:].upper(), fmt_size(e["size"])])
                    ti.setFlags(ti.flags() | Qt.ItemIsUserCheckable)
                    ti.setData(0, Qt.UserRole, e["path"])
                    ti.setCheckState(0, Qt.Checked if e["path"] in self.selected else Qt.Unchecked)
                    ti.setToolTip(0, e["path"])
                    if e["path"] in broken:
                        ti.setForeground(0, QBrush(RED))
                        ti.setToolTip(0, "⚠ kapot bestand — " + e["path"])
                    elif not os.path.exists(e["path"]):
                        ti.setForeground(0, QBrush(AMBER))
                        ti.setToolTip(0, "niet gevonden: " + e["path"])
                    bi.addChild(ti)
                    bsz += e["size"] or 0
                bi.setText(3, fmt_size(bsz))
                ai.addChild(bi)
                asz += bsz
            ai.setText(3, fmt_size(asz))
            t.addTopLevelItem(ai)
        t.setUpdatesEnabled(True)
        t.blockSignals(False)
        n_lib = len(self.items)
        self.lib_note.setText(f"{n_lib} nummers in je bibliotheek." if n_lib else
                              "Scan je muziek (bovenaan) om nummers te kunnen kiezen. Je opgeslagen project blijft bewaard.")
        self.apply_filter()
        self.update_summary()

    def on_changed(self, ti, col):
        p = ti.data(0, Qt.UserRole)
        if not p or col != 0:
            return
        if ti.checkState(0) == Qt.Checked:
            it = next((x for x in self.items if x.path == p), None)
            self.selected[p] = sd_entry(it) if it else self.selected.get(p) or {}
        else:
            self.selected.pop(p, None)
        self.schedule_save()
        self.sum_timer.start(150)

    def apply_filter(self):
        q = self.search.text().lower().strip()
        only = self.only_sel.isChecked()
        for a in range(self.tree.topLevelItemCount()):
            ai = self.tree.topLevelItem(a)
            any_a = False
            for b in range(ai.childCount()):
                bi = ai.child(b)
                any_b = False
                for c in range(bi.childCount()):
                    ti = bi.child(c)
                    hit = (not q or q in ti.text(0).lower() or q in bi.text(0).lower() or q in ai.text(0).lower()) and \
                          (not only or ti.checkState(0) == Qt.Checked)
                    ti.setHidden(not hit)
                    any_b |= hit
                bi.setHidden(not any_b)
                bi.setExpanded(bool(q) and any_b)
                any_a |= any_b
            ai.setHidden(not any_a)
            ai.setExpanded(bool(q or only) and any_a)

    # — ruimte —
    def need_bytes(self):
        fmt = self.fmt.currentData()
        broken = {it.path for it in self.items if it.broken}
        return sum(ms_sd.est_size(e, fmt) for e in self.selected.values() if e and e["path"] not in broken)

    def update_summary(self):
        es = [e for e in self.selected.values() if e]
        albums = {(e["albumartist"] or e["artist"], e["album"]) for e in es}
        dur = sum(e["duration"] or 0 for e in es)
        raw = sum(e["size"] or 0 for e in es)
        need = self.need_bytes()
        conv = sum(1 for e in es if ms_sd.needs_convert(e, self.fmt.currentData()))
        missing = sum(1 for e in es if not os.path.exists(e["path"]))
        txt = (f"<b>{len(es)} nummers</b> · {len(albums)} albums · {fmt_dur(dur)} speeltijd<br>"
               f"Op de kaart: <b>{fmt_size(need)}</b>" + (f" (origineel {fmt_size(raw)}, {conv} worden omgezet naar MP3)" if conv else ""))
        if missing:
            txt += f"<br><span style='color:#ffcc66'>{missing} nummers niet gevonden (verplaatst? scan opnieuw)</span>"
        self.sel_lbl.setText(txt)
        self.update_space()

    def refresh_drives(self, force=False):
        try:
            drives = ms_sd.removable_drives()
        except Exception:
            drives = []
        if drives == self.drives and not force:
            return
        self.drives = drives
        cur = self.drive.currentData()
        self.drive.blockSignals(True)
        self.drive.clear()
        for root, label, fs in drives:
            self.drive.addItem(f"{root}  {label}" + (f"  ({fs})" if fs else ""), root)
        extra = self.main.settings.get("sd_manual", "")
        if extra and os.path.isdir(extra):
            self.drive.addItem(f"{extra}  (handmatig gekozen)", extra)
        self.drive.addItem("Andere map/schijf kiezen…", "__pick__")
        i = self.drive.findData(cur)
        self.drive.setCurrentIndex(i if i >= 0 else 0)
        self.drive.blockSignals(False)
        self.update_space()

    def card_root(self):
        d = self.drive.currentData()
        if d == "__pick__":
            p = QFileDialog.getExistingDirectory(self, "Kies de SD-kaart (of map)")
            if p:
                self.main.settings["sd_manual"] = p
                self.refresh_drives(force=True)
                self.drive.setCurrentIndex(self.drive.findData(p))
                return p
            self.drive.setCurrentIndex(0)
            return self.drive.currentData() if self.drive.currentData() != "__pick__" else None
        return d

    def update_space(self, *_):
        root = self.drive.currentData()
        need = self.need_bytes()
        if root == "__pick__" and self.drive.count() == 1:
            root = None
        if not root or root == "__pick__":
            self.card_lbl.setText("<span style='color:#ffcc66'><b>Geen SD-kaart gevonden.</b></span> "
                                  "Je selectie wordt bewaard als project; stop de kaart erin wanneer je wilt kopiëren "
                                  "(wordt vanzelf herkend).")
            self.bar.set_parts([(1, QColor("#222934"), "")])
            self.legend.setText(f"Nodig: <b>{fmt_size(need)}</b>")
            self.bgo.setEnabled(False)
            self.bver.setEnabled(False)
            return
        try:
            ci = ms_sd.card_info(root, self.options()["sub"])
        except OSError as e:
            self.card_lbl.setText(f"<span style='color:#ff7b7b'>Kaart niet leesbaar: {e}</span>")
            self.bgo.setEnabled(False)
            return
        other = ci["used"] - ci["music"]
        free_after = ci["total"] - other - need
        self.card_lbl.setText(f"Capaciteit <b>{fmt_size(ci['total'])}</b> · nu {ci['music_files']} muziekbestanden "
                              f"(<b>{fmt_size(ci['music'])}</b>) in '{self.options()['sub']}', die worden vervangen.")
        fits = free_after >= 0
        self.bar.set_parts([(other, QColor("#5c6672"), "overig"), (min(need, ci["total"] - other),
                            QColor("#2f6fec") if fits else QColor("#ff7b7b"), "muziek"),
                            (max(0, free_after), QColor("#1f2a20"), "vrij")])
        sq = "<span style='color:{}'>■</span> "
        self.legend.setText(f"{sq.format('#5c6672')}Overige bestanden {fmt_size(other)}   "
                            f"{sq.format('#2f6fec')}Nieuwe muziek {fmt_size(need)}   "
                            f"{sq.format('#3a5a3d')}Vrij na kopiëren "
                            + (f"<b>{fmt_size(free_after)}</b>" if fits else
                               f"<b style='color:#ff7b7b'>tekort {fmt_size(-free_after)}</b> — haal nummers weg of kies MP3 192"))
        self.bgo.setEnabled(fits and bool(self.selected))
        self.bver.setEnabled(True)

    # — schrijven en controleren —
    def worker(self, fn, done, label):
        if getattr(self, "w", None) and self.w.isRunning():
            return
        self.timer.stop()
        self.bgo.setEnabled(False)
        self.bver.setEnabled(False)
        self.status.setText(label)
        self.pbar.setRange(0, 0)
        self.w = FuncWorker(fn)
        self.w.prog.connect(lambda a, b, m: (self.pbar.setRange(0, b or 0), self.pbar.setValue(a), self.status.setText(m)))
        self.w.failed.connect(lambda m: (self._end(), QMessageBox.critical(self, APP_NAME, m.split("\n\n")[0])))
        self.w.result.connect(lambda r: (self._end(), done(r)))
        self.w.start()

    def _end(self):
        self.pbar.setRange(0, 1)
        self.pbar.setValue(1)
        self.timer.start(3000)
        self.update_space()

    def copy_to_card(self):
        root = self.card_root()
        if not root:
            return
        if not FFMPEG and self.fmt.currentData() != "orig":
            return QMessageBox.warning(self, APP_NAME, "Omzetten naar MP3 heeft ffmpeg nodig (winget install Gyan.FFmpeg), "
                                                       "of kies 'Origineel kopiëren'.")
        self.save()
        o = self.options()
        broken = {it.path for it in self.items if it.broken}
        entries = [e for e in self.selected.values() if e and e["path"] not in broken]
        n_broken = sum(1 for p in self.selected if p in broken)
        plan, missing = sd_plan(entries, o["fmt"], o["covers"], self.main.covers)
        if not plan:
            return QMessageBox.information(self, APP_NAME, "Niets om te kopiëren.")
        ci = ms_sd.card_info(root, o["sub"])
        msg = (f"Kaart: {root}\n\nDe map '{o['sub']}' op de kaart wordt GEWIST ({ci['music_files']} bestanden, "
               f"{fmt_size(ci['music'])}) en opnieuw gevuld met {len(plan)} nummers ({fmt_size(sum(p['est'] for p in plan))}).")
        if missing:
            msg += f"\n\n{len(missing)} nummers uit het project zijn niet gevonden en worden overgeslagen."
        if n_broken:
            msg += f"\n\n{n_broken} kapotte nummers worden overgeslagen (zie Geluid → Kapotte bestanden)."
        if QMessageBox.question(self, APP_NAME, msg + "\n\nDoorgaan?") != QMessageBox.Yes:
            return
        name = self.proj.currentText()
        self.worker(lambda p, c: ms_sd.write_card(plan, root, o["sub"], FFMPEG, str(APP_DIR / "tmp"), p, c,
                                                  playlist_name=name if o["playlist"] else None),
                    lambda rep: self.copied(rep, root), "Kopiëren naar de SD-kaart…")

    def copied(self, rep, root):
        name = self.proj.currentText()
        if rep["written"]:
            p = ms_sd.load_project(APP_DIR, name)
            p["copied"] = datetime.datetime.now().isoformat(timespec="seconds")
            ms_sd.save_project(APP_DIR, p)
        bad = rep.get("bad", []) + rep.get("missing", []) + rep.get("read_errors", [])
        ok = not bad and not rep["errors"]
        txt = (f"{'✓' if ok else '⚠'} {rep['written']} bestanden geschreven ({fmt_size(rep['bytes'])}).\n"
               f"Integriteitscontrole: {rep['verified']} bestanden correct teruggelezen"
               + (f", {len(bad)} met problemen." if bad else ".") +
               ("\n\nProblemen:\n" + "\n".join("• " + x for x in (rep["errors"] + bad)[:15]) if not ok else
                "\n\nTip: haal de kaart uit de lezer, stop hem terug en klik 'Kaart controleren' voor een echte leestest."))
        if bad:
            txt += ("\n\nBestanden die anders teruggelezen worden dan geschreven wijzen op een slechte of "
                    "namaak-kaart. Probeer opnieuw of gebruik een andere kaart.")
        self.status.setText(txt.split("\n")[0])
        (QMessageBox.information if ok else QMessageBox.warning)(self, APP_NAME, txt)
        self.save()

    def verify(self):
        root = self.card_root()
        if not root:
            return
        full = QMessageBox.question(self, APP_NAME, "Ook alle andere bestanden op de kaart (foto's e.d.) op leesfouten "
                                    "controleren?\n\nNee = alleen de muziek (sneller).") == QMessageBox.Yes
        sub = self.options()["sub"]
        self.worker(lambda p, c: ms_sd.verify_card(root, sub, full, p, c), self.verified, "Kaart controleren…")

    def verified(self, v):
        probs = [f"beschadigd: {x}" for x in v["bad"]] + [f"ontbreekt: {x}" for x in v["missing"]] + \
                [f"leesfout: {x}" for x in v["read_errors"]]
        if not v["has_manifest"]:
            txt = (f"Op deze kaart staat nog geen controlelijst van MediaSorteer (nog nooit via dit project gekopieerd).\n"
                   f"Leesbaar gecontroleerd: {v['checked_other']} overige bestanden, {len(v['read_errors'])} leesfouten.")
        else:
            txt = (f"{'✓ Kaart in orde' if not probs else '⚠ Problemen gevonden'}\n\n{v['ok']} bestanden correct"
                   + (f", {v['checked_other']} overige bestanden leesbaar" if v["checked_other"] else "") + ".")
            if v["extra"]:
                txt += f"\n{len(v['extra'])} muziekbestanden op de kaart die niet in de controlelijst staan."
        if probs:
            txt += "\n\n" + "\n".join("• " + p for p in probs[:20])
        self.status.setText(txt.split("\n")[0])
        (QMessageBox.information if not probs else QMessageBox.warning)(self, APP_NAME, txt)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        APP_DIR.mkdir(exist_ok=True)
        self.settings = self.load_settings()
        self.items = {k: [] for k in KINDS}
        self.groups = {k: [] for k in KINDS}
        self.worker = None
        self.covers, self.skipped, self.tl = {}, [], load_tracklists()
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.resize(1560, 960)
        logo = next((SCRIPT_DIR / n for n in ("wapen.png", "wapen.ico", "logo.png") if (SCRIPT_DIR / n).exists()), None)
        if logo:
            self.setWindowIcon(QIcon(str(logo)))

        root = ui.Background()
        self.setCentralWidget(root)
        rootv = QVBoxLayout(root)
        rootv.setContentsMargins(0, 0, 0, 0)
        rootv.setSpacing(0)
        outer = QHBoxLayout()
        outer.setContentsMargins(10, 10, 12, 8)
        outer.setSpacing(12)
        rootv.addLayout(outer, 1)

        # ── zijbalk ──
        self.side = ui.Sidebar()
        self.nav_scan = self.side.add("search", "Scannen", lambda: self.show_section("scan"))
        self.nav_res = self.side.add("chart", "Resultaten", lambda: self.show_section("results"))
        self.nav_set = self.side.add("gear", "Instellingen", lambda: self.show_section("settings"))
        self.nav_about = self.side.add("info", "Over", self.about)
        self.side.finish()
        self.nav_scan.setChecked(True)
        outer.addWidget(self.side)

        main = QVBoxLayout()
        main.setSpacing(10)
        outer.addLayout(main, 1)

        # ── kop ──
        head = QHBoxLayout()
        head.setSpacing(14)
        lg = QLabel()
        lg.setPixmap(ui.pixmap("folder_search", ui.ACCENT, 58, glow=True, width=1.7))
        head.addWidget(lg)
        tl = QVBoxLayout()
        tl.setSpacing(0)
        t1 = QLabel(f"{APP_NAME} <span style='color:{ui.ACCENT}'>{VERSION}</span>")
        t1.setObjectName("title")
        t2 = QLabel("Dubbele media vinden · Beste kwaliteit bewaren · Netjes indelen")
        t2.setObjectName("subtitle")
        tl.addStretch()
        tl.addWidget(t1)
        tl.addWidget(t2)
        tl.addStretch()
        head.addLayout(tl)
        head.addStretch()
        tools = []
        if not FFPROBE:
            tools.append("ffmpeg niet gevonden — video's alleen op grootte/naam")
        if mutagen is None:
            tools.append("mutagen ontbreekt")
        if Image is None:
            tools.append("Pillow ontbreekt")
        if tools:
            wl = QLabel(" · ".join(tools))
            wl.setStyleSheet("color:#ffcc66")
            wi = QLabel()
            wi.setPixmap(ui.pixmap("warn", "#ffcc66", 18))
            head.addWidget(wi)
            head.addWidget(wl)
        if logo:
            wp = QLabel()
            wp.setPixmap(QPixmap(str(logo)).scaledToHeight(62, Qt.SmoothTransformation))
            wp.setToolTip("ENDLESS")
            ui.glow(wp, "#ffb347", 22, 90)
            head.addWidget(wp)
            head.addSpacing(10)
        for name, tip, cb in (("gear", "Instellingen", lambda: self.show_section("settings")), ("info", "Over", self.about)):
            b = QToolButton()
            b.setObjectName("hdr")
            b.setIcon(QIcon(ui.pixmap(name, "#c9d6ea", 30)))
            b.setIconSize(QSize(30, 30))
            b.setToolTip(tip)
            b.clicked.connect(cb)
            head.addWidget(b)
        main.addLayout(head)
        main.addSpacing(6)

        # ── bovenste rij: locaties · instellingen · scannen ──
        self.top = QWidget()
        top = QHBoxLayout(self.top)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(12)
        gl = ui.Card("Te scannen locaties", "folder")
        self.loc = QListWidget()
        self.loc.setMaximumHeight(118)
        gl.v.addWidget(self.loc)
        hb = QHBoxLayout()
        ba = QPushButton("Map toevoegen")
        ba.setIcon(ui.icon("folder_plus", "#ffd27a", 18))
        ba.clicked.connect(self.add_folder)
        br = QPushButton("Verwijderen")
        br.setIcon(ui.icon("trash", ui.RED, 18))
        br.clicked.connect(lambda: [self.loc.takeItem(self.loc.row(i)) for i in self.loc.selectedItems()])
        hb.addWidget(ba)
        hb.addWidget(br)
        hb.addStretch()
        gl.v.addLayout(hb)
        top.addWidget(gl, 3)

        self.set_card = go = ui.Card("Instellingen", "gear")
        og = QGridLayout()
        og.setHorizontalSpacing(12)
        og.setVerticalSpacing(8)
        go.v.addLayout(og)
        self.min_a = self._spin(self.settings.get("min_audio_kb", 300), 100000)
        self.min_v = self._spin(self.settings.get("min_video_kb", 1024), 10000000)
        self.min_i = self._spin(self.settings.get("min_image_kb", 30), 100000)
        og.addWidget(QLabel("Min. grootte geluid (KB)"), 0, 0)
        og.addWidget(self.min_a, 0, 1)
        og.addWidget(QLabel("Video (KB)"), 0, 2, Qt.AlignRight)
        og.addWidget(self.min_v, 0, 3)
        og.addWidget(QLabel("Afbeelding (KB)"), 0, 4, Qt.AlignRight)
        og.addWidget(self.min_i, 0, 5)
        self.similar = QCheckBox("Ook vergelijkbare bestanden zoeken (andere resolutie, bitrate, formaat)")
        self.similar.setChecked(self.settings.get("similar", True))
        og.addWidget(self.similar, 1, 0, 1, 6)
        og.addWidget(QLabel("Gevoeligheid foto-vergelijking"), 2, 0)
        self.thr = QComboBox()
        for lbl, val in (("Streng", 3), ("Normaal", 6), ("Ruim", 10)):
            self.thr.addItem(lbl, val)
        self.thr.setCurrentIndex(max(0, self.thr.findData(self.settings.get("img_threshold", 6))))
        og.addWidget(self.thr, 2, 1)
        og.addWidget(QLabel("Overslaan (mapnamen, komma's)"), 2, 2, 1, 2, Qt.AlignRight)
        self.skip = QLineEdit(", ".join(self.settings.get("skip_dirs", [])))
        og.addWidget(self.skip, 2, 4, 1, 2)
        self.skip_games = QCheckBox("Spellen en programma's overslaan (mapnamen + programmabestanden)")
        self.skip_games.setChecked(self.settings.get("skip_games", True))
        self.deep = QCheckBox("Grondige controle op kapotte bestanden (traag)")
        self.deep.setToolTip("Speelt elk geluids-/videobestand één keer volledig af via ffmpeg om haperingen\n"
                             "en afgebroken bestanden te vinden. Resultaat wordt onthouden.")
        self.deep.setChecked(self.settings.get("deep_check", False))
        self.deep.setEnabled(bool(FFMPEG))
        og.addWidget(self.skip_games, 3, 0, 1, 4)
        og.addWidget(self.deep, 3, 4, 1, 2)
        og.addWidget(QLabel("AcoustID-sleutel"), 4, 0)
        kh = QHBoxLayout()
        self.akey = QLineEdit(self.settings.get("acoustid_key", ""))
        self.akey.setPlaceholderText("gratis aanvragen →")
        self.akey.setEchoMode(QLineEdit.Password)
        self.akey.textChanged.connect(self.update_fpcalc)
        bq = QToolButton()
        bq.setObjectName("hdr")
        bq.setIcon(QIcon(ui.pixmap("question", ui.MUTED, 22)))
        bq.setIconSize(QSize(22, 22))
        bq.setToolTip("Waarvoor is deze sleutel?")
        bq.clicked.connect(self.key_help)
        kh.addWidget(self.akey, 1)
        kh.addWidget(bq)
        og.addLayout(kh, 4, 1, 1, 2)
        lk = QPushButton("Sleutel aanvragen")
        lk.setObjectName("link")
        lk.setIcon(ui.icon("link", ui.ACCENT, 16))
        lk.setStyleSheet(f"color:{ui.ACCENT};text-decoration:underline")
        lk.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://acoustid.org/new-application")))
        og.addWidget(lk, 4, 3)
        self.fp_lbl = QLabel()
        og.addWidget(self.fp_lbl, 4, 4, 1, 2)
        top.addWidget(go, 6)

        bcol = QVBoxLayout()
        bcol.setSpacing(10)
        self.bscan = QPushButton("Scannen")
        self.bscan.setObjectName("primary")
        self.bscan.setIcon(ui.icon("play", "#ffffff", 22))
        self.bscan.setIconSize(QSize(22, 22))
        self.bscan.setMinimumHeight(58)
        self.bscan.setMinimumWidth(210)
        self.bscan.clicked.connect(self.start_scan)
        ui.glow(self.bscan)
        self.bstop = QPushButton("Stoppen")
        self.bstop.setIcon(ui.icon("pause", "#c9d6ea", 18))
        self.bstop.setMinimumHeight(44)
        self.bstop.setEnabled(False)
        self.bstop.clicked.connect(self.stop_scan)
        bcol.addWidget(self.bscan)
        bcol.addWidget(self.bstop)
        bcol.addStretch()
        top.addLayout(bcol, 2)
        main.addWidget(self.top)

        self.status = QLabel("Kies locaties en klik op Scannen.")
        self.status.setObjectName("status")
        self.pbar = QProgressBar()
        self.pbar.setTextVisible(False)
        self.pbar.setMaximumHeight(5)
        self.pbar.setRange(0, 1)
        main.addWidget(self.status)
        main.addWidget(self.pbar)

        self.tabs = QTabWidget()
        self.tab = {}
        for k, ic in zip(KINDS, ("music", "play", "image")):
            t = MediaTab(k)
            t.changed.connect(self.update_summary)
            t.recognize.connect(self.recognize)
            t.tracklists.connect(self.get_tracklists)
            t.applyRec.connect(self.apply_recognition)
            t.saveTags.connect(self.save_tag_edit)
            self.tab[k] = t
            self.tabs.addTab(t, ui.icon(ic, "#ffffff", 18), KIND_LABEL[k])
        self.sd = SdTab(self)
        self.tabs.addTab(self.sd, ui.icon("sd", "#ffffff", 18), "Naar SD-kaart")
        self.tabs.setIconSize(QSize(18, 18))
        main.addWidget(self.tabs, 1)

        # ── statusbalk ──
        botw = QFrame()
        botw.setObjectName("bottombar")
        bot = QHBoxLayout(botw)
        bot.setContentsMargins(12, 8, 4, 8)
        self.sum_icon = QLabel()
        self.sum_icon.setPixmap(ui.pixmap("check_circle", ui.GREEN, 24))
        self.summary = QLabel()
        bundo = QPushButton("Laatste opruiming ongedaan maken")
        bundo.setIcon(ui.icon("undo", "#c9d6ea", 18))
        bundo.clicked.connect(self.undo_last)
        self.bclean = QPushButton("Opruimen en indelen…")
        self.bclean.setObjectName("orange")
        self.bclean.setIcon(ui.icon("broom", ui.ORANGE, 20))
        self.bclean.setMinimumHeight(40)
        self.bclean.setEnabled(False)
        self.bclean.clicked.connect(self.cleanup)
        self.skip_lbl = QPushButton("")
        self.skip_lbl.setObjectName("link")
        self.skip_lbl.clicked.connect(self.show_skipped)
        bcd = QPushButton("CD digitaliseren…")
        bcd.setIcon(ui.icon("cd", "#c9d6ea", 20))
        bcd.setToolTip("Audio-CD rippen naar FLAC/MP3 met tags en hoes via MusicBrainz (disc-ID of barcode)")
        bcd.clicked.connect(self.open_cd)
        for b in (bundo, self.bclean, bcd):
            b.setMinimumHeight(40)
        bot.addWidget(self.sum_icon)
        bot.addWidget(self.summary, 1)
        bot.addWidget(self.skip_lbl)
        bot.addWidget(bcd)
        bot.addWidget(bundo)
        bot.addWidget(self.bclean)
        rootv.addWidget(botw)
        self.update_fpcalc()
        self.fill_locations()
        self.update_summary()

    # — instellingen —
    def _spin(self, val, mx):
        s = QSpinBox()
        s.setRange(0, mx)
        s.setValue(int(val))
        return s

    def load_settings(self):
        try:
            return json.loads((APP_DIR / "settings.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_settings(self):
        self.settings.update({
            "locations": [(self.loc.item(i).data(Qt.UserRole), self.loc.item(i).checkState() == Qt.Checked)
                          for i in range(self.loc.count())],
            "min_audio_kb": self.min_a.value(), "min_video_kb": self.min_v.value(),
            "min_image_kb": self.min_i.value(), "similar": self.similar.isChecked(),
            "img_threshold": self.thr.currentData(),
            "skip_dirs": [s.strip() for s in self.skip.text().split(",") if s.strip()],
            "skip_games": self.skip_games.isChecked(), "deep_check": self.deep.isChecked(),
            "acoustid_key": self.akey.text().strip(),
        })
        try:
            (APP_DIR / "settings.json").write_text(json.dumps(self.settings, indent=1, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _add_loc(self, path, label, checked):
        for i in range(self.loc.count()):
            if os.path.normcase(self.loc.item(i).data(Qt.UserRole)) == os.path.normcase(path):
                return
        li = QListWidgetItem(f"{path}   ({label})" if label else path)
        li.setData(Qt.UserRole, path)
        li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
        li.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.loc.addItem(li)

    def fill_locations(self):
        saved = self.settings.get("locations")
        if saved:
            for p, c in saved:
                if os.path.exists(p):
                    self._add_loc(p, "", c)
        else:
            self._add_loc(str(Path.home()), "mijn gebruikersmap", True)
        for root, label in list_drives():
            self._add_loc(root, label, False)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Map toevoegen")
        if d:
            self._add_loc(os.path.normpath(d), "", True)

    # — scannen —
    def roots(self):
        r = [self.loc.item(i).data(Qt.UserRole) for i in range(self.loc.count())
             if self.loc.item(i).checkState() == Qt.Checked]
        return [p for p in r if os.path.isdir(p)]

    def opts(self):
        return {"min_audio_kb": self.min_a.value(), "min_video_kb": self.min_v.value(),
                "min_image_kb": self.min_i.value(), "similar": self.similar.isChecked(),
                "img_threshold": self.thr.currentData(),
                "skip_dirs": [s.strip() for s in self.skip.text().split(",") if s.strip()],
                "skip_games": self.skip_games.isChecked(), "deep_check": self.deep.isChecked()}

    def start_scan(self):
        roots = self.roots()
        if not roots:
            return QMessageBox.information(self, APP_NAME, "Vink minstens één locatie aan.")
        self.save_settings()
        self.bscan.setEnabled(False)
        self.bstop.setEnabled(True)
        self.bclean.setEnabled(False)
        self.t0 = time.time()
        self.worker = ScanWorker(roots, self.opts())
        self.worker.prog.connect(self.on_prog)
        self.worker.result.connect(self.on_result)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def stop_scan(self):
        if self.worker:
            self.worker.cancel = True
            self.status.setText("Stoppen…")

    def on_prog(self, a, b, msg):
        if b:
            self.pbar.setRange(0, b)
            self.pbar.setValue(a)
        else:
            self.pbar.setRange(0, 0)
        self.status.setText(msg)

    def on_failed(self, msg):
        self.scan_done()
        QMessageBox.critical(self, APP_NAME, "Fout tijdens scannen:\n" + msg[:2000])

    def scan_done(self):
        self.bscan.setEnabled(True)
        self.bstop.setEnabled(False)
        self.pbar.setRange(0, 1)
        self.pbar.setValue(1)

    def on_result(self, r):
        self.scan_done()
        if r is None:
            self.status.setText("Scan gestopt. (Al geanalyseerde bestanden zijn bewaard; volgende scan gaat sneller.)")
            return
        self.items, self.groups, extra = r
        self.covers, self.skipped = extra["covers"], extra["skipped"]
        self.skip_lbl.setText(f"{len(self.skipped)} spel-/programmamappen overgeslagen" if self.skipped else "")
        for k in KINDS:
            self.tab[k].set_data(self.items[k], self.groups[k], self.tl)
            n = len(self.groups[k])
            self.tabs.setTabText(KINDS.index(k), f"{KIND_LABEL[k]}  ({len(self.items[k])} · {n} dubbel)")
        self.sd.set_library(self.items["audio"])
        tot = sum(len(v) for v in self.items.values())
        self.status.setText(f"Klaar in {time.time() - self.t0:.0f} s — {tot} mediabestanden geanalyseerd.")
        self.bclean.setEnabled(tot > 0)
        self.update_summary()

    def update_summary(self):
        dl = [it for k in KINDS for it in self.items[k] if it.delete]
        self.summary.setText(f"Gemarkeerd om te verwijderen: {len(dl)} bestanden · {fmt_size(sum(i.size for i in dl))}"
                             if dl else "Nog niets gemarkeerd om te verwijderen.")
        self.sum_icon.setPixmap(ui.pixmap("broom", ui.ORANGE, 24) if dl else ui.pixmap("check_circle", ui.GREEN, 24))

    # — opruimen —
    def cleanup(self):
        dlg = CleanupDialog(self, self.items, self.settings, self.covers)
        if dlg.exec() != QDialog.Accepted:
            return
        self.save_settings()
        self.run_ops(dlg.ops, self.settings.get("remove_empty", True))

    def run_ops(self, ops, remove_empty, undo=False, log_src=None, quiet=False):
        stops = self.roots() + [self.settings.get(f"org_{k}_dir", "") for k in KINDS] + \
                [self.settings.get("quarantine_dir", "")]
        self.pd = QProgressDialog("Bezig…", "Stoppen", 0, len(ops), self)
        self.pd.setWindowTitle(APP_NAME)
        self.pd.setWindowModality(Qt.WindowModal)
        self.pd.setMinimumDuration(0)
        self.ow = OpsWorker(ops, [s for s in stops if s], remove_empty, undo, log_src)
        self.ow.prog.connect(lambda a, b, m: (self.pd.setMaximum(b), self.pd.setValue(a), self.pd.setLabelText(m)))
        self.pd.canceled.connect(lambda: setattr(self.ow, "cancel", True))
        self.ow.finished_ops.connect(lambda d, e, log: self.ops_done(d, e, log, undo, quiet))
        self.ow.start()

    def ops_done(self, done, errors, log, undo, quiet=False):
        self.pd.close()
        gone = {op["src"] for op in done if op["op"] in ("trash", "delete", "quarantine", "remove_copy")}
        moved = {op["src"]: op["dst"] for op in done if op["op"] == "move"}
        tagged = {op["src"]: op["tags"] for op in done if op["op"] == "tag"}
        embedded = {op["src"] for op in done if op["op"] == "embed"}
        reread = {op["src"] for op in done if op["op"] in ("untag", "unembed")}
        newcov = defaultdict(list)
        for k in KINDS:
            keep = []
            for it in self.items[k]:
                if it.path in gone:
                    continue
                if it.path in tagged:
                    e = apply_tag_values(it, tagged[it.path])
                    for f, _ in FIELD_MAP:
                        setattr(it, f, getattr(e, f))
                    it.rec, it.rec_status = "", "tags opgeslagen"
                if it.path in embedded:
                    it.has_art = True
                if it.path in moved:
                    it.path = moved[it.path]
                if it.path in reread or it.path in tagged:
                    try:
                        it.size, it.mtime = os.path.getsize(it.path), os.path.getmtime(it.path)
                    except OSError:
                        pass
                    if it.path in reread:
                        for f, _ in FIELD_MAP:
                            setattr(it, f, 0 if f in ("track", "disc") else "")
                        it.mbid = it.rel_id = ""
                        probe(it)
                keep.append(it)
            self.items[k] = keep
            if not quiet:
                self.groups[k] = group_items(keep, self.similar.isChecked(), self.thr.currentData()) if not undo else []
            sel = self.tab[k].selected_items()
            self.tab[k].set_data(self.items[k], self.groups[k])
            self.tab[k].reselect(sel)
        for d, files in self.covers.items():
            for f in files:
                if f in gone:
                    continue
                f2 = moved.get(f, f)
                newcov[os.path.normcase(os.path.dirname(f2) if os.path.basename(os.path.dirname(f2)).lower()
                                        not in ART_DIRS else os.path.dirname(os.path.dirname(f2)))].append(f2)
        for op in done:
            if op["op"] == "copy" and op.get("kind") == "cover":
                newcov[os.path.normcase(os.path.dirname(op["dst"]))].append(op["dst"])
        self.covers = dict(newcov)
        self.sd.set_library(self.items["audio"])
        if quiet and not errors:
            self.status.setText(f"✓ Opgeslagen ({len(done)} wijzigingen) — terugdraaien kan met 'Laatste opruiming ongedaan maken'.")
            self.update_summary()
            return
        msg = f"{len(done)} acties uitgevoerd."
        if errors:
            msg += f"\n{len(errors)} mislukt, bijv.:\n" + "\n".join(f"• {os.path.basename(o['src'])}: {e}"
                                                                     for o, e in errors[:8])
        if log:
            msg += f"\n\nLogboek (voor ongedaan maken):\n{log}"
        if undo:
            msg += "\n\nScan opnieuw om het actuele overzicht te zien."
        QMessageBox.information(self, APP_NAME, msg)
        self.update_summary()

    def undo_last(self):
        logs = sorted(p for p in LOG_DIR.glob("opruiming_*.json") if ".ongedaan" not in p.name) if LOG_DIR.exists() else []
        if not logs:
            return QMessageBox.information(self, APP_NAME, "Er is geen opruiming om ongedaan te maken.")
        data = json.loads(logs[-1].read_text(encoding="utf-8"))
        rev, skipped = [], 0
        for op in reversed(data["ops"]):
            if op["op"] in ("move", "quarantine"):
                rev.append({"op": "move", "src": op["dst"], "dst": op["src"]})
            elif op["op"] == "copy":
                rev.append({"op": "remove_copy", "src": op["dst"]})
            elif op["op"] == "tag":
                rev.append({"op": "untag", "src": op["src"], "old": op.get("old", {})})
            elif op["op"] == "embed":
                rev.append({"op": "unembed", "src": op["src"], "backup": op.get("backup")})
            elif op["op"] in ("trash", "delete"):
                skipped += 1
        extra = f"\n\n{skipped} bestanden gingen naar de Prullenbak/definitief weg; " \
                f"die zet je zelf terug via de Prullenbak." if skipped else ""
        if QMessageBox.question(self, APP_NAME, f"Opruiming van {data['tijd'][:16].replace('T', ' ')} terugdraaien?\n"
                                f"{len(rev)} bestanden gaan terug naar hun oude plek.{extra}") != QMessageBox.Yes:
            return
        self.run_ops(rev, True, undo=True, log_src=str(logs[-1]))

    # — herkenning, tracklijsten, CD —
    def update_fpcalc(self, *_):
        self.fpcalc = mz.find_fpcalc(APP_DIR, SCRIPT_DIR)
        key = bool(self.akey.text().strip())
        parts = []
        if key:
            parts.append(f"<span style='color:{ui.GREEN}'>✓ Sleutel ingevuld</span>")
        else:
            parts.append(f"<span style='color:{ui.MUTED}'>Geen sleutel (herkenning uit)</span>")
        if not self.fpcalc:
            parts.append("<span style='color:#ffcc66'>fpcalc wordt bij eerste gebruik gedownload</span>")
        self.fp_lbl.setText(" · ".join(parts))
        self.fp_lbl.setToolTip("fpcalc (Chromaprint): " + (self.fpcalc or "nog niet aanwezig"))

    def key_help(self):
        QMessageBox.information(self, APP_NAME,
            "Muziekherkenning werkt via AcoustID (open database, gebruikt door MusicBrainz Picard).\n\n"
            "1. Klik op 'Sleutel aanvragen' en log in met een MusicBrainz- of Google-account.\n"
            "2. Maak een applicatie aan (naam bijv. MediaSorteer) en kopieer de 'API key'.\n"
            "3. Plak hem hier. Hij wordt alleen op deze pc bewaard.")

    def show_section(self, which):
        self.top.setVisible(which != "results")
        {"scan": self.nav_scan, "results": self.nav_res, "settings": self.nav_set}[which].setChecked(True)
        if which == "settings":
            ui.glow(self.set_card, ui.ACCENT, 40, 220)
            QTimer.singleShot(1400, lambda: self.set_card.setGraphicsEffect(None))
            self.akey.setFocus() if not self.akey.text() else self.min_a.setFocus()
        elif which == "results":
            self.tabs.setFocus()

    def about(self):
        d = QDialog(self)
        d.setWindowTitle(f"Over {APP_NAME}")
        d.setMinimumWidth(520)
        v = QVBoxLayout(d)
        h = QHBoxLayout()
        logo = next((SCRIPT_DIR / n for n in ("wapen.png", "logo.png") if (SCRIPT_DIR / n).exists()), None)
        lg = QLabel()
        lg.setPixmap(QPixmap(str(logo)).scaled(110, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation) if logo
                     else ui.pixmap("folder_search", ui.ACCENT, 96, glow=True))
        h.addWidget(lg)
        t = QLabel(f"<div style='font-size:22px;font-weight:700'>{APP_NAME} <span style='color:{ui.ACCENT}'>{VERSION}</span></div>"
                   f"<div style='color:{ui.MUTED}'>Dubbele media vinden · Beste kwaliteit bewaren · Netjes indelen</div>"
                   "<br>Gemaakt door <b>Joris Zuijdervliet — ENDLESS</b>")
        t.setWordWrap(True)
        h.addWidget(t, 1)
        v.addLayout(h)
        tools = [("ffmpeg / ffprobe", FFMPEG), ("fpcalc (Chromaprint)", self.fpcalc), ("send2trash", send2trash)]
        rows = [(n, f"<span style='color:{ui.GREEN}'>aanwezig</span>" if ok else
                 "<span style='color:#ffcc66'>ontbreekt</span>") for n, ok in tools]
        rows += [("Herkenning", "AcoustID + MusicBrainz"), ("Albumhoezen", "Cover Art Archive"),
                 ("Gegevensmap", str(APP_DIR))]
        info = QLabel(ui.info_table(rows))
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(info)
        b = QPushButton("Sluiten")
        b.clicked.connect(d.accept)
        v.addWidget(b, 0, Qt.AlignRight)
        d.exec()

    def showEvent(self, e):
        super().showEvent(e)
        ui.dark_titlebar(self)

    def ensure_fpcalc(self):
        if self.fpcalc:
            return True
        if not IS_WIN:
            QMessageBox.warning(self, APP_NAME, "Installeer 'fpcalc' (Chromaprint), bijv. 'sudo apt install libchromaprint-tools'.")
            return False
        if QMessageBox.question(self, APP_NAME, "Voor herkenning is fpcalc (Chromaprint, ±2 MB, open source) nodig.\n"
                                "Nu downloaden?") != QMessageBox.Yes:
            return False
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            mz.download_fpcalc(APP_DIR)
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Downloaden mislukt: {e}\n\nInstalleer handmatig: winget install AcoustID.Chromaprint")
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.update_fpcalc()
        return bool(self.fpcalc)

    def busy(self, worker, done_cb, label):
        if getattr(self, "bg", None) and self.bg.isRunning():
            QMessageBox.information(self, APP_NAME, "Er loopt al een taak op de achtergrond.")
            return
        self.bg = worker
        self.bstop.setEnabled(True)
        self.bstop.clicked.disconnect()
        self.bstop.clicked.connect(lambda: setattr(worker, "cancel", True))
        worker.prog.connect(self.on_prog)
        worker.failed.connect(lambda m: (self._bg_done(), QMessageBox.critical(self, APP_NAME, m[:1500])))
        worker.result.connect(lambda r: (self._bg_done(), done_cb(r)))
        self.status.setText(label)
        self.pbar.setRange(0, 0)
        worker.start()

    def _bg_done(self):
        self.bstop.clicked.disconnect()
        self.bstop.clicked.connect(self.stop_scan)
        self.scan_done()

    def recognize(self, its):
        if not its:
            return QMessageBox.information(self, APP_NAME, "Geen nummers om te herkennen.")
        key = self.akey.text().strip()
        if not key:
            return QMessageBox.information(self, APP_NAME,
                "Voor herkenning is een gratis AcoustID-sleutel nodig:\n\n"
                "1. Ga naar acoustid.org/new-application (inloggen met MusicBrainz- of Google-account)\n"
                "2. Vul bij 'Name' bijv. MediaSorteer in en kopieer de 'API key'\n"
                "3. Plak de sleutel in het veld 'AcoustID-sleutel'.")
        if not self.ensure_fpcalc():
            return
        self.save_settings()
        mins = len(its) * 0.4 / 60
        if len(its) > 50 and QMessageBox.question(self, APP_NAME, f"{len(its)} nummers herkennen? Dat duurt ongeveer "
                                                  f"{max(1, round(mins))} minuten (je kunt tussendoor stoppen).") != QMessageBox.Yes:
            return
        fp = self.fpcalc
        self.busy(FuncWorker(lambda p, c: (recognize_items(its, key, fp, p, c), its)), self.recognized,
                  f"{len(its)} nummers herkennen…")

    def recognized(self, res):
        n, its = res
        self.groups["audio"] = group_items(self.items["audio"], self.similar.isChecked(), self.thr.currentData())
        self.tab["audio"].set_data(self.items["audio"], self.groups["audio"], self.tl)
        errs = [it.rec_status for it in its if it.rec_status.startswith("fout")]
        nomatch = sum(1 for it in its if it.rec_status == "niet herkend")
        self.status.setText(f"{n} van {len(its)} nummers herkend.")
        msg = f"{n} van {len(its)} nummers herkend.\n{nomatch} niet gevonden in de database.\n{len(errs)} fouten."
        if errs:
            msg += "\n\nEerste fout:\n" + errs[0]
            if "invalid" in errs[0].lower() or "api key" in errs[0].lower():
                msg += "\n\n→ De AcoustID-sleutel klopt niet. Kopieer de 'API key' van je applicatie op acoustid.org."
        if n:
            if QMessageBox.question(self, APP_NAME, msg + "\n\nHerkende tags nu bekijken en opslaan?") == QMessageBox.Yes:
                self.apply_recognition([it for it in its if it.rec])
        else:
            QMessageBox.information(self, APP_NAME, msg)

    def apply_recognition(self, its):
        its = [it for it in its if it.rec]
        if not its:
            return QMessageBox.information(self, APP_NAME, "Geen herkende nummers om op te slaan.")
        dlg = RecApplyDialog(self, its)
        if dlg.exec() != QDialog.Accepted or not dlg.ops:
            return
        self.run_ops(dlg.ops, False, quiet=len(dlg.ops) <= 3)

    def save_tag_edit(self, ops):
        if ops:
            self.run_ops(ops, False, quiet=True)

    def get_tracklists(self, rel_ids):
        rel_ids = sorted(set(rel_ids))
        if not rel_ids:
            return QMessageBox.information(self, APP_NAME, "Nog geen herkende albums. Laat eerst nummers herkennen "
                                                           "(of gebruik bestanden met MusicBrainz-tags).")
        self.busy(FuncWorker(lambda p, c: fetch_tracklists(rel_ids, p, c)), self.got_tracklists,
                  f"{len(rel_ids)} tracklijsten ophalen bij MusicBrainz…")

    def got_tracklists(self, tl):
        self.tl = tl
        t = self.tab["audio"]
        t.set_data(self.items["audio"], self.groups["audio"], tl)
        t.view.setCurrentIndex(t.view.findData("albums"))
        self.status.setText("Tracklijsten bijgewerkt — zie 'Albums: ontbrekend / kapot'.")

    def show_skipped(self):
        d = QDialog(self)
        d.setWindowTitle("Overgeslagen spel- en programmamappen")
        d.resize(900, 500)
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel("Deze mappen zijn niet gescand. Wil je er toch één scannen? Voeg hem toe via "
                             "'+ Map toevoegen' en zet 'Spellen en programma's overslaan' uit."))
        tw = QTableWidget(len(self.skipped), 2)
        tw.setHorizontalHeaderLabels(["Map", "Reden"])
        tw.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        tw.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        tw.verticalHeader().hide()
        for r, (p, why) in enumerate(sorted(self.skipped)):
            tw.setItem(r, 0, QTableWidgetItem(p))
            tw.setItem(r, 1, QTableWidgetItem(why))
        lay.addWidget(tw)
        d.exec()

    def open_cd(self):
        self.save_settings()
        CdDialog(self).exec()

    def closeEvent(self, e):
        self.sd.save()
        self.save_settings()
        if self.worker and self.worker.isRunning():
            self.worker.cancel = True
            self.worker.wait(3000)
        super().closeEvent(e)


def app_style():
    return ui.stylesheet(ui.write_qss_assets(APP_DIR / "ui"))


def setup_app(app):
    app.setApplicationName(APP_NAME)
    app.setStyle(QStyleFactory.create("Fusion"))
    APP_DIR.mkdir(exist_ok=True)
    app.setStyleSheet(app_style())
    app._icons = ui.AutoIcons()
    app.installEventFilter(app._icons)


def main():
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = QApplication(sys.argv)
    setup_app(app)
    global MAIN
    w = MainWindow()
    MAIN = w
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
