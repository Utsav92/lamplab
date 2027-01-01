"""What is playing. Built-in tracks are synthesised in the page (original, no files); songs are the user's own files
in build/music; "tap" means dance to something playing elsewhere, at a tapped beat."""
import pathlib, re

DIR = pathlib.Path(__file__).resolve().parents[2] / "build/music"
TYPES = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav", ".flac": "audio/flac",
         ".ogg": "audio/ogg"}
# id: (title, beats per minute, dance)
TRACKS = {"groove": ("Desk Groove", 108, "groove"), "jazz": ("Lamplight Swing", 96, "jazz"),
          "waltz": ("Shade Waltz", 90, "waltz"), "bounce": ("Bulb Bounce", 120, "bounce"),
          "hype": ("Full Wattage", 128, "hype"), "chill": ("Night Light", 76, "jazz")}


def songs():
    return sorted(p.name for p in DIR.glob("*") if p.suffix.lower() in TYPES) if DIR.exists() else []


def save(name, data):
    """Keep an uploaded song. -> the stored file name."""
    p = pathlib.Path(name.replace("\\", "/")).name
    stem, ext = re.sub(r"[^\w\- ']", "_", pathlib.Path(p).stem)[:60].strip() or "song", pathlib.Path(p).suffix.lower()
    if ext not in TYPES:
        raise ValueError("not an audio file (mp3, m4a, aac, wav, flac, ogg)")
    if len(songs()) >= 100:
        raise ValueError("the song folder is full")
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / (stem + ext)).write_bytes(data)
    return stem + ext


def read(name):
    if name not in songs():                           # only files that are really in the folder
        return None, None
    return (DIR / name).read_bytes(), TYPES[pathlib.Path(name).suffix.lower()]
