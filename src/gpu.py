"""VRAM peak while the api_server generates (it is a separate process, so we ask nvidia-smi)."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from typing import Dict, Optional


def _smi() -> Optional[str]:
    return os.environ.get("NVIDIA_SMI_BIN") or shutil.which("nvidia-smi")


def query() -> Optional[Dict[str, float]]:
    """{"used_gb", "total_gb", "name"} of GPU 0, or None without a GPU / nvidia-smi."""
    exe = _smi()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.used,memory.total,name", "--format=csv,noheader,nounits",
                              "-i", "0"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    parts = [p.strip() for p in out.stdout.strip().splitlines()[0].split(",")]
    try:
        return {"used_gb": round(float(parts[0]) / 1024.0, 2), "total_gb": round(float(parts[1]) / 1024.0, 2),
                "name": parts[2] if len(parts) > 2 else ""}
    except (ValueError, IndexError):
        return None


class PeakSampler:
    """Samples GPU memory every ``interval`` s in a thread; ``peak_gb`` is None without a GPU."""

    def __init__(self, interval: float = 0.25):
        self.interval = interval
        self.peak_gb: Optional[float] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _sample(self) -> None:
        q = query()
        if q is not None:
            self.peak_gb = q["used_gb"] if self.peak_gb is None else max(self.peak_gb, q["used_gb"])

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self._sample()

    def __enter__(self) -> "PeakSampler":
        self._sample()
        if _smi():
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._sample()
