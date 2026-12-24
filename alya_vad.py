"""Adaptive energy voice-activity detector (Phase 1). Pure Python, no machine learning.

Feed one loudness value per frame (for example RMS of 30 ms of audio). It learns the room's noise
floor while nobody is speaking, reports 'start' when speech has lasted min_speech_ms, and reports
'end' after hangover_ms of quiet (or after max_speech_ms, so a stuck signal cannot hold forever).
NOT yet connected to Alya's microphone path. Alya still uses the speech_recognition listener.
"""

from __future__ import annotations


class AdaptiveVAD:
    def __init__(self, *, frame_ms: float = 30.0, ratio: float = 2.5, margin: float = 150.0,
                 floor_init: float = 300.0, floor_alpha: float = 0.02, hangover_ms: float = 600.0,
                 min_speech_ms: float = 120.0, max_speech_ms: float = 15000.0) -> None:
        self.frame_ms = frame_ms
        self.ratio = ratio
        self.margin = margin
        self.alpha = floor_alpha
        self.floor = floor_init
        self.hangover_ms = hangover_ms
        self.min_speech_ms = min_speech_ms
        self.max_speech_ms = max_speech_ms
        self.in_speech = False
        self._loud_ms = 0.0
        self._quiet_ms = 0.0
        self._speech_ms = 0.0

    @property
    def threshold(self) -> float:
        return max(self.floor * self.ratio, self.floor + self.margin)

    def process(self, rms: float) -> str | None:
        loud = rms > self.threshold
        if not self.in_speech:
            if loud:
                self._loud_ms += self.frame_ms
                if self._loud_ms >= self.min_speech_ms:
                    self.in_speech = True
                    self._speech_ms = self._loud_ms
                    self._quiet_ms = 0.0
                    self._loud_ms = 0.0
                    return "start"
            else:
                self._loud_ms = 0.0
                self.floor = (1.0 - self.alpha) * self.floor + self.alpha * rms
            return None
        self._speech_ms += self.frame_ms
        self._quiet_ms = 0.0 if loud else self._quiet_ms + self.frame_ms
        if self._quiet_ms >= self.hangover_ms or self._speech_ms >= self.max_speech_ms:
            self.in_speech = False
            self._quiet_ms = 0.0
            self._speech_ms = 0.0
            return "end"
        return None
