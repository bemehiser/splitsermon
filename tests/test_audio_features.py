import numpy as np
import pytest

from splitservice import audio_features as features
from splitservice import models


def tone(seconds, level):
    count = int(seconds * features.SAMPLERATE)
    return (level * np.sin(np.arange(count) * 0.3)).astype(np.int16)


def test_energy_has_one_value_per_block_and_follows_the_loudness():
    loudness = features.energy(np.concatenate([tone(1, 1000), tone(1, 4000)]))
    assert len(loudness) == 40
    assert loudness[30] > 3 * loudness[10]


def quiet_gap(start, end, seconds=10):
    samples = tone(seconds, 3000)
    samples[int(start * features.SAMPLERATE):int(end * features.SAMPLERATE)] = 0
    return features.energy(samples)


def test_find_pause_returns_the_gap_nearest_to_the_time():
    loudness = quiet_gap(5.0, 5.6)
    start, end = features.find_pause(loudness, 5.2)
    assert start == pytest.approx(5.0, abs=0.1)
    assert end == pytest.approx(5.6, abs=0.1)


def test_find_pause_ignores_a_breath_that_is_too_short_to_be_a_gap():
    assert features.find_pause(quiet_gap(5.0, 5.1), 5.0) is None


def test_find_pause_finds_nothing_in_continuous_sound():
    assert features.find_pause(features.energy(tone(10, 3000)), 5.0) is None


def test_find_pause_of_an_empty_curve_is_none():
    assert features.find_pause(np.zeros(0), 5.0) is None


def test_a_missing_model_has_a_message_that_says_what_to_do(monkeypatch, tmp_path):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    with pytest.raises(models.ModelMissing, match="fetch_models"):
        models.model_path(models.YAMNET)
