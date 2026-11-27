import pytest

from audio import convert_wav, sniff, wav_info
from conftest import make_wav
from errors import UnsupportedFormat


def test_wav_info():
    rate, dur = wav_info(make_wav(1.5, 22050))
    assert rate == 22050 and abs(dur - 1.5) < 0.01


def test_wav_info_streaming_size():
    data = bytearray(make_wav(1.0, 16000))
    data[40:44] = b"\xff\xff\xff\xff"  # data size unknown (streaming writer)
    assert abs(wav_info(bytes(data))[1] - 1.0) < 0.01


def test_wav_info_rejects_garbage():
    with pytest.raises(ValueError):
        wav_info(b"ID3" + b"\0" * 100)


@pytest.mark.parametrize("fmt,magic", [("flac", "flac"), ("mp3", "mp3"), ("opus", "ogg")])
def test_convert(fmt, magic):
    out = convert_wav(make_wav(0.6, 44100), fmt)
    assert sniff(out) == magic


def test_convert_without_ffmpeg(monkeypatch):
    monkeypatch.setattr("audio.ffmpeg_path", lambda: None)
    with pytest.raises(UnsupportedFormat, match="needs ffmpeg"):
        convert_wav(make_wav(0.6), "flac")
