"""Replace the film's spoken lines with Kokoro-82M voices (Apache-2.0), each fitted into its original time slot.
Run after choreo.py and before sound.py, with a Python that has mlx-audio and misaki[en] plus espeak:
    python revoice.py
"""
import json, pathlib, wave
import numpy as np
from mlx_audio.tts.utils import load_model

OUT = pathlib.Path(__file__).resolve().parent / "out"
SR = 24000
VOICES = {("Lamp", "en"): "af_heart", ("G1", "en"): "bm_george", ("Lamp", "es"): "ef_dora", ("G1", "es"): "em_alex",
          ("Lamp", "fr"): "ff_siwis", ("G1", "fr"): "am_michael", ("Lamp", "ja"): "jf_alpha"}
# Japanese text-to-phoneme needs an extra package, so the one Japanese line is given as phonemes.
PHONEMES = {"こんにちは！おかえりなさい。": "koɲɲiʨiβa! okaeɾinasai."}

model = load_model("mlx-community/Kokoro-82M-bf16")


def speak(text, who, lang, speed):
    voice = VOICES[who, lang]
    if lang == "ja":
        pipe = model._get_pipeline("a")
        parts = [r.audio for r in pipe.generate_from_tokens(tokens=PHONEMES[text], voice=voice, speed=speed)]
    else:
        code = {"en": "b" if voice[0] == "b" else "a", "es": "e", "fr": "f"}[lang]
        parts = [r.audio for r in model.generate(text, voice=voice, lang_code=code, speed=speed)]
    x = np.concatenate([np.array(p, dtype=np.float32).reshape(-1) for p in parts])
    loud = np.nonzero(np.abs(x) > 0.01 * np.abs(x).max())[0]
    return x[max(0, loud[0] - 400): loud[-1] + 1600]


lines = json.loads((OUT / "cues.json").read_text())["speech"]
for i, s in enumerate(lines):
    slot = (lines[i + 1]["t"] if i + 1 < len(lines) else s["t"] + s["dur"] + 1.5) - s["t"] - 0.04
    speed = 1.0
    x = speak(s["text"], s["who"], s["lang"], speed)
    while len(x) / SR > slot and speed < 1.5:
        speed = min(1.5, speed * max(1.03, len(x) / SR / slot))
        x = speak(s["text"], s["who"], s["lang"], speed)
    with wave.open(str(OUT / "audio" / s["file"]), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    flag = "  OVERLAPS" if len(x) / SR > slot else ""
    print("%-12s %5.2fs (was %5.2f, room %5.2f) x%.2f%s" % (s["file"], len(x) / SR, s["dur"], slot, speed, flag))
