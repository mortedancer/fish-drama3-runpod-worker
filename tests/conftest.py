import base64
import importlib
import io
import json
import math
import os
import socket
import struct
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# Box rule: tests only ever listen on 5010 (fake api_server) / 5011 (fake reference host).
FAKE_PORT = 5010


def make_wav(seconds=1.0, rate=16000):
    n = int(seconds * rate)
    frames = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 220 * i / rate))) for i in range(n))
    hdr = b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVE"
    hdr += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    hdr += b"data" + struct.pack("<I", len(frames))
    return hdr + frames


@pytest.fixture
def ref_b64():
    return base64.b64encode(make_wav(1.2)).decode()


def make_weights(path, shards=2, codec=True, drop_shard=False):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "config.json"), "w") as fh:
        json.dump({"model_type": "fish_omni"}, fh)
    names = ["model-%05d-of-%05d.safetensors" % (i + 1, shards) for i in range(shards)]
    with open(os.path.join(path, "model.safetensors.index.json"), "w") as fh:
        json.dump({"weight_map": {"w%d" % i: n for i, n in enumerate(names)}}, fh)
    for i, n in enumerate(names):
        if drop_shard and i == 0:
            continue
        with open(os.path.join(path, n), "wb") as fh:
            fh.write(b"\0" * 16)
    if codec:
        with open(os.path.join(path, "codec.pth"), "wb") as fh:
            fh.write(b"\0" * 16)
    return path


def port_free(port):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # TIME_WAIT is fine (server sets it too)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated volume + fake api_server command + fake nvidia-smi; returns a namespace."""
    vol = tmp_path / "runpod-volume"
    vol.mkdir()
    monkeypatch.setenv("RUNPOD_VOLUME_PATH", str(vol))
    monkeypatch.setenv("WEIGHTS_DIR", str(vol / "checkpoints" / "drama-3"))
    monkeypatch.delenv("DECODER_CHECKPOINT_PATH", raising=False)
    monkeypatch.setenv("FISH_SERVER_CMD", "%s %s" % (sys.executable, os.path.join(ROOT, "tests", "fake_fish_server.py")))
    monkeypatch.setenv("FISH_SPEECH_DIR", ROOT)
    monkeypatch.setenv("FISH_API_LISTEN", "127.0.0.1:%d" % FAKE_PORT)
    monkeypatch.setenv("SERVER_POLL_INTERVAL", "0.1")
    monkeypatch.setenv("SERVER_START_TIMEOUT", "20")
    monkeypatch.setenv("MAX_TEXT_LENGTH", "3000")
    record = tmp_path / "requests.jsonl"
    monkeypatch.setenv("FAKE_RECORD", str(record))
    smi = tmp_path / "nvidia-smi"
    smi.write_text("#!/bin/sh\necho '45210, 49140, NVIDIA A40'\n")
    smi.chmod(0o755)
    monkeypatch.setenv("NVIDIA_SMI_BIN", str(smi))
    for _ in range(50):
        if port_free(FAKE_PORT):
            break
        time.sleep(0.1)
    import handler as H
    H._server = None

    class NS:
        pass

    ns = NS()
    ns.vol = vol
    ns.weights = vol / "checkpoints" / "drama-3"
    ns.record = record
    ns.H = H
    ns.tmp = tmp_path

    def records():
        if not record.exists():
            return []
        return [json.loads(l) for l in record.read_text().splitlines() if l.strip()]

    ns.records = records
    yield ns
    if H._server is not None:
        H._server.stop()
        H._server = None
    for _ in range(50):
        if port_free(FAKE_PORT):
            break
        time.sleep(0.1)
