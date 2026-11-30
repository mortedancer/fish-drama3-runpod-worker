"""RunPod Serverless worker for Fish Audio Drama 3 (fish-speech api_server behind a JSON proxy).

Job input (``{"input": {...}}``):

* TTS (default): text, format (wav|mp3|flac|opus), reference_audio[] (base64 / data: URI / URL)
  + reference_text[], reference_id, temperature, top_p, top_k, seed, max_new_tokens,
  single_chunk, normalize.
* {"action": "health"}: weights / server / GPU state, never starts a download.
* {"action": "download_weights"}: one-time fetch of fishaudio/drama-3 onto the network volume.

Output (TTS): audio_base64, format, sample_rate, duration_sec, seed_used, gen_time_s,
vram_peak_gb, plus cold_start, server_load_s, text_chars, model, worker_version.
Errors: {"error": "CODE: readable text", "error_code": CODE}.
"""

from __future__ import annotations

import base64
import logging
import os
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gpu  # noqa: E402
import weights  # noqa: E402
from audio import convert_wav, ffmpeg_path, wav_info  # noqa: E402
from errors import InvalidInput, WorkerError  # noqa: E402
from inputs import max_text_length, parse_tts_input  # noqa: E402
from server import FishServer  # noqa: E402

WORKER_VERSION = "0.1.5"
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("fish-worker")

_server: Optional[FishServer] = None
_server_lock = threading.Lock()
_boot_check: Optional[weights.WeightsCheck] = None


def get_server(start: bool = True) -> FishServer:
    """The api_server for the weights on the volume (raises WEIGHTS_MISSING without them)."""
    global _server
    with _server_lock:
        check = weights.require_weights()
        if _server is None or _server.checkpoint != check.path:
            if _server is not None:
                _server.stop()
            _server = FishServer(check.path)
        if start and _server.state in ("not_started", "failed"):
            _server.start()
        return _server


def boot() -> None:
    """Called once when the worker process starts: check weights, warm the server up."""
    global _boot_check
    _boot_check = weights.find_weights()
    if not _boot_check.ok:
        log.error("WEIGHTS_MISSING at startup: %s", weights.missing_message(_boot_check))
        return
    log.info("weights found (%s): %s", _boot_check.source, _boot_check.path)
    if os.environ.get("WARMUP_ON_START", "1") not in ("0", "false", "no"):
        # Block until the model is loaded *before* runpod.serverless.start(): the worker then stays
        # "initializing" while Drama 3 loads, instead of reporting ready at once, taking a quick job,
        # and being stopped by a short idle timeout halfway through the load (seen on Runpod, 27.11.2026).
        srv = get_server(start=True)
        try:
            srv.wait_ready()
        except WorkerError as exc:
            log.error("warm-up failed: %s: %s (jobs will report it)", exc.code, exc)


def health(_inp: Dict[str, Any]) -> Dict[str, Any]:
    check = weights.find_weights()
    srv = _server
    out: Dict[str, Any] = {
        "status": "ok" if check.ok and (srv is None or srv.state != "failed") else "degraded",
        "worker_version": WORKER_VERSION,
        "model": weights.repo_id(),
        "weights": check.as_dict(),
        "server": {
            "state": srv.state if srv else "not_started",
            "load_time_s": srv.load_time_s if srv else None,
            "error": srv.error if srv else None,
        },
        "gpu": gpu.query(),
        "max_text_length": max_text_length(),
        "device": os.environ.get("DEVICE", "cuda:0"),
        "ffmpeg": bool(ffmpeg_path()),
    }
    if not check.ok:
        out["hint"] = weights.missing_message(check)
    return out


def tts(inp: Dict[str, Any], getter: Optional[Callable] = None) -> Dict[str, Any]:
    job = parse_tts_input(inp, getter=getter)
    srv = get_server(start=True)
    waited = srv.wait_ready()
    cold = not srv.cold_start_reported
    srv.cold_start_reported = True
    timeout = float(os.environ.get("GENERATION_TIMEOUT", "600"))
    t0 = time.time()
    with gpu.PeakSampler() as sampler:
        wav = srv.tts(job.to_server_request(), timeout=timeout)
    gen_time = time.time() - t0
    try:
        sample_rate, duration = wav_info(wav)
    except ValueError as exc:
        raise WorkerError("api_server returned audio that is not a WAV (%s)" % exc, code="GENERATION_FAILED")
    audio = wav if job.format == "wav" else convert_wav(wav, job.format)
    out = {
        "audio_base64": base64.b64encode(audio).decode("ascii"),
        "format": job.format,
        "sample_rate": sample_rate,
        "duration_sec": round(duration, 3),
        "seed_used": job.seed,
        "gen_time_s": round(gen_time, 3),
        "vram_peak_gb": sampler.peak_gb,
        "cold_start": cold,
        "server_load_s": srv.load_time_s if cold else None,
        "server_wait_s": round(waited, 3),
        "text_chars": len(job.text),
        "references": len(job.references),
        "model": weights.repo_id(),
        "worker_version": WORKER_VERSION,
    }
    log.info("tts: %d chars -> %.2f s audio in %.2f s (seed %d, cold=%s, vram_peak=%s GB)",
             len(job.text), duration, gen_time, job.seed, cold, sampler.peak_gb)
    return out


ACTIONS = {
    "health": health,
    "download_weights": lambda inp: weights.download_weights(inp),
    "tts": tts,
}


def handler(job: Dict[str, Any]) -> Dict[str, Any]:
    inp = (job or {}).get("input")
    try:
        if not isinstance(inp, dict):
            raise InvalidInput("job input must be a JSON object")
        action = str(inp.get("action") or "tts").lower()
        fn = ACTIONS.get(action)
        if fn is None:
            raise InvalidInput("unknown action '%s'; use one of: %s" % (action, ", ".join(sorted(ACTIONS))))
        return fn(inp)
    except WorkerError as exc:
        log.warning("job failed: %s: %s", exc.code, exc)
        return exc.to_output()
    except Exception as exc:  # noqa: BLE001 - never leak a raw trace as the only message
        log.exception("unexpected error")
        return {"error": "INTERNAL_ERROR: %s: %s" % (type(exc).__name__, str(exc)[:300]),
                "error_code": "INTERNAL_ERROR"}


def main() -> None:
    import runpod

    boot()
    runpod.serverless.start({"handler": handler})


if __name__ == "__main__":
    main()
