"""Subtitle timing, narration track assembly, background music and the final mix."""
import os
import re
import subprocess
import wave

import imageio_ffmpeg
import numpy as np

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SAMPLE_RATE = 24000


def write_wav(path, pcm, rate=SAMPLE_RATE, channels=1):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def _chunks(text, max_chars=84):
    """Split text into balanced subtitle chunks, breaking at sentences first."""
    out = []
    for sent in re.split(r"(?<=[.!?;])\s+", text.strip()):
        words = sent.split()
        if not words:
            continue
        target = len(sent) / max(1, -(-len(sent) // max_chars))
        cur = []
        for w in words:
            if cur and len(" ".join(cur)) + len(w) / 2 > target:
                out.append(cur)
                cur = []
            cur.append(w)
        out.append(cur)
    merged = []
    for c in out:
        if merged and (len(" ".join(c)) < 14 or len(" ".join(merged[-1])) < 14) \
                and len(" ".join(merged[-1] + c)) <= max_chars * 1.25:
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    return merged


def build_cues(text, words, dur):
    """Subtitle cues [(start, end, text)] relative to the start of the narration.

    Uses word timestamps when they match the text, otherwise spreads cues by character count."""
    chunks = _chunks(text)
    n_words = sum(len(c) for c in chunks)
    use_words = words and abs(len(words) - n_words) <= max(3, 0.25 * n_words)
    total_chars = sum(len(" ".join(c)) for c in chunks) or 1
    cues, pos, acc = [], 0, 0.0
    for c in chunks:
        if use_words:
            a = words[min(len(words) - 1, round(pos * len(words) / n_words))][1]
            last = min(len(words) - 1, round((pos + len(c)) * len(words) / n_words) - 1)
            b = words[max(0, last)][2]
        else:
            a = acc / total_chars * dur
            acc += len(" ".join(c))
            b = acc / total_chars * dur
        cues.append([a, max(b, a + 0.6), " ".join(c)])
        pos += len(c)
    for i in range(len(cues) - 1):
        if cues[i + 1][0] - cues[i][1] < 0.4:
            cues[i][1] = cues[i + 1][0]
    return cues


def assemble_narration(path, placements, total):
    """Place each narration clip [(start_seconds, wav_path)] on a single track of the given length."""
    buf = np.zeros(int(total * SAMPLE_RATE) + SAMPLE_RATE, dtype=np.int32)
    for start, wp in placements:
        with wave.open(wp, "rb") as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.int32)
        s = int(start * SAMPLE_RATE)
        buf[s:s + len(a)] += a[: max(0, len(buf) - s)]
    write_wav(path, np.clip(buf, -32768, 32767).astype(np.int16).tobytes())


def write_srt(path, cues):
    def ts(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    with open(path, "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(cues, 1):
            f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n\n")


def mix_final(video_path, narration_wav, music_path, music_volume, duration, out_path):
    """Mux video, narration and (ducked) background music into the final MP4."""
    if music_path and os.path.exists(music_path):
        fade_out = max(0.0, duration - 3)
        filt = (
            "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[n1][n2];"
            f"[2:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={music_volume:.3f},"
            f"afade=t=in:d=2,afade=t=out:st={fade_out:.2f}:d=3[m];"
            "[m][n1]sidechaincompress=threshold=0.015:ratio=6:attack=20:release=450[md];"
            "[n2][md]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"
        )
        cmd = [FFMPEG, "-y", "-i", video_path, "-i", narration_wav, "-stream_loop", "-1", "-i", music_path,
               "-filter_complex", filt, "-map", "0:v", "-map", "[a]"]
    else:
        cmd = [FFMPEG, "-y", "-i", video_path, "-i", narration_wav,
               "-filter_complex", "[1:a]aformat=sample_rates=48000:channel_layouts=stereo[a]",
               "-map", "0:v", "-map", "[a]"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{duration:.3f}", "-movflags", "+faststart", out_path]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("ffmpeg mix failed: " + r.stderr[-800:])


def _tone(freq, t):
    return np.sin(2 * np.pi * freq * t)


def synth_music(path, seconds=64, rate=44100, bpm=96):
    """Generate a soft, royalty-free background loop (pads, bass and a light arpeggio)."""
    C, D, E, F, G, A, B = 261.63, 293.66, 329.63, 349.23, 392.0, 440.0, 493.88
    chords = [[C, E, G], [G, B, D * 2], [A, C * 2, E * 2], [F, A, C * 2]]
    rng = np.random.default_rng(7)
    n = int(seconds * rate)
    t = np.arange(n) / rate
    out = np.zeros(n)
    bar = 4 * 60 / bpm
    for i in range(int(seconds / bar) + 1):
        chord = chords[i % len(chords)]
        s, e = int(i * bar * rate), min(n, int((i + 1) * bar * rate + 0.6 * rate))
        if s >= n:
            break
        tt = t[s:e] - t[s]
        env = np.minimum(1, tt / 0.8) * np.exp(-np.maximum(0, tt - bar) * 3)
        pad = sum(_tone(f, tt) * 0.5 + _tone(f * 1.003, tt) * 0.3 + _tone(f * 2, tt) * 0.08 for f in chord)
        out[s:e] += pad * env * 0.12 + _tone(chord[0] / 2, tt) * env * 0.10
        step = bar / 8
        for k in range(8):
            a = s + int(k * step * rate)
            b = min(n, a + int(0.9 * rate))
            if a >= n:
                break
            ta = t[a:b] - t[a]
            f = chord[[0, 1, 2, 1, 0, 2, 1, 2][k]] * 2
            out[a:b] += _tone(f, ta) * np.exp(-ta * 5) * 0.06 * (0.8 + 0.4 * rng.random())
    for d, g in ((0.11, 0.35), (0.23, 0.22), (0.37, 0.12)):
        k = int(d * rate)
        out[k:] += out[:-k] * g
    fade = int(1.5 * rate)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    out = out / (np.max(np.abs(out)) + 1e-9) * 0.8
    stereo = np.stack([out, np.roll(out, int(0.012 * rate))], axis=1)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_wav(path, (stereo * 32767).astype(np.int16).tobytes(), rate, 2)
    return path
