"""Stateful FM discriminator, low-pass filtering and audio-band analysis."""

import numpy as np
from scipy import signal

from radio import SAMPLE_RATE

DECIMATION = 32
AUDIO_RATE = SAMPLE_RATE // DECIMATION
BANDS = ((40, 250), (250, 2_500), (2_500, 12_000))


class FmAnalyzer:
    def __init__(self):
        # Keep filter state between chunks to avoid discontinuities.
        self.channel_taps = signal.firwin(129, 100_000, fs=SAMPLE_RATE)
        self.channel_state = np.zeros(len(self.channel_taps) - 1, dtype=complex)
        self.audio_sos = signal.butter(5, 14_000, fs=SAMPLE_RATE, output="sos")
        self.audio_state = np.zeros((len(self.audio_sos), 2))
        self.previous_iq = None
        self.monitor_pcm = b""
        alpha = np.exp(-1 / (AUDIO_RATE * 75e-6))
        self.monitor_b = [1-alpha]
        self.monitor_a = [1, -alpha]
        self.monitor_state = np.zeros(1)

    def analyze(self, iq):
        """Return audio features. We do not play or persist PCM."""
        filtered, self.channel_state = signal.lfilter(
            self.channel_taps, [1.0], iq, zi=self.channel_state
        )
        if self.previous_iq is None:
            self.previous_iq = filtered[0]
        previous = np.concatenate(([self.previous_iq], filtered[:-1]))
        self.previous_iq = filtered[-1]

        # Phase difference yields the FM discriminator's instantaneous frequency.
        discriminator = np.angle(filtered * np.conjugate(previous))
        pcm, self.audio_state = signal.sosfilt(
            self.audio_sos, discriminator, zi=self.audio_state
        )
        pcm = pcm[::DECIMATION]
        pcm -= np.mean(pcm)
        monitor, self.monitor_state = signal.lfilter(self.monitor_b, self.monitor_a, pcm, zi=self.monitor_state)
        self.monitor_pcm = np.clip(monitor * 2.5, -1, 1).__mul__(32767).astype("<i2").tobytes()
        rms = float(np.sqrt(np.mean(pcm * pcm)))

        windowed = pcm * np.hanning(len(pcm))
        spectrum = np.abs(np.fft.rfft(windowed)) / max(len(pcm), 1)
        frequencies = np.fft.rfftfreq(len(pcm), 1 / AUDIO_RATE)
        bands = []
        for minimum, maximum in BANDS:
            selected = spectrum[(frequencies >= minimum) & (frequencies < maximum)]
            bands.append(float(np.sqrt(np.mean(selected * selected))) if selected.size else 0.0)
        bins = [float(np.max(spectrum[(frequencies >= lo) & (frequencies < hi)], initial=0)) for lo, hi in zip(np.geomspace(40, 14000, 33)[:-1], np.geomspace(40, 14000, 33)[1:])]
        return {"spectrum": bins, "rms": rms, "bass": bands[0], "mid": bands[1], "treble": bands[2]}
