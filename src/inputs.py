"""Job input (the spec's JSON) -> fish-speech ServeTTSRequest fields.

Spec field            -> fish-speech /v1/tts (msgpack, fish_speech/utils/schema.py)
text                  -> text
format wav|mp3|flac   -> format (flac: server makes wav, the worker converts with ffmpeg)
reference_audio[] +   -> references: [{audio: <bytes>, text: <transcript>}]
  reference_text[]       (base64, data: URI or http(s) URL; the schema has no URL field)
reference_id          -> reference_id (a voice saved on THIS server under /app/references,
                         not a public fish.audio voice id)
temperature, top_p    -> temperature, top_p (schema range 0.1..1.0; None = model default 0.7)
seed                  -> seed (the worker draws one when absent so seed_used is always known)
max_new_tokens        -> max_new_tokens (0 = model cap; Drama 3: 600 frames/chunk)
single_chunk, top_k,  -> passed through (Drama 3 extras)
  normalize
"""

from __future__ import annotations

import os
import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from audio import OUTPUT_FORMATS, load_reference
from errors import BadReference, InvalidInput, TextTooLong, UnsupportedFormat

DEFAULT_MAX_TEXT_LENGTH = 3000
REFERENCE_ID_RE = re.compile(r"^[a-zA-Z0-9\-_ ]{1,255}$")
MAX_REFERENCES = 8
MAX_NEW_TOKENS_CAP = 4096


def max_text_length() -> int:
    try:
        return max(0, int(os.environ.get("MAX_TEXT_LENGTH", str(DEFAULT_MAX_TEXT_LENGTH))))
    except ValueError:
        return DEFAULT_MAX_TEXT_LENGTH


@dataclass
class TTSJob:
    text: str
    format: str = "wav"
    references: List[Dict[str, Any]] = field(default_factory=list)
    reference_id: Optional[str] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    top_k: Optional[int] = None
    seed: int = 0
    max_new_tokens: Optional[int] = None
    single_chunk: bool = False
    normalize: bool = True

    def server_format(self) -> str:
        # Always ask the server for WAV: exact duration/sample rate, then encode locally.
        return "wav"

    def to_server_request(self) -> Dict[str, Any]:
        req: Dict[str, Any] = {
            "text": self.text,
            "format": self.server_format(),
            "references": [{"audio": r["audio"], "text": r["text"]} for r in self.references],
            "reference_id": self.reference_id,
            "seed": self.seed,
            "normalize": self.normalize,
            "streaming": False,
            "use_memory_cache": "off",
        }
        if self.single_chunk:
            req["single_chunk"] = True
        for key in ("temperature", "top_p", "top_k", "max_new_tokens"):
            value = getattr(self, key)
            if value is not None:
                req[key] = value
        return req


def _float(inp: Dict[str, Any], key: str, lo: float, hi: float) -> Optional[float]:
    value = inp.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidInput("%s must be a number in [%s, %s]" % (key, lo, hi))
    value = float(value)
    if not (lo <= value <= hi):
        raise InvalidInput("%s=%s is out of range [%s, %s]" % (key, value, lo, hi))
    return value


def _int(inp: Dict[str, Any], key: str, lo: int, hi: int) -> Optional[int]:
    value = inp.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        else:
            raise InvalidInput("%s must be an integer in [%d, %d]" % (key, lo, hi))
    if not (lo <= value <= hi):
        raise InvalidInput("%s=%s is out of range [%d, %d]" % (key, value, lo, hi))
    return value


def _as_list(value, key: str) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, (str, dict)):
        return [value]
    if isinstance(value, list):
        return value
    raise InvalidInput("%s must be a list" % key)


def parse_tts_input(inp: Dict[str, Any], getter: Optional[Callable] = None,
                    rng: Optional[random.Random] = None) -> TTSJob:
    if not isinstance(inp, dict):
        raise InvalidInput("input must be a JSON object")
    text = inp.get("text")
    if not isinstance(text, str) or not text.strip():
        raise InvalidInput("text is required (non-empty string)")
    limit = max_text_length()
    if limit and len(text) > limit:
        raise TextTooLong("text has %d characters, MAX_TEXT_LENGTH is %d; split it into several jobs"
                          % (len(text), limit), details={"length": len(text), "max": limit})

    fmt = str(inp.get("format") or "wav").lower().strip()
    if fmt not in OUTPUT_FORMATS:
        raise UnsupportedFormat("format '%s' is not supported; use one of: %s" % (fmt, ", ".join(OUTPUT_FORMATS)))

    audios = _as_list(inp.get("reference_audio"), "reference_audio")
    texts = _as_list(inp.get("reference_text"), "reference_text")
    if len(audios) > MAX_REFERENCES:
        raise InvalidInput("at most %d reference clips per job" % MAX_REFERENCES)
    if texts and not audios:
        raise InvalidInput("reference_text given without reference_audio")
    if audios and len(texts) != len(audios):
        raise BadReference("reference_text must have one transcript per reference_audio clip "
                           "(got %d audio, %d text)" % (len(audios), len(texts)))
    references = []
    for i, (audio_value, ref_text) in enumerate(zip(audios, texts)):
        if not isinstance(ref_text, str) or not ref_text.strip():
            raise BadReference("reference_text[%d] is empty: Drama 3 needs the transcript of the clip" % i)
        references.append({"audio": load_reference(audio_value, i, getter=getter), "text": ref_text.strip()})

    reference_id = inp.get("reference_id")
    if reference_id is not None:
        if not isinstance(reference_id, str) or not REFERENCE_ID_RE.match(reference_id):
            raise InvalidInput("reference_id must be 1-255 chars of letters, digits, space, '-' or '_' "
                               "(a voice saved on this worker, not a fish.audio id)")
        if references:
            raise InvalidInput("give either reference_audio/reference_text or reference_id, not both")

    seed = _int(inp, "seed", 0, 2 ** 31 - 1)
    if seed is None:
        seed = (rng or random.SystemRandom()).randint(0, 2 ** 31 - 1)

    single_chunk = inp.get("single_chunk", False)
    normalize = inp.get("normalize", True)
    if not isinstance(single_chunk, bool) or not isinstance(normalize, bool):
        raise InvalidInput("single_chunk and normalize must be true/false")

    return TTSJob(
        text=text,
        format=fmt,
        references=references,
        reference_id=reference_id,
        temperature=_float(inp, "temperature", 0.1, 1.0),
        top_p=_float(inp, "top_p", 0.1, 1.0),
        top_k=_int(inp, "top_k", 0, 1000),
        seed=seed,
        max_new_tokens=_int(inp, "max_new_tokens", 0, MAX_NEW_TOKENS_CAP),
        single_chunk=single_chunk,
        normalize=normalize,
    )
