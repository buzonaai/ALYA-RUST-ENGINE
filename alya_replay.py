"""Development-only audio replay for repeatable Alya benchmarks. Alya does not use this at runtime.

A replay folder holds WAV clips (mono, 16-bit) and a manifest.csv with the columns file,expected.
Each clip is fed to the same code path the microphone uses, so results are comparable run to run.
"""

from __future__ import annotations

import csv
import re
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_PUNCT = re.compile(r"[^\w\s']")


@dataclass(frozen=True)
class Clip:
    name: str
    expected: str
    pcm: bytes
    rate: int
    width: int


def load_clips(folder: Path) -> list[Clip]:
    manifest = folder / "manifest.csv"
    if not manifest.exists():
        raise FileNotFoundError(f"{manifest} is missing. Add manifest.csv with the columns file,expected.")
    clips: list[Clip] = []
    with manifest.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if "file" not in row or "expected" not in row:
                raise ValueError("manifest.csv needs the columns file and expected")
            wav_path = folder / row["file"]
            with wave.open(str(wav_path), "rb") as wav:
                if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                    raise ValueError(f"{wav_path.name} must be mono 16-bit audio")
                clips.append(Clip(name=wav_path.stem, expected=row["expected"],
                                  pcm=wav.readframes(wav.getnframes()),
                                  rate=wav.getframerate(), width=2))
    return clips


def normalise_words(text: str) -> list[str]:
    return _PUNCT.sub(" ", text.lower()).split()


def word_error_rate(expected: str, heard: str) -> float:
    """Word-level edit distance divided by the number of expected words."""
    ref, hyp = normalise_words(expected), normalise_words(heard)
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for i, word in enumerate(ref, 1):
        current = [i]
        for j, other in enumerate(hyp, 1):
            cost = 0 if word == other else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1] / len(ref)


def replay(clips: list[Clip], feed: Callable[[Clip], str], *, gap_s: float = 3.0,
           sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """feed() sends one clip through Alya and returns the text it heard."""
    results: list[dict] = []
    for index, clip in enumerate(clips):
        heard = feed(clip)
        results.append({"name": clip.name, "expected": clip.expected, "heard": heard,
                        "wer": round(word_error_rate(clip.expected, heard), 3)})
        if gap_s and index < len(clips) - 1:
            sleep(gap_s)
    return results
