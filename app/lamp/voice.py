"""Speech with the voices built into macOS (`say`), so nothing leaves the machine."""
import collections, functools, pathlib, re, subprocess, tempfile, threading, itertools

PREFER = {"en": "Samantha", "es": "Mónica", "fr": "Thomas", "de": "Anna", "it": "Alice", "pt": "Luciana", "hi": "Lekha",
          "ja": "Kyoko", "zh": "Tingting", "ko": "Yuna", "ar": "Majed", "ru": "Milena", "nl": "Xander", "pl": "Zosia",
          "tr": "Yelda", "ta": "Vani", "te": "Geeta", "bn": "Piya", "kn": "Soumya", "vi": "Linh", "th": "Kanya",
          "id": "Damayanti", "sv": "Alva", "da": "Sara", "fi": "Satu", "no": "Nora", "uk": "Lesya", "el": "Melina",
          "he": "Carmit", "ro": "Ioana"}
SCRIPTS = [("hi", r"[\u0900-\u097f]"), ("bn", r"[\u0980-\u09ff]"), ("ta", r"[\u0b80-\u0bff]"), ("te", r"[\u0c00-\u0c7f]"),
           ("kn", r"[\u0c80-\u0cff]"), ("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"),
           ("ar", r"[\u0600-\u06ff]"), ("he", r"[\u0590-\u05ff]"), ("th", r"[\u0e00-\u0e7f]"), ("el", r"[\u0370-\u03ff]"),
           ("ru", r"[\u0400-\u04ff]")]


@functools.lru_cache(1)
def voices():
    out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    have = {}
    for line in out.splitlines():
        m = re.match(r"(.+?)\s+([a-z]{2})[_-][A-Za-z0-9]+\s+#", line)
        if m:
            have.setdefault(m.group(2), []).append(m.group(1).strip())
    if "nb" in have:
        have["no"] = have["nb"]
    return have


def language_of(text, hint="en"):
    for lang, pat in SCRIPTS:                     # the script itself beats whatever the model claims
        if re.search(pat, text):
            return lang
    return (hint or "en")[:2].lower()


def voice_for(lang, wanted=None):
    have = voices()
    if wanted and lang == "en" and any(v.startswith(wanted) for v in have.get("en", [])):
        return next(v for v in have["en"] if v.startswith(wanted))
    names = have.get(lang) or have.get("en") or []
    pref = PREFER.get(lang, "")
    return next((v for v in names if v == pref), None) or next((v for v in names if v.startswith(pref)), None) or (names[0] if names else None)


class Voice:
    def __init__(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="lamplab-voice-"))
        self.ids = itertools.count(1)
        self.files = collections.OrderedDict()
        self.lock = threading.Lock()

    def speak(self, text, lang="en", wanted=None, rate=185):
        """-> (id, seconds) of a WAV, or (None, estimated seconds) if this Mac cannot say it."""
        text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\[\]*_#]", "", text).strip()[:700]
        estimate = max(1.2, len(text) / 14)
        if not text:
            return None, estimate
        name = voice_for(lang, wanted)
        with self.lock:
            i = next(self.ids)
        path = self.dir / ("%d.wav" % i)
        cmd = ["say", "-o", str(path), "--data-format=LEI16@22050", "-r", str(int(rate))]
        if name:
            cmd += ["-v", name]
        try:
            subprocess.run(cmd, input=text, text=True, check=True, timeout=60, capture_output=True)
            seconds = max(0.3, (path.stat().st_size - 4096) / 44100)
        except (OSError, subprocess.SubprocessError):
            return None, estimate
        with self.lock:
            self.files[i] = path
            while len(self.files) > 60:
                self.files.popitem(last=False)[1].unlink(missing_ok=True)
        return i, seconds

    def get(self, i):
        with self.lock:
            p = self.files.get(i)
        return p.read_bytes() if p and p.exists() else None
