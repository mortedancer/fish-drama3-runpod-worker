"""Audio helpers: WAV header parsing, format sniffing, ffmpeg conversion, reference loading."""

from __future__ import annotations

import base64
import binascii
import os
import shutil
import struct
import subprocess
import tempfile
from typing import Callable, Optional, Tuple

from errors import BadReference, UnsupportedFormat

#: formats the fish-speech api_server can return itself (schema.ServeTTSRequest.format)
SERVER_FORMATS = ("wav", "pcm", "mp3", "opus")
#: formats a job may ask for; flac is produced from the server's wav with ffmpeg
OUTPUT_FORMATS = ("wav", "mp3", "flac", "opus")
MAX_REFERENCE_BYTES = int(os.environ.get("MAX_REFERENCE_BYTES", str(20 * 1024 * 1024)))


def wav_info(data: bytes) -> Tuple[int, float]:
    """(sample_rate, duration_sec) of a PCM WAV. Raises ValueError for anything else."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    pos = 12
    rate = channels = bits = 0
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if cid == b"fmt ":
            if size < 16:
                raise ValueError("short fmt chunk")
            _fmt, channels, rate, _brate, _align, bits = struct.unpack("<HHIIHH", data[body:body + 16])
        elif cid == b"data":
            if not rate or not channels or not bits:
                raise ValueError("data chunk before fmt chunk")
            # Streaming writers put 0 / 0xFFFFFFFF as the size: use what is really there.
            avail = len(data) - body
            nbytes = avail if size in (0, 0xFFFFFFFF) or size > avail else size
            frame = channels * (bits // 8)
            return rate, (nbytes / frame) / float(rate) if frame else 0.0
        pos = body + size + (size & 1)
    raise ValueError("no data chunk")


def sniff(data: bytes) -> Optional[str]:
    """Container guess from magic bytes: wav, mp3, flac, ogg, m4a, webm or None."""
    head = data[:16]
    if head[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        return "mp3"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None


def decode_base64_audio(value: str, index: int) -> bytes:
    text = value.strip()
    if text.startswith("data:"):
        _, _, text = text.partition(",")
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise BadReference("reference_audio[%d] is neither an http(s) URL nor valid base64" % index)
    return raw


def fetch_url(url: str, index: int, getter: Optional[Callable] = None, timeout: float = 30.0) -> bytes:
    """Download a reference from an http(s) URL with a size cap."""
    import requests

    get = getter or requests.get
    try:
        resp = get(url, timeout=timeout, stream=True)
    except Exception as exc:  # noqa: BLE001 - network errors of any kind
        raise BadReference("reference_audio[%d]: cannot download %s (%s)" % (index, _short(url), type(exc).__name__))
    if getattr(resp, "status_code", 200) != 200:
        raise BadReference("reference_audio[%d]: %s answered HTTP %s" % (index, _short(url), resp.status_code))
    chunks = []
    total = 0
    for chunk in resp.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_REFERENCE_BYTES:
            raise BadReference("reference_audio[%d]: larger than %d MB" % (index, MAX_REFERENCE_BYTES // (1024 * 1024)))
        chunks.append(chunk)
    return b"".join(chunks)


def load_reference(value, index: int, getter: Optional[Callable] = None) -> bytes:
    """Bytes of one reference clip given as base64 / data: URI / http(s) URL, validated."""
    if not isinstance(value, str) or not value.strip():
        raise BadReference("reference_audio[%d] is empty" % index)
    text = value.strip()
    if text.lower().startswith(("http://", "https://")):
        raw = fetch_url(text, index, getter=getter)
    else:
        raw = decode_base64_audio(text, index)
    if not raw:
        raise BadReference("reference_audio[%d] decoded to 0 bytes" % index)
    if len(raw) > MAX_REFERENCE_BYTES:
        raise BadReference("reference_audio[%d]: larger than %d MB" % (index, MAX_REFERENCE_BYTES // (1024 * 1024)))
    kind = sniff(raw)
    if kind is None:
        raise BadReference("reference_audio[%d] is not an audio file (expected wav, mp3, flac, ogg)" % index)
    if kind == "wav":
        try:
            _rate, dur = wav_info(raw)
        except ValueError as exc:
            raise BadReference("reference_audio[%d]: broken WAV (%s)" % (index, exc))
        if dur < 0.5:
            raise BadReference("reference_audio[%d] is too short (%.2f s, need at least 0.5 s)" % (index, dur))
    return raw


def ffmpeg_path() -> Optional[str]:
    return os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg")


def convert_wav(wav: bytes, fmt: str, timeout: float = 120.0) -> bytes:
    """wav -> flac / mp3 / opus with ffmpeg (shipped in the fish-speech image)."""
    exe = ffmpeg_path()
    if not exe:
        raise UnsupportedFormat("format '%s' needs ffmpeg, which is not installed in this image" % fmt)
    codec = {"flac": ["-c:a", "flac"], "mp3": ["-c:a", "libmp3lame", "-b:a", "192k"],
             "opus": ["-c:a", "libopus", "-b:a", "64k"]}.get(fmt)
    if codec is None:
        raise UnsupportedFormat("cannot convert to '%s'" % fmt)
    ext = "ogg" if fmt == "opus" else fmt
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.wav")
        dst = os.path.join(tmp, "out." + ext)
        with open(src, "wb") as fh:
            fh.write(wav)
        proc = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-i", src] + codec + [dst],
                              capture_output=True, timeout=timeout)
        if proc.returncode != 0 or not os.path.isfile(dst):
            raise UnsupportedFormat("ffmpeg could not encode %s: %s" % (fmt, proc.stderr.decode("utf-8", "replace")[-300:]))
        with open(dst, "rb") as fh:
            return fh.read()


def _short(url: str) -> str:
    # Never echo query strings: presigned URLs carry credentials.
    return url.split("?", 1)[0][:120]
