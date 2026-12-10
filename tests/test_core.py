"""Small deterministic checks that require no SDR or Govee hardware."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "music_light_sync"))

from audio import FmAnalyzer
from govee import PALETTES, normalize_ips
from radio import BLOCK_SAMPLES, validate_frequency


def test_fm_frequency_bounds():
    assert validate_frequency(104.3) == 104.3
    for bad in [0, 0.1043, 109, float("nan")]:
        with pytest.raises(ValueError):
            validate_frequency(bad)


def test_lan_address_validation():
    assert normalize_ips(["10.0.0.10", "10.0.0.10", "192.168.1.5"]) == [
        "10.0.0.10", "192.168.1.5"
    ]
    for bad in [["8.8.8.8"], ["127.0.0.1"], ["not-an-ip"]]:
        with pytest.raises(ValueError):
            normalize_ips(bad)


def test_silent_iq_is_finite():
    analyzer = FmAnalyzer()
    features = analyzer.analyze(np.zeros(BLOCK_SAMPLES, dtype=np.complex64))
    assert set(features) == {"rms", "bass", "mid", "treble", "spectrum"}
    assert all(np.all(np.isfinite(value)) for value in features.values())
    assert features["rms"] == 0.0


def test_palettes_are_valid_colors():
    for palette in PALETTES.values():
        assert palette
        for rgb in palette:
            assert len(rgb) == 3
            assert all(isinstance(v, int) and 0 <= v <= 255 for v in rgb)
