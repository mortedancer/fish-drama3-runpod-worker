import base64
import random

import pytest

from conftest import make_wav
from errors import BadReference, InvalidInput, TextTooLong, UnsupportedFormat
from inputs import parse_tts_input


class Resp:
    def __init__(self, code=200, body=b""):
        self.status_code = code
        self.body = body

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self.body), chunk_size):
            yield self.body[i:i + chunk_size]


def test_minimal_text_maps_to_server_request():
    job = parse_tts_input({"text": "Привет", "seed": 7})
    req = job.to_server_request()
    assert req["text"] == "Привет"
    assert req["format"] == "wav"            # server always makes WAV
    assert req["seed"] == 7
    assert req["references"] == [] and req["reference_id"] is None
    assert "temperature" not in req and "top_p" not in req  # None -> model defaults (0.7/0.7)
    assert "chunk_length" not in req          # ignored by Drama 3


def test_all_sampling_fields_pass_through():
    job = parse_tts_input({"text": "x", "temperature": 0.8, "top_p": 0.9, "top_k": 40, "max_new_tokens": 0,
                           "single_chunk": True, "normalize": False, "seed": 1})
    req = job.to_server_request()
    assert (req["temperature"], req["top_p"], req["top_k"], req["max_new_tokens"]) == (0.8, 0.9, 40, 0)
    assert req["single_chunk"] is True and req["normalize"] is False


def test_seed_drawn_when_absent():
    job = parse_tts_input({"text": "x"}, rng=random.Random(1))
    assert isinstance(job.seed, int) and 0 <= job.seed < 2 ** 31


@pytest.mark.parametrize("inp", [{}, {"text": ""}, {"text": "   "}, {"text": 5}])
def test_text_required(inp):
    with pytest.raises(InvalidInput):
        parse_tts_input(inp)


def test_text_too_long(monkeypatch):
    monkeypatch.setenv("MAX_TEXT_LENGTH", "10")
    with pytest.raises(TextTooLong) as e:
        parse_tts_input({"text": "a" * 11})
    assert "MAX_TEXT_LENGTH is 10" in str(e.value)
    assert e.value.to_output()["error"].startswith("TEXT_TOO_LONG: ")


def test_max_text_length_zero_means_unlimited(monkeypatch):
    monkeypatch.setenv("MAX_TEXT_LENGTH", "0")
    assert parse_tts_input({"text": "a" * 50000}).text


@pytest.mark.parametrize("fmt", ["wav", "mp3", "flac", "opus", "MP3"])
def test_formats_accepted(fmt):
    assert parse_tts_input({"text": "x", "format": fmt}).format == fmt.lower()


@pytest.mark.parametrize("fmt", ["aac", "ogg", "pcm"])
def test_unknown_format(fmt):
    with pytest.raises(UnsupportedFormat):
        parse_tts_input({"text": "x", "format": fmt})


def test_reference_base64(ref_b64):
    job = parse_tts_input({"text": "x", "reference_audio": [ref_b64], "reference_text": ["Это голос."]})
    ref = job.to_server_request()["references"][0]
    assert isinstance(ref["audio"], bytes) and ref["audio"][:4] == b"RIFF"
    assert ref["text"] == "Это голос."


def test_reference_data_uri_and_single_string(ref_b64):
    job = parse_tts_input({"text": "x", "reference_audio": "data:audio/wav;base64," + ref_b64,
                           "reference_text": "Голос"})
    assert len(job.references) == 1


def test_reference_url_fetched():
    wav = make_wav(1.0)
    calls = []

    def getter(url, timeout, stream):
        calls.append(url)
        return Resp(200, wav)

    job = parse_tts_input({"text": "x", "reference_audio": ["https://example.org/v.wav?sig=SECRET"],
                           "reference_text": ["t"]}, getter=getter)
    assert job.references[0]["audio"] == wav and calls


def test_reference_url_http_error_hides_query():
    with pytest.raises(BadReference) as e:
        parse_tts_input({"text": "x", "reference_audio": ["https://example.org/v.wav?sig=SECRET"],
                         "reference_text": ["t"]}, getter=lambda *a, **k: Resp(404))
    assert "404" in str(e.value) and "SECRET" not in str(e.value)


def test_reference_url_network_error():
    def boom(*a, **k):
        raise ConnectionError("down")

    with pytest.raises(BadReference, match="cannot download"):
        parse_tts_input({"text": "x", "reference_audio": ["http://example.org/a.wav"], "reference_text": ["t"]},
                        getter=boom)


@pytest.mark.parametrize("audio,msg", [
    ("!!!not base64!!!", "neither an http"),
    (base64.b64encode(b"hello world, not audio" * 20).decode(), "not an audio file"),
    (base64.b64encode(b"RIFF\x00\x00\x00\x00WAVEjunkjunkjunkjunkjunkjunkjunkjunkjunk").decode(), "broken WAV"),
    (base64.b64encode(make_wav(0.2)).decode(), "too short"),
    ("", "empty"),
])
def test_broken_reference(audio, msg):
    with pytest.raises(BadReference, match=msg) as e:
        parse_tts_input({"text": "x", "reference_audio": [audio], "reference_text": ["t"]})
    assert e.value.to_output()["error_code"] == "BAD_REFERENCE"


def test_reference_counts_must_match(ref_b64):
    with pytest.raises(BadReference, match="one transcript per"):
        parse_tts_input({"text": "x", "reference_audio": [ref_b64, ref_b64], "reference_text": ["t"]})


def test_reference_transcript_required(ref_b64):
    with pytest.raises(BadReference, match="transcript"):
        parse_tts_input({"text": "x", "reference_audio": [ref_b64], "reference_text": [" "]})


def test_reference_text_without_audio():
    with pytest.raises(InvalidInput):
        parse_tts_input({"text": "x", "reference_text": ["t"]})


def test_reference_id(ref_b64):
    assert parse_tts_input({"text": "x", "reference_id": "kira_v1"}).to_server_request()["reference_id"] == "kira_v1"
    with pytest.raises(InvalidInput):
        parse_tts_input({"text": "x", "reference_id": "../etc"})
    with pytest.raises(InvalidInput, match="not both"):
        parse_tts_input({"text": "x", "reference_id": "a", "reference_audio": [ref_b64], "reference_text": ["t"]})


@pytest.mark.parametrize("key,value", [("temperature", 0.0), ("temperature", 1.5), ("top_p", 0.05),
                                       ("temperature", "hot"), ("temperature", True), ("seed", -1),
                                       ("seed", 1.5), ("max_new_tokens", 100000), ("top_k", -1)])
def test_out_of_range(key, value):
    with pytest.raises(InvalidInput):
        parse_tts_input({"text": "x", key: value})


def test_bool_flags_validated():
    with pytest.raises(InvalidInput):
        parse_tts_input({"text": "x", "single_chunk": "yes"})


def test_too_many_references(ref_b64):
    with pytest.raises(InvalidInput):
        parse_tts_input({"text": "x", "reference_audio": [ref_b64] * 9, "reference_text": ["t"] * 9})
