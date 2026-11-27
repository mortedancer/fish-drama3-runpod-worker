"""Lifecycle of the local fish-speech api_server and the JSON -> msgpack proxy call."""

from __future__ import annotations

import collections
import logging
import os
import shlex
import subprocess
import sys
import threading
import time
from typing import Any, Deque, Dict, List, Optional

import ormsgpack
import requests

from errors import GenerationFailed, OutOfMemory, ServerFailed, ServerTimeout, TextTooLong, InvalidInput

log = logging.getLogger("fish-worker")

OOM_MARKERS = ("cuda out of memory", "outofmemoryerror", "cuda error: out of memory", "cublas_status_alloc_failed")


def _host_port() -> str:
    return os.environ.get("FISH_API_LISTEN", "127.0.0.1:8080")


class FishServer:
    """Starts ``tools/api_server.py`` on localhost, waits for /v1/health, proxies /v1/tts."""

    def __init__(self, checkpoint: str):
        self.checkpoint = checkpoint
        self.listen = _host_port()
        self.base = "http://%s" % self.listen
        self.proc: Optional[subprocess.Popen] = None
        self.state = "not_started"  # not_started | starting | ready | failed
        self.error: Optional[str] = None
        self.started_at: Optional[float] = None
        self.load_time_s: Optional[float] = None
        self.cold_start_reported = False
        self.log_tail: Deque[str] = collections.deque(maxlen=400)
        self._ready = threading.Event()
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- start
    def command(self) -> List[str]:
        custom = os.environ.get("FISH_SERVER_CMD")
        if custom:
            cmd = shlex.split(custom)
        else:
            py = os.environ.get("FISH_PYTHON", "/app/.venv/bin/python")
            cmd = [py, "tools/api_server.py"]
        cmd += ["--listen", self.listen, "--llama-checkpoint-path", self.checkpoint,
                "--device", os.environ.get("DEVICE", "cuda:0"),
                "--max-text-length", os.environ.get("MAX_TEXT_LENGTH", "3000")]
        decoder = os.environ.get("DECODER_CHECKPOINT_PATH")
        if decoder:
            cmd += ["--decoder-checkpoint-path", decoder]
        if os.environ.get("FISH_HALF", "") in ("1", "true"):
            cmd.append("--half")
        extra = os.environ.get("FISH_SERVER_EXTRA_ARGS")
        if extra:
            cmd += shlex.split(extra)
        return cmd

    def start(self) -> None:
        with self._lock:
            if self.state in ("starting", "ready") and self.alive():
                return
            self._ready.clear()
            self.state, self.error, self.load_time_s = "starting", None, None
            self.cold_start_reported = False
            self.started_at = time.time()
            env = dict(os.environ)
            # Drama 3 must stay on one GPU on serverless (plain "cuda" may take up to 4).
            env.setdefault("DEVICE", "cuda:0")
            env["LLAMA_CHECKPOINT_PATH"] = self.checkpoint
            cmd = self.command()
            log.info("starting fish-speech api_server: %s", " ".join(shlex.quote(c) for c in cmd))
            self.proc = subprocess.Popen(cmd, cwd=os.environ.get("FISH_SPEECH_DIR", "/app"), env=env,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         errors="replace", bufsize=1)
            threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
            threading.Thread(target=self._wait_ready, args=(self.proc,), daemon=True).start()

    def _pump(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            line = line.rstrip()
            self.log_tail.append(line)
            print("[api_server] " + line, flush=True)

    def _wait_ready(self, proc: subprocess.Popen) -> None:
        timeout = float(os.environ.get("SERVER_START_TIMEOUT", "1200"))
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                self._fail("api_server exited with code %s while loading. Last log lines: %s"
                           % (proc.returncode, self.tail(8)))
                return
            try:
                r = requests.get(self.base + "/v1/health", timeout=2)
                if r.status_code == 200:
                    self.load_time_s = round(time.time() - (self.started_at or time.time()), 1)
                    self.state = "ready"
                    log.info("fish-speech api_server ready in %.1f s (checkpoint %s)", self.load_time_s, self.checkpoint)
                    self._ready.set()
                    return
            except requests.RequestException:
                pass
            time.sleep(float(os.environ.get("SERVER_POLL_INTERVAL", "1.0")))
        self._fail("api_server did not answer /v1/health within %.0f s (SERVER_START_TIMEOUT)" % timeout,
                   timeout_error=True)
        try:
            proc.kill()
        except OSError:
            pass

    def _fail(self, message: str, timeout_error: bool = False) -> None:
        self.state = "failed"
        self.error = message
        self.timeout_error = timeout_error
        log.error(message)
        self._ready.set()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def tail(self, n: int = 20) -> str:
        return " | ".join(list(self.log_tail)[-n:])

    def wait_ready(self) -> float:
        """Block until ready; returns seconds spent waiting. Raises a readable error."""
        if self.state == "not_started" or (self.state == "ready" and not self.alive()):
            self.start()
        t0 = time.time()
        self._ready.wait(timeout=float(os.environ.get("SERVER_START_TIMEOUT", "1200")) + 5)
        if self.state != "ready":
            msg = self.error or "api_server is not ready"
            if self.tail_has_oom():
                raise OutOfMemory("model did not fit into GPU memory while loading (Drama 3 FP8 needs >= 48 GB "
                                  "VRAM). %s" % msg)
            if getattr(self, "timeout_error", False):
                raise ServerTimeout(msg)
            raise ServerFailed(msg)
        return time.time() - t0

    def tail_has_oom(self, n: int = 60) -> bool:
        text = "\n".join(list(self.log_tail)[-n:]).lower()
        return any(m in text for m in OOM_MARKERS)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.state = "not_started"

    # ------------------------------------------------------------------ tts
    def tts(self, request: Dict[str, Any], timeout: float) -> bytes:
        """POST /v1/tts with a msgpack body; returns the audio bytes."""
        body = ormsgpack.packb(request)
        mark = len(self.log_tail)
        try:
            resp = requests.post(self.base + "/v1/tts", data=body, timeout=timeout,
                                 headers={"Content-Type": "application/msgpack"})
        except requests.Timeout:
            raise GenerationFailed("generation took longer than %.0f s (GENERATION_TIMEOUT)" % timeout)
        except requests.RequestException as exc:
            if not self.alive():
                self.state = "failed"
                if self.tail_has_oom():
                    raise OutOfMemory("api_server crashed: CUDA out of memory. Use a shorter text or a GPU with "
                                      "more memory. %s" % self.tail(4))
                raise ServerFailed("api_server crashed during generation (exit %s). Last log lines: %s"
                                   % (self.proc.returncode if self.proc else "?", self.tail(8)))
            raise GenerationFailed("cannot reach api_server: %s" % type(exc).__name__)
        if resp.status_code == 200:
            if not resp.content:
                raise GenerationFailed("api_server returned empty audio")
            return resp.content
        detail = _detail(resp)
        new_lines = "\n".join(list(self.log_tail)[max(0, mark - 5):]).lower()
        if any(m in new_lines for m in OOM_MARKERS) or any(m in detail.lower() for m in OOM_MARKERS):
            raise OutOfMemory("CUDA out of memory while generating. Use a shorter text (or single_chunk=false), "
                              "fewer/shorter reference clips, or a GPU with more memory.")
        if resp.status_code == 400 and "too long" in detail.lower():
            raise TextTooLong(detail)
        if resp.status_code in (400, 422):
            raise InvalidInput("api_server rejected the request: %s" % detail[:400])
        raise GenerationFailed("api_server HTTP %s: %s" % (resp.status_code, detail[:400]))


def _detail(resp) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            return str(data.get("detail") or data.get("message") or data)
        return str(data)
    except ValueError:
        return (resp.text or "")[:400]


def python_exe() -> str:
    return sys.executable
