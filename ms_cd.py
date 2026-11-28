# -*- coding: utf-8 -*-
"""MediaSorteer — audio-CD lezen (Windows): inhoudsopgave, MusicBrainz disc-ID en rippen naar WAV."""
import os
import base64
import ctypes
import hashlib
import string
import wave

SECTOR = 2352                     # bytes per CD-audiosector (1/75 s, 16-bit stereo 44,1 kHz)
FRAMES_PER_SEC = 75


def disc_id(first, last, leadout, offsets):
    """MusicBrainz disc-ID. offsets/leadout in sectoren inclusief de 150 pre-gap."""
    arr = [0] * 99
    for j, o in enumerate(offsets):
        arr[first - 1 + j] = o
    s = "%02X%02X%08X" % (first, last, leadout) + "".join("%08X" % x for x in arr)
    b = base64.b64encode(hashlib.sha1(s.encode("ascii")).digest()).decode("ascii")
    return b.replace("+", ".").replace("/", "_").replace("=", "-")


def toc_string(first, last, leadout, offsets):
    return " ".join(str(x) for x in [first, last, leadout, *offsets])


def cd_drives():
    if os.name != "nt":
        return []
    k32 = ctypes.windll.kernel32
    return [f"{c}:" for c in string.ascii_uppercase if k32.GetDriveTypeW(f"{c}:\\") == 5]


if os.name == "nt":
    from ctypes import wintypes

    GENERIC_READ = 0x80000000
    FILE_SHARE_READ, FILE_SHARE_WRITE = 1, 2
    OPEN_EXISTING = 3
    IOCTL_CDROM_READ_TOC = 0x00024000
    IOCTL_CDROM_RAW_READ = 0x0002403E
    CDDA = 2
    INVALID = ctypes.c_void_p(-1).value

    class TRACK_DATA(ctypes.Structure):
        _fields_ = [("Reserved", ctypes.c_ubyte), ("ControlAdr", ctypes.c_ubyte),
                    ("TrackNumber", ctypes.c_ubyte), ("Reserved1", ctypes.c_ubyte),
                    ("Address", ctypes.c_ubyte * 4)]

    class CDROM_TOC(ctypes.Structure):
        _fields_ = [("Length", ctypes.c_ubyte * 2), ("FirstTrack", ctypes.c_ubyte),
                    ("LastTrack", ctypes.c_ubyte), ("TrackData", TRACK_DATA * 100)]

    class RAW_READ_INFO(ctypes.Structure):
        _fields_ = [("DiskOffset", ctypes.c_longlong), ("SectorCount", wintypes.ULONG),
                    ("TrackMode", ctypes.c_int)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                     ctypes.c_void_p]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]


class AudioCD:
    """Gebruik:  with AudioCD('D:') as cd: cd.toc ...  cd.rip_track(n, 'x.wav')"""

    def __init__(self, drive):
        if os.name != "nt":
            raise RuntimeError("CD direct uitlezen werkt alleen op Windows. Gebruik 'Map met geripte bestanden'.")
        self.drive = drive.rstrip("\\/")
        self.h = None

    def __enter__(self):
        self.h = _k32.CreateFileW(f"\\\\.\\{self.drive}", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                  None, OPEN_EXISTING, 0, None)
        if self.h in (None, INVALID):
            raise OSError(f"Kan station {self.drive} niet openen (fout {ctypes.get_last_error()})")
        self._read_toc()
        return self

    def __exit__(self, *a):
        if self.h not in (None, INVALID):
            _k32.CloseHandle(self.h)

    def _ioctl(self, code, inbuf, insize, outbuf, outsize):
        ret = wintypes.DWORD(0)
        ok = _k32.DeviceIoControl(self.h, code, inbuf, insize, outbuf, outsize, ctypes.byref(ret), None)
        if not ok:
            raise OSError(ctypes.get_last_error(), "DeviceIoControl mislukt")
        return ret.value

    def _read_toc(self):
        toc = CDROM_TOC()
        try:
            self._ioctl(IOCTL_CDROM_READ_TOC, None, 0, ctypes.byref(toc), ctypes.sizeof(toc))
        except OSError:
            raise OSError("Geen leesbare CD in het station.")
        self.first, last = toc.FirstTrack, toc.LastTrack
        tracks = []
        for i in range(last - self.first + 2):           # + lead-out (0xAA)
            td = toc.TrackData[i]
            m, s, f = td.Address[1], td.Address[2], td.Address[3]
            tracks.append({"number": td.TrackNumber, "data": bool((td.ControlAdr >> 4) & 0x4),
                           "abs": (m * 60 + s) * FRAMES_PER_SEC + f})          # incl. 150 pre-gap
        leadout = tracks.pop()["abs"]
        audio = [t for t in tracks if not t["data"]]
        # Enhanced CD: datasessie achteraan → lead-out van de audiosessie = start data − 11400
        if tracks and tracks[-1]["data"] and len(audio) < len(tracks):
            leadout = tracks[-1]["abs"] - 11400
        self.tracks = []
        for i, t in enumerate(audio):
            end = audio[i + 1]["abs"] if i + 1 < len(audio) else leadout
            self.tracks.append({"number": t["number"], "start": t["abs"] - 150, "sectors": end - t["abs"],
                                "seconds": (end - t["abs"]) / FRAMES_PER_SEC})
        self.last = audio[-1]["number"] if audio else last
        self.leadout = leadout
        offsets = [t["abs"] for t in audio]
        self.disc_id = disc_id(self.first, self.last, leadout, offsets)
        self.toc = toc_string(self.first, self.last, leadout, offsets)

    def read_sectors(self, lba, count, retries=4):
        buf = ctypes.create_string_buffer(SECTOR * count)
        info = RAW_READ_INFO(lba * 2048, count, CDDA)
        last = None
        for _ in range(retries):
            try:
                n = self._ioctl(IOCTL_CDROM_RAW_READ, ctypes.byref(info), ctypes.sizeof(info), buf, SECTOR * count)
                return buf.raw[:n or SECTOR * count], None
            except OSError as e:
                last = e
        return None, last

    def rip_track(self, number, wav_path, progress=None, cancelled=lambda: False, chunk=20):
        t = next(x for x in self.tracks if x["number"] == number)
        errors = 0
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(44100)
            pos, end = t["start"], t["start"] + t["sectors"]
            while pos < end:
                if cancelled():
                    raise InterruptedError
                n = min(chunk, end - pos)
                data, err = self.read_sectors(pos, n)
                if data is None:                       # blok mislukt → sector voor sector, rest stilte
                    data = b""
                    for k in range(n):
                        d, e = self.read_sectors(pos + k, 1, retries=8)
                        if d is None:
                            errors += 1
                            d = b"\x00" * SECTOR
                        data += d
                w.writeframes(data)
                pos += n
                if progress:
                    progress((pos - t["start"]) / t["sectors"])
        return errors


def wav_from_tracks_ok(path):
    try:
        with wave.open(path) as w:
            return w.getnframes() > 0
    except Exception:
        return False

