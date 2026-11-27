"""Readable worker errors. Every error a job can return has a stable code.

The job result carries ``error`` as "CODE: human readable text" (RunPod shows only this
string for a FAILED job) plus ``error_code`` in the output object for programmatic use.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


class WorkerError(Exception):
    code = "WORKER_ERROR"
    #: ask RunPod to replace this worker after the job (broken GPU state, dead server)
    refresh_worker = False

    def __init__(self, message: str, *, code: Optional[str] = None, refresh_worker: Optional[bool] = None,
                 details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        if code:
            self.code = code
        if refresh_worker is not None:
            self.refresh_worker = refresh_worker
        self.details = dict(details or {})

    def to_output(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"error": "%s: %s" % (self.code, self), "error_code": self.code}
        if self.details:
            out["error_details"] = self.details
        if self.refresh_worker:
            out["refresh_worker"] = True
        return out


class InvalidInput(WorkerError):
    code = "INVALID_INPUT"


class TextTooLong(WorkerError):
    code = "TEXT_TOO_LONG"


class BadReference(WorkerError):
    code = "BAD_REFERENCE"


class UnsupportedFormat(WorkerError):
    code = "UNSUPPORTED_FORMAT"


class WeightsMissing(WorkerError):
    code = "WEIGHTS_MISSING"


class OutOfMemory(WorkerError):
    code = "CUDA_OOM"
    refresh_worker = True


class ServerFailed(WorkerError):
    code = "SERVER_FAILED"
    refresh_worker = True


class ServerTimeout(WorkerError):
    code = "SERVER_START_TIMEOUT"
    refresh_worker = True


class GenerationFailed(WorkerError):
    code = "GENERATION_FAILED"


class DownloadFailed(WorkerError):
    code = "DOWNLOAD_FAILED"
