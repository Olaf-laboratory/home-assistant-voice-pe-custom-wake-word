"""Wake word training pipeline (runs as a separate process, started by server.py).

Stages:
  1. download   – background noise, room impulse responses, negative feature sets (once, cached)
  2. voices     – Piper voices for the selected language (once, cached)
  3. synth      – synthetic positive samples (Piper, many voices / speeds / noise)
  4. features   – augmented spectrogram features: synthetic + your recordings (weighted)
  5. negatives  – your own negative recordings (TV, talking …) → features
  6. train      – microWakeWord model_train_eval (mixednet, streaming, int8)
  7. test       – held-out real recordings + your negatives → detection rate / false alarms
  8. export     – .tflite + .json manifest → /homeassistant/esphome/wake_words/
"""
import glob
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

SHARE = Path("/share/wake_word_trainer")
CACHE = SHARE / "cache"
PROJ = SHARE / "project"
WORK = PROJ / "work"
OUT = PROJ / "output"
ESPHOME_OUT = Path("/homeassistant/esphome/wake_words")
STATUS = Path("/data/status.json")
HF = "https://huggingface.co"
VOICES_URL = f"{HF}/rhasspy/piper-voices/resolve/main/voices.json"


def status(stage, msg, progress=None, **extra):
    data = {"running": True, "stage": stage, "message": msg, "progress": progress, "time": time.time()}
    data.update(extra)
    STATUS.write_text(json.dumps(data))
    print(f"[{stage}] {msg}", flush=True)


def run(cmd, **kw):
    print("$ " + (cmd if isinstance(cmd, str) else " ".join(cmd)), flush=True)
    subprocess.run(cmd, check=True, shell=isinstance(cmd, str), **kw)


def download(url, dest):
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    run(["wget", "-q", "-c", "-O", str(tmp), url])
    tmp.rename(dest)
    return dest


def to_16k_dir(src_glob, out_dir, limit=None):
    """Convert audio files to 16 kHz mono 16-bit wav with ffmpeg (parallel)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(glob.glob(src_glob, recursive=True))
    if limit:
        files = files[:limit]
    procs = []
    for i, f in enumerate(files):
        o = out_dir / (Path(f).stem + ".wav")
        if o.exists():
            continue
        procs.append(subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", f,
                                       "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(o)]))
        if len(procs) >= os.cpu_count():
            for p in procs:
                p.wait()
            procs = []
        if i % 500 == 0:
            print(f"  converted {i}/{len(files)}", flush=True)
    for p in procs:
        p.wait()


# ---------------------------------------------------------------- 1. data
def stage_download():
    CACHE.mkdir(parents=True, exist_ok=True)
    # Room impulse responses (MIT, already 16 kHz)
    rir = CACHE / "mit_rirs"
    if not (rir / ".done").exists():
        status("download", "Room impulse responses (MIT) …", 0.02)
        rir.mkdir(exist_ok=True)
        tree = json.load(urllib.request.urlopen(
            f"{HF}/api/datasets/davidscripka/MIT_environmental_impulse_responses/tree/main/16khz"))
        for item in tree:
            download(f"{HF}/datasets/davidscripka/MIT_environmental_impulse_responses/resolve/main/{item['path']}",
                     rir / Path(item["path"]).name)
        (rir / ".done").touch()
    # Background: AudioSet part + FMA extra small (same as the official notebook)
    aus = CACHE / "audioset_16k"
    if not (aus / ".done").exists():
        status("download", "Background noise – AudioSet part (~0.7 GB) …", 0.05)
        pq = download(f"{HF}/datasets/agkphysics/AudioSet/resolve/main/data/bal_train/09.parquet", CACHE / "audioset_09.parquet")
        raw = CACHE / "audioset_raw"
        raw.mkdir(exist_ok=True)
        import pyarrow.parquet as papq
        n = 0
        for batch in papq.ParquetFile(str(pq)).iter_batches(batch_size=64, columns=["audio"]):
            for item in batch.column(0).to_pylist():
                data = item.get("bytes") if isinstance(item, dict) else None
                if data:
                    ext = Path(item.get("path") or "x.flac").suffix or ".flac"
                    (raw / f"as_{n:05d}{ext}").write_bytes(data)
                    n += 1
        print(f"  AudioSet clips: {n}", flush=True)
        to_16k_dir(str(raw / "*"), aus)
        shutil.rmtree(raw, ignore_errors=True)
        pq.unlink(missing_ok=True)
        (aus / ".done").touch()
    fma = CACHE / "fma_16k"
    if not (fma / ".done").exists():
        status("download", "Background music – FMA extra small …", 0.1)
        z = download(f"{HF}/datasets/mchl914/fma_xsmall/resolve/main/fma_xs.zip", CACHE / "fma_xs.zip")
        run(["unzip", "-q", "-o", str(z), "-d", str(CACHE / "fma")])
        to_16k_dir(str(CACHE / "fma" / "**" / "*.mp3"), fma)
        shutil.rmtree(CACHE / "fma", ignore_errors=True)
        z.unlink(missing_ok=True)
        (fma / ".done").touch()
    # Negative spectrogram features prepared for microWakeWord (~6 GB download)
    neg = CACHE / "negative_datasets"
    for name in ["dinner_party", "dinner_party_eval", "no_speech", "speech"]:
        if (neg / name / ".done").exists():
            continue
        status("download", f"Negative speech/noise features: {name} (large, only once) …", 0.15)
        neg.mkdir(exist_ok=True)
        z = download(f"{HF}/datasets/kahrendt/microwakeword/resolve/main/{name}.zip", neg / f"{name}.zip")
        run(["unzip", "-q", "-o", str(z), "-d", str(neg)])
        z.unlink(missing_ok=True)
        (neg / name).mkdir(exist_ok=True)
        (neg / name / ".done").touch()


# ---------------------------------------------------------------- 2. voices
def voices_for(lang):
    vj = CACHE / "voices.json"
    if not vj.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        download(VOICES_URL, vj)
    allv = json.loads(vj.read_text())
    return [v for v in allv.values() if v["language"]["code"] == lang]


def stage_voices(lang, extra_langs=()):
    status("voices", f"Downloading Piper voices for {lang} …", 0.2)
    paths = []
    for code in [lang, *extra_langs]:
        for v in voices_for(code):
            onnx = [p for p in v["files"] if p.endswith(".onnx")][0]
            d = CACHE / "voices"
            d.mkdir(exist_ok=True)
            m = download(f"{HF}/rhasspy/piper-voices/resolve/main/{onnx}", d / Path(onnx).name)
            download(f"{HF}/rhasspy/piper-voices/resolve/main/{onnx}.json", d / (Path(onnx).name + ".json"))
            paths.append((m, v["num_speakers"]))
    if not paths:
        raise RuntimeError(f"No Piper voice for language {lang}")
    return paths


# ---------------------------------------------------------------- 3. synth
def resample_to_16k(audio, sr):
    from scipy.signal import resample_poly
    g = np.gcd(16000, sr)
    return resample_poly(audio.astype(np.float32), 16000 // g, sr // g)


def write_wav(path, audio16k):
    a = np.clip(audio16k, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(a.tobytes())


def synth_one(voice, text, speaker=None, rnd=random):
    from piper_tts import SynthesisConfig
    cfg = SynthesisConfig(speaker_id=speaker,
                          length_scale=rnd.uniform(0.75, 1.35),
                          noise_scale=rnd.uniform(0.35, 1.0),
                          noise_w_scale=rnd.uniform(0.5, 1.2))
    chunks = [c.audio_int16_array for c in voice.synthesize(text, syn_config=cfg)]
    audio = np.concatenate(chunks) if chunks else np.zeros(1600, dtype=np.int16)
    return resample_to_16k(audio, voice.config.sample_rate)


def stage_synth(settings, voice_paths, count):
    from piper_tts import PiperVoice
    out = WORK / "positive"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    texts = [t.strip() for t in re.split(r"[;\n]", settings["spellings"] or settings["wake_word"]) if t.strip()]
    voices = [(PiperVoice.load(str(p)), n) for p, n in voice_paths]
    rnd = random.Random(42)
    for i in range(count):
        v, n = rnd.choice(voices)
        spk = rnd.randrange(n) if n > 1 else None
        t = rnd.choice(texts) + rnd.choice(["", "", "!", ","])
        write_wav(out / f"syn_{i:05d}.wav", synth_one(v, t, spk, rnd))
        if i % 100 == 0:
            status("synth", f"Synthetic samples {i}/{count}", 0.25 + 0.1 * i / count)
    return out


# ---------------------------------------------------------------- 4./5. features
def split_real():
    real = sorted((PROJ / "positive").glob("*.wav"))
    rnd = random.Random(7)
    rnd.shuffle(real)
    n_hold = max(2, round(len(real) * 0.2)) if len(real) >= 10 else 0
    return real[n_hold:], real[:n_hold]


def make_augmenter():
    from microwakeword.audio.augmentation import Augmentation
    return Augmentation(
        augmentation_duration_s=3.2,
        augmentation_probabilities={"SevenBandParametricEQ": 0.1, "TanhDistortion": 0.1, "PitchShift": 0.1,
                                    "BandStopFilter": 0.1, "AddColorNoise": 0.1, "AddBackgroundNoise": 0.75,
                                    "Gain": 1.0, "RIR": 0.5},
        impulse_paths=[str(CACHE / "mit_rirs")],
        background_paths=[str(CACHE / "fma_16k"), str(CACHE / "audioset_16k")],
        background_min_snr_db=-5, background_max_snr_db=10,
        min_jitter_s=0.195, max_jitter_s=0.205)


def build_features(clip_dir, out_dir, augmenter, label):
    from microwakeword.audio.clips import Clips
    from microwakeword.audio.spectrograms import SpectrogramGeneration
    from mmap_ninja.ragged import RaggedMmap
    clips = Clips(input_directory=str(clip_dir), file_pattern="*.wav", max_clip_duration_s=None,
                  remove_silence=False, random_split_seed=10, split_count=0.1)
    shutil.rmtree(out_dir, ignore_errors=True)
    for split, name, rep, slide in [("training", "train", 2, 10), ("validation", "validation", 1, 10),
                                    ("testing", "test", 1, 1)]:
        status("features", f"{label}: {split} set …", None)
        d = out_dir / split
        d.mkdir(parents=True, exist_ok=True)
        sg = SpectrogramGeneration(clips=clips, augmenter=augmenter, slide_frames=slide, step_ms=10)
        RaggedMmap.from_generator(out_dir=str(d / "wakeword_mmap"),
                                  sample_generator=sg.spectrogram_generator(split=name, repeat=rep),
                                  batch_size=100, verbose=True)


def stage_features(synth_dir, real_train):
    # Your recordings are repeated so they make ~30 % of all positives (they are augmented differently each time)
    n_syn = len(list(synth_dir.glob("*.wav")))
    if real_train:
        rep = max(1, round(0.3 * n_syn / 0.7 / len(real_train)))
        for f in real_train:
            for k in range(rep):
                shutil.copy(f, synth_dir / f"real_{f.stem}_{k:03d}.wav")
        print(f"real recordings: {len(real_train)} × {rep}", flush=True)
    status("features", "Augmenting positives (noise, music, room echo) …", 0.4)
    build_features(synth_dir, WORK / "features_positive", make_augmenter(), "Positives")

    own_neg = sorted((PROJ / "negative").glob("*.wav"))
    if not own_neg:
        return False
    status("features", "Your negative recordings (TV, talking …) …", 0.5)
    chunks = WORK / "negative_chunks"
    shutil.rmtree(chunks, ignore_errors=True)
    chunks.mkdir(parents=True)
    import soundfile as sf
    n = 0
    for f in own_neg:
        a, sr = sf.read(str(f), dtype="int16")
        for s in range(0, max(1, len(a) - 16000), 3 * 16000):
            write_wav(chunks / f"neg_{n:05d}.wav", a[s:s + 3 * 16000])
            n += 1
    build_features(chunks, WORK / "features_own_negative", make_augmenter(), "Own negatives")
    return True


# ---------------------------------------------------------------- 6. train
def stage_train(steps, own_neg):
    status("train", f"Training {steps} steps – this takes a while (CPU) …", 0.55)
    neg = CACHE / "negative_datasets"
    feats = [
        {"features_dir": str(WORK / "features_positive"), "sampling_weight": 2.0, "penalty_weight": 1.0,
         "truth": True, "truncation_strategy": "truncate_start", "type": "mmap"},
        {"features_dir": str(neg / "speech"), "sampling_weight": 10.0, "penalty_weight": 1.0,
         "truth": False, "truncation_strategy": "random", "type": "mmap"},
        {"features_dir": str(neg / "dinner_party"), "sampling_weight": 10.0, "penalty_weight": 1.0,
         "truth": False, "truncation_strategy": "random", "type": "mmap"},
        {"features_dir": str(neg / "no_speech"), "sampling_weight": 5.0, "penalty_weight": 1.0,
         "truth": False, "truncation_strategy": "random", "type": "mmap"},
        {"features_dir": str(neg / "dinner_party_eval"), "sampling_weight": 0.0, "penalty_weight": 1.0,
         "truth": False, "truncation_strategy": "split", "type": "mmap"},
    ]
    if own_neg:
        feats.append({"features_dir": str(WORK / "features_own_negative"), "sampling_weight": 5.0,
                      "penalty_weight": 2.0, "truth": False, "truncation_strategy": "random", "type": "mmap"})
    train_dir = WORK / "trained_model"
    shutil.rmtree(train_dir, ignore_errors=True)
    cfg = {"window_step_ms": 10, "train_dir": str(train_dir), "features": feats,
           "training_steps": [steps], "positive_class_weight": [1], "negative_class_weight": [20],
           "learning_rates": [0.001], "batch_size": 128,
           "time_mask_max_size": [0], "time_mask_count": [0], "freq_mask_max_size": [0], "freq_mask_count": [0],
           "eval_step_interval": 500, "clip_duration_ms": 1500, "target_minimization": 0.9,
           "minimization_metric": None, "maximization_metric": "average_viable_recall"}
    import yaml
    (WORK / "training_parameters.yaml").write_text(yaml.dump(cfg))
    cmd = [sys.executable, "-m", "microwakeword.model_train_eval",
           "--training_config", str(WORK / "training_parameters.yaml"),
           "--train", "1", "--restore_checkpoint", "1",
           "--test_tf_nonstreaming", "0", "--test_tflite_nonstreaming", "0",
           "--test_tflite_nonstreaming_quantized", "0", "--test_tflite_streaming", "0",
           "--test_tflite_streaming_quantized", "1", "--use_weights", "best_weights",
           "mixednet", "--pointwise_filters", "64,64,64,64", "--repeat_in_block", "1, 1, 1, 1",
           "--mixconv_kernel_sizes", "[5], [7,11], [9,15], [23]", "--residual_connection", "0,0,0,0",
           "--first_conv_filters", "32", "--first_conv_kernel_size", "5", "--stride", "3"]
    print("$ " + " ".join(cmd), flush=True)
    p = subprocess.Popen(cmd, cwd=str(WORK), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    last = -1
    for line in p.stdout:
        m = re.search(r"Validation Batch #(\d+):.*Mini-Batch #(\d+)", line)
        if m:
            step = (int(m.group(1)) - 1) * 500 + int(m.group(2))
            if step // 100 != last:  # the trainer prints every step – keep the log short
                last = step // 100
                print(line.strip(), flush=True)
                status("train", f"Training step {step}/{steps}", 0.55 + 0.35 * min(step, steps) / steps)
            continue
        print(line, end="", flush=True)
    if p.wait() != 0:
        raise RuntimeError("Training failed – see the log")
    tfl = train_dir / "tflite_stream_state_internal_quant" / "stream_state_internal_quant.tflite"
    if not tfl.exists():
        raise RuntimeError("Trained model file not found")
    return tfl


# ---------------------------------------------------------------- 7. test
def sliding_scores(model, path, window):
    import soundfile as sf
    a, sr = sf.read(str(path), dtype="int16")
    if a.ndim > 1:
        a = a[:, 0]
    a = np.concatenate([np.zeros(8000, dtype=np.int16), a, np.zeros(8000, dtype=np.int16)])
    probs = np.array(model.predict_clip(a, step_ms=10), dtype=np.float32).reshape(-1)
    if len(probs) < window:
        return probs
    return np.convolve(probs, np.ones(window) / window, mode="valid")


def count_hits(scores, cutoff):
    hits, last = 0, -999
    for i, v in enumerate(scores):
        if v >= cutoff and i - last > 100:  # separate activations at least ~1 s apart
            hits, last = hits + 1, i
    return hits


def evaluate(tfl, window=5, neg_dir=None):
    """Test any model on ALL your positive recordings and on negatives (default: your negatives)."""
    return stage_test(Path(tfl), sorted((PROJ / "positive").glob("*.wav")), {"sliding_window": window},
                      neg_dir=neg_dir)


def stage_test(tfl, holdout, settings, neg_dir=None):
    from microwakeword.inference import Model
    status("test", "Testing on your held-out recordings and negatives …", 0.92)
    model = Model(str(tfl))
    window = int(settings.get("sliding_window", 5))
    own_neg = sorted(Path(neg_dir).glob("**/*.wav")) if neg_dir else sorted((PROJ / "negative").glob("*.wav"))
    pos = [sliding_scores(model, f, window) for f in holdout]
    neg = [sliding_scores(model, f, window) for f in own_neg]
    neg_sec = sum(wave.open(str(f)).getnframes() / 16000 for f in own_neg)
    res = {"holdout": len(holdout), "negative_minutes": round(neg_sec / 60, 1), "cutoffs": {},
           "holdout_max": [round(float(x.max()), 3) if len(x) else 0 for x in pos],
           "negative_max": round(max([float(x.max()) for x in neg if len(x)] or [0]), 3)}
    for c in (0.9, 0.95, 0.97, 0.99):
        res["cutoffs"][str(c)] = {"detected": sum(1 for s in pos if count_hits(s, c) > 0),
                                  "false_alarms": sum(count_hits(s, c) for s in neg)}
    return res


# ---------------------------------------------------------------- 8. export
def slugify(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "wake_word"


def stage_export(tfl, settings):
    slug = slugify(settings["wake_word"])
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "type": "micro", "wake_word": settings["wake_word"], "author": "OLAF Laboratory – Wake Word Trainer",
        "website": "https://github.com/HonzaZerak/home-assistant-voice-pe-custom-wake-word",
        "model": f"{slug}.tflite", "trained_languages": [settings["language"].split("_")[0]], "version": 2,
        "micro": {"probability_cutoff": float(settings.get("cutoff", 0.97)), "feature_step_size": 10,
                  "sliding_window_size": int(settings.get("sliding_window", 5)), "tensor_arena_size": 45000,
                  "minimum_esphome_version": "2024.7.0"}}
    for d in (OUT, ESPHOME_OUT):
        try:
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy(tfl, d / f"{slug}.tflite")
            (d / f"{slug}.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
        except OSError as e:
            print(f"could not write to {d}: {e}", flush=True)
    return slug


def main():
    opts = json.loads(Path("/data/options.json").read_text()) if Path("/data/options.json").exists() else {}
    settings = json.loads((PROJ / "settings.json").read_text())
    steps = int(opts.get("training_steps", 20000))
    count = int(opts.get("synthetic_samples", 2000))
    t0 = time.time()
    try:
        stage_download()
        vp = stage_voices(settings["language"])
        WORK.mkdir(parents=True, exist_ok=True)
        synth = stage_synth(settings, vp, count)
        real_train, holdout = split_real()
        own_neg = stage_features(synth, real_train)
        tfl = stage_train(steps, own_neg)
        res = stage_test(tfl, holdout, settings)
        slug = stage_export(tfl, settings)
        result = {"running": False, "stage": "done", "message": "Finished", "progress": 1.0, "slug": slug,
                  "test": res, "minutes": round((time.time() - t0) / 60), "time": time.time()}
        STATUS.write_text(json.dumps(result))
        (OUT / "result.json").write_text(json.dumps(result, indent=2))
        print("DONE", json.dumps(result), flush=True)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        STATUS.write_text(json.dumps({"running": False, "stage": "error", "message": str(e), "time": time.time()}))
        sys.exit(1)


if __name__ == "__main__":
    main()
