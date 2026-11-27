"""Drama 3 weights on the RunPod volume: find, verify, and (once) download them.

Weights are never baked into the image. Two supported layouts under /runpod-volume:

1. Network volume (default):   $WEIGHTS_DIR (default /runpod-volume/checkpoints/drama-3),
   filled once by the job {"action": "download_weights"}.
2. RunPod cached model:        /runpod-volume/huggingface-cache/hub/models--fishaudio--drama-3/
   snapshots/<hash>/ when the endpoint's "Model" field is set to fishaudio/drama-3
   (RunPod downloads it while the worker is scaled down; that time is not billed).
"""

from __future__ import annotations

import glob
import json
import logging
import os
import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from errors import DownloadFailed, WeightsMissing

log = logging.getLogger("fish-worker")

VOLUME_ROOT = "/runpod-volume"
DEFAULT_REPO = "fishaudio/drama-3"
# HF usedStorage of fishaudio/drama-3 on 27.11.2026: 81 099 016 510 bytes (~75.5 GiB).
EXPECTED_BYTES = 81_099_016_510
SAFETY_MARGIN_BYTES = 2 * 1024 ** 3


def volume_root() -> str:
    return os.environ.get("RUNPOD_VOLUME_PATH", VOLUME_ROOT)


def weights_dir() -> str:
    return os.environ.get("WEIGHTS_DIR") or os.path.join(volume_root(), "checkpoints", "drama-3")


def repo_id() -> str:
    return os.environ.get("HF_MODEL_ID", DEFAULT_REPO)


def hf_cache_candidates() -> List[str]:
    org, _, name = repo_id().partition("/")
    base = os.path.join(volume_root(), "huggingface-cache", "hub", "models--%s--%s" % (org, name), "snapshots")
    return sorted(glob.glob(os.path.join(base, "*")), key=lambda p: os.path.getmtime(p), reverse=True)


@dataclass
class WeightsCheck:
    ok: bool
    path: str
    source: str  # "volume" | "hf_cache" | "none"
    problems: List[str] = field(default_factory=list)
    missing_shards: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {"ok": self.ok, "path": self.path, "source": self.source, "problems": list(self.problems),
                "missing_shards": self.missing_shards[:20]}


def check_dir(path: str) -> List[str]:
    """Problems with a checkpoint dir; [] means it looks complete."""
    if not os.path.isdir(path):
        return ["%s does not exist" % path]
    problems: List[str] = []
    if not os.path.isfile(os.path.join(path, "config.json")):
        problems.append("config.json is missing")
    shards = glob.glob(os.path.join(path, "*.safetensors"))
    if not shards:
        problems.append("no *.safetensors shards")
    index = os.path.join(path, "model.safetensors.index.json")
    if os.path.isfile(index):
        try:
            with open(index, "r", encoding="utf-8") as fh:
                wanted = sorted(set((json.load(fh).get("weight_map") or {}).values()))
        except (OSError, ValueError):
            wanted = []
            problems.append("model.safetensors.index.json is unreadable")
        missing = [s for s in wanted if not os.path.isfile(os.path.join(path, s))]
        if missing:
            problems.append("%d of %d shards missing (interrupted download?)" % (len(missing), len(wanted)))
    if not os.path.isfile(os.path.join(path, "codec.pth")) and not os.environ.get("DECODER_CHECKPOINT_PATH"):
        problems.append("codec.pth is missing (and DECODER_CHECKPOINT_PATH is not set)")
    return problems


def find_weights() -> WeightsCheck:
    primary = weights_dir()
    problems = check_dir(primary)
    if not problems:
        return WeightsCheck(True, primary, "volume")
    for cand in hf_cache_candidates():
        if not check_dir(cand):
            return WeightsCheck(True, cand, "hf_cache")
    return WeightsCheck(False, primary, "none", problems=problems)


def missing_message(check: WeightsCheck) -> str:
    if not os.path.isdir(volume_root()):
        where = "no network volume is mounted at %s" % volume_root()
        fix = ("attach a network volume of at least 80 GB to the endpoint, then run the job "
               '{"input": {"action": "download_weights"}} once, or set the endpoint Model field to %s '
               "(RunPod cached model)" % repo_id())
    else:
        where = "Drama 3 weights not found in %s (%s)" % (check.path, "; ".join(check.problems) or "empty")
        fix = 'run the job {"input": {"action": "download_weights"}} once to fetch %s onto the volume' % repo_id()
    return "%s. Fix: %s." % (where, fix)


def require_weights() -> WeightsCheck:
    check = find_weights()
    if not check.ok:
        raise WeightsMissing(missing_message(check), details=check.as_dict())
    return check


def _dir_bytes(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def download_weights(inp: Optional[Dict[str, Any]] = None, snapshot_download: Optional[Callable] = None,
                     disk_usage: Callable = shutil.disk_usage) -> Dict[str, Any]:
    """One-time HF -> volume download. Resumable; refuses to start without enough space."""
    inp = inp or {}
    root = volume_root()
    target = weights_dir()
    if not os.path.isdir(root):
        raise DownloadFailed("no network volume mounted at %s: attach a volume (>= 80 GB) to the endpoint first" % root)
    existing = find_weights()
    if existing.ok and existing.source == "volume" and not inp.get("force"):
        return {"status": "already_present", "path": existing.path, "repo": repo_id()}
    os.makedirs(target, exist_ok=True)
    present = _dir_bytes(target)
    need = max(0, EXPECTED_BYTES - present) + SAFETY_MARGIN_BYTES
    free = disk_usage(target).free
    if free < need:
        raise DownloadFailed("not enough space on the volume: %.1f GB free, need about %.1f GB more for %s "
                             "(~75.5 GiB total). Increase the volume size to at least 80 GB."
                             % (free / 1e9, need / 1e9, repo_id()),
                             details={"free_bytes": free, "need_bytes": need})
    lock = os.path.join(target, ".download.lock")
    if os.path.exists(lock) and time.time() - os.path.getmtime(lock) < 3 * 3600 and not inp.get("force"):
        raise DownloadFailed("another download_weights job seems to be running (lock %s, < 3 h old); "
                             "writing to one volume from two workers corrupts it" % lock)
    if snapshot_download is None:
        # huggingface_hub >= 1.0 downloads through hf-xet; HF_XET_HIGH_PERFORMANCE uses all cores.
        os.environ.setdefault("HF_XET_HIGH_PERFORMANCE", "1")
        from huggingface_hub import snapshot_download as _sd
        snapshot_download = _sd
    started = time.time()
    with open(lock, "w") as fh:
        fh.write(str(os.getpid()))
    try:
        log.info("download_weights: %s -> %s (%.1f GB free)", repo_id(), target, free / 1e9)
        snapshot_download(repo_id=repo_id(), revision=os.environ.get("HF_REVISION") or None,
                          local_dir=target, max_workers=int(os.environ.get("HF_DOWNLOAD_WORKERS", "8")))
    except Exception as exc:  # noqa: BLE001
        raise DownloadFailed("download of %s failed: %s: %s (re-run the job to resume)"
                             % (repo_id(), type(exc).__name__, str(exc)[:300]))
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass
    problems = check_dir(target)
    if problems:
        raise DownloadFailed("download finished but the checkpoint is incomplete: %s" % "; ".join(problems))
    elapsed = time.time() - started
    size = _dir_bytes(target)
    log.info("download_weights: done in %.0f s, %.1f GB", elapsed, size / 1e9)
    return {"status": "downloaded", "path": target, "repo": repo_id(), "bytes": size,
            "elapsed_s": round(elapsed, 1)}
