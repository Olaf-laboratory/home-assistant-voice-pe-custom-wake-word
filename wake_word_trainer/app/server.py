"""Wake Word Trainer – web page (HA ingress on 8099, HTTPS with token on 8765 for the browser microphone)."""
import json
import os
import secrets
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, "/app")
import trainer  # noqa: E402

PROJ, SHARE = trainer.PROJ, trainer.SHARE
LOG = SHARE / "train.log"
INGRESS_IP = "172.30.32.2"
TOKEN_FILE = Path("/data/token")
DEFAULTS = {"wake_word": "", "spellings": "", "language": "en_US", "cutoff": 0.97, "sliding_window": 5}
proc = None

if not TOKEN_FILE.exists():
    TOKEN_FILE.write_text(secrets.token_urlsafe(24))
TOKEN = TOKEN_FILE.read_text().strip()


def settings():
    f = PROJ / "settings.json"
    s = dict(DEFAULTS)
    if f.exists():
        s.update(json.loads(f.read_text()))
    return s


def save_settings(new):
    PROJ.mkdir(parents=True, exist_ok=True)
    s = settings()
    for k in DEFAULTS:
        if k in new:
            s[k] = new[k]
    s["cutoff"] = min(0.999, max(0.5, float(s["cutoff"])))
    s["sliding_window"] = min(20, max(1, int(s["sliding_window"])))
    (PROJ / "settings.json").write_text(json.dumps(s, indent=2, ensure_ascii=False))
    return s


def languages():
    try:
        allv = json.loads((trainer.CACHE / "voices.json").read_text())
    except (OSError, ValueError):
        return []
    langs = {}
    for v in allv.values():
        l = v["language"]
        e = langs.setdefault(l["code"], {"code": l["code"], "name": f"{l['name_english']} ({l['country_english']})",
                                         "voices": 0, "speakers": 0})
        e["voices"] += 1
        e["speakers"] += v["num_speakers"]
    return sorted(langs.values(), key=lambda x: x["name"])


def fetch_voices_list():
    try:
        trainer.CACHE.mkdir(parents=True, exist_ok=True)
        trainer.download(trainer.VOICES_URL, trainer.CACHE / "voices.json")
    except Exception as e:  # noqa: BLE001
        print("voices.json download failed:", e, flush=True)


def recordings(kind):
    d = PROJ / kind
    if not d.exists():
        return []
    out = []
    for f in sorted(d.glob("*.wav")):
        try:
            import wave
            with wave.open(str(f)) as w:
                sec = w.getnframes() / w.getframerate()
        except Exception:  # noqa: BLE001
            sec = 0
        out.append({"name": f.name, "seconds": round(sec, 1)})
    return out


def convert(raw: bytes, kind: str):
    """Any audio (webm/ogg/m4a/mp3/wav) → 16 kHz mono wav. Positives: silence trimmed at both ends."""
    d = PROJ / kind
    d.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d_%H%M%S") + f"_{secrets.token_hex(2)}.wav"
    with tempfile.NamedTemporaryFile(delete=False) as t:
        t.write(raw)
    af = ["-ac", "1", "-ar", "16000", "-sample_fmt", "s16"]
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", t.name, *af, str(d / name)],
                       capture_output=True, text=True)
    os.unlink(t.name)
    if r.returncode != 0:
        raise ValueError("Cannot read this audio file: " + r.stderr[-300:])
    if kind == "positive":
        trim_silence(d / name)
    return name


def trim_silence(path, pad_s=0.15, rel_db=-35.0):
    """Cut silence at both ends: keep 20 ms frames louder than (loudest frame + rel_db), plus padding."""
    import wave
    import numpy as np
    with wave.open(str(path)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    fr = 320
    n = len(a) // fr
    if n < 3:
        return
    rms = np.sqrt((a[: n * fr].astype(np.float32).reshape(n, fr) ** 2).mean(axis=1)) + 1e-3
    db = 20 * np.log10(rms)
    loud = np.where(db >= db.max() + rel_db)[0]
    pad = int(pad_s * 16000)
    start, end = max(0, loud[0] * fr - pad), min(len(a), (loud[-1] + 1) * fr + pad)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(a[start:end].tobytes())


def state():
    st = {}
    try:
        st = json.loads(trainer.STATUS.read_text())
    except (OSError, ValueError):
        pass
    if st.get("running") and (proc is None or proc.poll() is not None):
        st.update(running=False, stage="error", message="Training process stopped")
    return {"settings": settings(), "languages": languages(), "positive": recordings("positive"),
            "negative": recordings("negative"), "status": st, "token": TOKEN,
            "output_exists": (trainer.OUT / "result.json").exists()}


def start_training():
    global proc
    if proc is not None and proc.poll() is None:
        raise ValueError("Training is already running")
    s = settings()
    if not s["wake_word"].strip():
        raise ValueError("Type the wake word first")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    trainer.STATUS.write_text(json.dumps({"running": True, "stage": "start", "message": "Starting …",
                                          "progress": 0, "time": time.time()}))
    log = open(LOG, "w")
    proc = subprocess.Popen([sys.executable, "-u", "/app/trainer.py"], stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=True)


def stop_training():
    if proc is not None and proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
    trainer.STATUS.write_text(json.dumps({"running": False, "stage": "error", "message": "Cancelled",
                                          "time": time.time()}))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def allowed(self):
        if self.client_address[0] == INGRESS_IP:
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return secrets.compare_digest(q.get("t", [""])[0] or self.headers.get("X-Token", ""), TOKEN)

    def send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        u = urllib.parse.urlparse(self.path)
        parts = [p for p in u.path.split("/") if p]
        return parts, urllib.parse.parse_qs(u.query)

    def do_GET(self):
        if not self.allowed():
            return self.send(403, "Forbidden – open the page from Home Assistant", "text/plain")
        parts, q = self.route()
        if not parts or parts == ["index.html"]:
            return self.send(200, Path("/app/index.html").read_bytes(), "text/html; charset=utf-8")
        if parts == ["api", "state"]:
            return self.send(200, state())
        if parts == ["api", "log"]:
            txt = LOG.read_text(errors="replace")[-20000:] if LOG.exists() else ""
            return self.send(200, txt, "text/plain; charset=utf-8")
        if len(parts) == 4 and parts[:2] == ["api", "audio"] and parts[2] in ("positive", "negative"):
            f = PROJ / parts[2] / Path(parts[3]).name
            if f.exists():
                return self.send(200, f.read_bytes(), "audio/wav")
        if len(parts) == 3 and parts[:2] == ["api", "result"]:
            f = trainer.OUT / Path(parts[2]).name
            if f.exists() and f.suffix in (".tflite", ".json"):
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{f.name}"')
                data = f.read_bytes()
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
        if parts == ["api", "evaluate"]:
            m = Path(q.get("model", [""])[0])
            if not (str(m).startswith(("/share/", "/homeassistant/")) and m.suffix == ".tflite" and m.exists()):
                return self.send(400, {"error": "model must be a .tflite under /share or /homeassistant"})
            try:
                nd = q.get("negatives", [""])[0]
                if nd and not nd.startswith("/share/"):
                    raise ValueError("negatives must be a folder under /share")
                return self.send(200, trainer.evaluate(m, int(q.get("window", ["5"])[0]), nd or None))
            except Exception as e:  # noqa: BLE001
                return self.send(400, {"error": str(e)})
        if parts == ["api", "preview"]:
            try:
                return self.send(200, self.make_preview(q.get("text", [""])[0]), "audio/wav")
            except Exception as e:  # noqa: BLE001
                return self.send(400, {"error": str(e)})
        return self.send(404, {"error": "not found"})

    def make_preview(self, text):
        import io
        import random
        import wave
        from piper_tts import PiperVoice
        s = settings()
        text = text or s["spellings"].split(";")[0] or s["wake_word"]
        if not text.strip():
            raise ValueError("Type the wake word first")
        vs = trainer.voices_for(s["language"])
        if not vs:
            raise ValueError("No Piper voice for this language")
        v = random.choice(vs)
        onnx = [p for p in v["files"] if p.endswith(".onnx")][0]
        d = trainer.CACHE / "voices"
        d.mkdir(parents=True, exist_ok=True)
        m = trainer.download(f"{trainer.HF}/rhasspy/piper-voices/resolve/main/{onnx}", d / Path(onnx).name)
        trainer.download(f"{trainer.HF}/rhasspy/piper-voices/resolve/main/{onnx}.json", d / (Path(onnx).name + ".json"))
        voice = PiperVoice.load(str(m))
        spk = random.randrange(v["num_speakers"]) if v["num_speakers"] > 1 else None
        audio = trainer.synth_one(voice, text, spk)
        buf = io.BytesIO()
        import numpy as np
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(np.clip(audio, -32768, 32767).astype(np.int16).tobytes())
        return buf.getvalue()

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {"error": "forbidden"})
        parts, q = self.route()
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n) if n else b""
        try:
            if parts == ["api", "settings"]:
                return self.send(200, save_settings(json.loads(body)))
            if len(parts) == 3 and parts[:2] == ["api", "upload"] and parts[2] in ("positive", "negative"):
                if n > 200 * 1024 * 1024:
                    raise ValueError("File too large (max 200 MB)")
                return self.send(200, {"name": convert(body, parts[2])})
            if parts == ["api", "train"]:
                start_training()
                return self.send(200, {"ok": True})
            if parts == ["api", "cancel"]:
                stop_training()
                return self.send(200, {"ok": True})
        except Exception as e:  # noqa: BLE001
            return self.send(400, {"error": str(e)})
        return self.send(404, {"error": "not found"})

    def do_DELETE(self):
        if not self.allowed():
            return self.send(403, {"error": "forbidden"})
        parts, _ = self.route()
        if len(parts) == 4 and parts[:2] == ["api", "audio"] and parts[2] in ("positive", "negative"):
            f = PROJ / parts[2] / Path(parts[3]).name
            f.unlink(missing_ok=True)
            return self.send(200, {"ok": True})
        return self.send(404, {"error": "not found"})


def serve_https():
    srv = ThreadingHTTPServer(("0.0.0.0", 8765), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain("/data/tls/cert.pem", "/data/tls/key.pem")
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


if __name__ == "__main__":
    PROJ.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=fetch_voices_list, daemon=True).start()
    threading.Thread(target=serve_https, daemon=True).start()
    print("Wake Word Trainer started.", flush=True)
    print(f"Recording page for phone/PC (microphone): https://<home-assistant-ip>:8765/?t={TOKEN}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8099), H).serve_forever()
