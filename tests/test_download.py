import os
from collections import namedtuple

import pytest

import weights
from conftest import make_weights
from errors import DownloadFailed

Usage = namedtuple("Usage", "total used free")
BIG = Usage(200e9, 0, 150e9)


def test_download_requires_volume(env, monkeypatch, tmp_path):
    monkeypatch.setenv("RUNPOD_VOLUME_PATH", str(tmp_path / "missing"))
    out = env.H.handler({"input": {"action": "download_weights"}})
    assert out["error_code"] == "DOWNLOAD_FAILED" and "no network volume" in out["error"]


def test_download_refuses_small_volume(env):
    with pytest.raises(DownloadFailed, match="not enough space") as e:
        weights.download_weights({}, snapshot_download=lambda **k: None,
                                 disk_usage=lambda p: Usage(50e9, 0, 40e9))
    assert "80 GB" in str(e.value)


def test_download_success(env):
    calls = {}

    def fake_sd(repo_id, revision, local_dir, max_workers):
        calls.update(repo_id=repo_id, revision=revision, local_dir=local_dir)
        make_weights(local_dir)

    out = weights.download_weights({}, snapshot_download=fake_sd, disk_usage=lambda p: BIG)
    assert out["status"] == "downloaded" and out["repo"] == "fishaudio/drama-3"
    assert calls["local_dir"] == str(env.weights) and calls["revision"] is None
    assert not os.path.exists(os.path.join(str(env.weights), ".download.lock"))
    # second call is a no-op
    again = weights.download_weights({}, snapshot_download=lambda **k: pytest.fail("re-download"),
                                     disk_usage=lambda p: BIG)
    assert again["status"] == "already_present"


def test_download_pinned_revision(env, monkeypatch):
    monkeypatch.setenv("HF_REVISION", "0123abc")
    seen = {}

    def fake_sd(**k):
        seen.update(k)
        make_weights(k["local_dir"])

    weights.download_weights({}, snapshot_download=fake_sd, disk_usage=lambda p: BIG)
    assert seen["revision"] == "0123abc"


def test_download_failure_is_readable_and_resumable(env):
    def fake_sd(**k):
        raise OSError("connection reset")

    with pytest.raises(DownloadFailed, match="re-run the job to resume"):
        weights.download_weights({}, snapshot_download=fake_sd, disk_usage=lambda p: BIG)
    assert not os.path.exists(os.path.join(str(env.weights), ".download.lock"))


def test_download_incomplete_result(env):
    def fake_sd(**k):
        make_weights(k["local_dir"], shards=4, drop_shard=True)

    with pytest.raises(DownloadFailed, match="incomplete"):
        weights.download_weights({}, snapshot_download=fake_sd, disk_usage=lambda p: BIG)


def test_concurrent_download_blocked(env):
    os.makedirs(str(env.weights), exist_ok=True)
    open(os.path.join(str(env.weights), ".download.lock"), "w").close()
    with pytest.raises(DownloadFailed, match="another download_weights"):
        weights.download_weights({}, snapshot_download=lambda **k: None, disk_usage=lambda p: BIG)


def test_download_action_via_handler(env, monkeypatch):
    monkeypatch.setattr(weights, "download_weights",
                        lambda inp, snapshot_download=None, disk_usage=None: {"status": "downloaded"})
    assert env.H.handler({"input": {"action": "download_weights"}}) == {"status": "downloaded"}
