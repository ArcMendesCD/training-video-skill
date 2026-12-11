"""Narration with Microsoft Edge neural voices (free, no API key), cached on disk by text and voice."""
import asyncio
import hashlib
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .audio import FFMPEG, SAMPLE_RATE, build_cues, write_wav
from .common import HOME

CACHE = os.path.join(HOME, "tts-cache")
SILENCE = 250


def speakable(text):
    """Text sent to the voice: no {{placeholders}} and no extra whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"\{\{[^}]*\}\}", "", text or "")).strip()


async def _stream(text, voice, rate, pitch):
    import edge_tts

    audio, words = bytearray(), []
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            a = chunk["offset"] / 1e7
            words.append((chunk.get("text", ""), a, a + chunk["duration"] / 1e7))
    return bytes(audio), words


def list_voices(locale=""):
    import edge_tts

    voices = asyncio.run(edge_tts.list_voices())
    return sorted((v for v in voices if v["Locale"].lower().startswith(locale.lower())), key=lambda v: v["ShortName"])


class Narrator:
    def __init__(self, voice_cfg, log=print):
        cfg = voice_cfg or {}
        self.voice = cfg.get("name") or "en-US-AvaNeural"
        self.rate = cfg.get("rate") or "+0%"
        self.pitch = cfg.get("pitch") or "+0Hz"
        self.log = log
        os.makedirs(CACHE, exist_ok=True)

    def key(self, text):
        raw = "|".join([self.voice, self.rate, self.pitch, text])
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]

    def _synthesize(self, text):
        # the free service drops connections now and then, especially under load: retry with backoff
        for attempt in range(5):
            try:
                mp3, words = asyncio.run(_stream(text, self.voice, self.rate, self.pitch))
                break
            except Exception as e:
                if attempt == 4:
                    raise RuntimeError(f"the voice service failed 5 times; try again later ({str(e)[:120]})")
                time.sleep(2 * 2 ** attempt)
        if not mp3:
            raise RuntimeError(f"the voice service returned no audio (voice \"{self.voice}\" may not exist; "
                               "run the voices command)")
        r = subprocess.run([FFMPEG, "-loglevel", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-ar",
                            str(SAMPLE_RATE), "pipe:1"], input=mp3, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg could not decode the voice: " + r.stderr.decode(errors="replace")[-300:])
        return r.stdout, words

    def narrate(self, text):
        """Return {path, dur, cues, text}, reusing the cache when the same text and voice were narrated before."""
        text = speakable(text)
        if not text:
            return None
        k = self.key(text)
        wav, meta = os.path.join(CACHE, k + ".wav"), os.path.join(CACHE, k + ".json")
        if os.path.exists(wav) and os.path.exists(meta):
            with open(meta, encoding="utf-8") as f:
                return json.load(f)
        pcm, words = self._synthesize(text)
        a = np.frombuffer(pcm, dtype=np.int16)
        loud = np.where(np.abs(a) > SILENCE)[0]
        pad = int(0.05 * SAMPLE_RATE)
        start = max(0, loud[0] - pad) if len(loud) else 0
        end = min(len(a), loud[-1] + pad) if len(loud) else len(a)
        pcm = a[start:end].tobytes()
        lead = start / SAMPLE_RATE
        words = [(w, max(0, s - lead), max(0, e - lead)) for w, s, e in words]
        write_wav(wav, pcm)
        dur = len(pcm) / 2 / SAMPLE_RATE
        info = {"path": wav, "dur": dur, "cues": build_cues(text, words, dur), "text": text}
        with open(meta, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False)
        return info

    def narrate_many(self, texts):
        texts = list(dict.fromkeys(t for t in texts if speakable(t)))
        out, done = {}, [0]

        def work(t):
            out[t] = self.narrate(t)
            done[0] += 1
            if done[0] % 5 == 0 or done[0] == len(texts):
                self.log(f"  narration {done[0]}/{len(texts)}")

        with ThreadPoolExecutor(2) as ex:
            list(ex.map(work, texts))
        return out
