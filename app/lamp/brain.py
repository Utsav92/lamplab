"""Local language and vision models (MLX). Weights are reused from a folder already on this Mac; nothing is downloaded.

Set LAMPLAB_MODELS to use another folder holding qwen3-4b/ and qwen2.5-vl-3b/.
"""
import io, json, os, pathlib, queue, re, threading, traceback

ROOT = pathlib.Path(__file__).resolve().parents[2]
CANDIDATES = [os.environ.get("LAMPLAB_MODELS"), ROOT / "models", pathlib.Path.home() / "AgentMac/.build/models-app"]


def find(name):
    for d in CANDIDATES:
        if d and (pathlib.Path(d) / name / "config.json").exists():
            return pathlib.Path(d) / name
    return None


def parse_json(text):
    text = re.sub(r"(?s)<think>.*?</think>", "", text)
    a = text.find("{")
    if a >= 0:
        try:
            return json.JSONDecoder().raw_decode(text[a:])[0]
        except ValueError:
            pass
    m = re.search(r'"say"\s*:\s*"((?:[^"\\]|\\.)*)', text)
    return {"say": m.group(1) if m else text.strip()[:300]}


class Brain:
    """All model work happens on one thread (MLX streams are per thread)."""

    def __init__(self):
        self.text_dir, self.vision_dir = find("qwen3-4b"), find("qwen2.5-vl-3b")
        self.speech_dir = find("whisper")
        self.jobs = queue.Queue()
        self.busy = False
        self.llm = self.vlm = None
        self.status = "ready to load" if self.text_dir else "no local model: built-in commands only"
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, fn):
        self.jobs.put(fn)

    def _run(self):
        while True:
            fn = self.jobs.get()
            self.busy = True
            try:
                fn()
            except Exception:
                traceback.print_exc()
            self.busy = False

    # ---- called only from jobs
    def chat(self, system, history, user, max_tokens=320):
        from mlx_lm import load, generate
        from mlx_lm.sample_utils import make_sampler
        if not self.text_dir:
            return None
        if self.llm is None:
            self.status = "loading language model"
            self.llm = load(str(self.text_dir))
        model, tok = self.llm
        msgs = [{"role": "system", "content": system}, *history, {"role": "user", "content": user}]
        prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, enable_thinking=False)
        self.status = "thinking"
        out = generate(model, tok, prompt=prompt, max_tokens=max_tokens, sampler=make_sampler(temp=0.4, top_p=0.9))
        self.status = "ready"
        return parse_json(out)

    def look(self, jpeg, question, max_tokens=220):
        if not self.vision_dir:
            return None
        from PIL import Image
        from mlx_vlm import load, generate
        from mlx_vlm.prompt_utils import apply_chat_template
        if self.vlm is None:
            self.status = "loading vision model"
            self.vlm = load(str(self.vision_dir))
        model, proc = self.vlm
        path = ROOT / "build/.look.jpg"
        im = Image.open(io.BytesIO(jpeg)).convert("RGB")
        im.thumbnail((896, 896))
        im.save(path, "JPEG")
        self.status = "looking"
        try:
            prompt = apply_chat_template(proc, model.config, question, num_images=1)
            out = generate(model, proc, prompt, image=[str(path)], max_tokens=max_tokens, temperature=0.2, verbose=False)
        finally:
            path.unlink(missing_ok=True)
        self.status = "ready"
        return getattr(out, "text", out).strip()

    def transcribe(self, wav):
        """Speech to text with Whisper, if its MLX weights are in models/whisper."""
        if not self.speech_dir:
            return ""
        import wave
        import numpy as np
        import mlx_whisper
        with wave.open(io.BytesIO(wav)) as w:
            if w.getframerate() != 16000 or w.getnchannels() != 1:
                return ""
            audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        self.status = "listening"
        out = mlx_whisper.transcribe(audio, path_or_hf_repo=str(self.speech_dir))
        self.status = "ready"
        return out.get("text", "").strip()
