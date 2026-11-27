import base64
import json
import os
import subprocess
import sys

import pytest

from audio import sniff, wav_info
from conftest import ROOT, make_weights


def run(H, inp):
    return H.handler({"id": "job-1", "input": inp})


# ------------------------------------------------------------------ dispatch
def test_unknown_action(env):
    out = run(env.H, {"action": "dance"})
    assert out["error_code"] == "INVALID_INPUT" and "unknown action" in out["error"]


def test_input_not_object(env):
    assert env.H.handler({"input": "text"})["error_code"] == "INVALID_INPUT"
    assert env.H.handler({})["error_code"] == "INVALID_INPUT"


def test_unexpected_exception_is_readable(env, monkeypatch):
    def boom(inp):
        raise KeyError("x")

    monkeypatch.setitem(env.H.ACTIONS, "health", boom)
    out = run(env.H, {"action": "health"})
    assert out["error_code"] == "INTERNAL_ERROR" and out["error"].startswith("INTERNAL_ERROR: KeyError")


# ------------------------------------------------------------------ weights
def test_tts_without_volume(env, monkeypatch, tmp_path):
    monkeypatch.setenv("RUNPOD_VOLUME_PATH", str(tmp_path / "nope"))
    monkeypatch.setenv("WEIGHTS_DIR", str(tmp_path / "nope" / "w"))
    out = run(env.H, {"text": "Привет"})
    assert out["error_code"] == "WEIGHTS_MISSING"
    assert "no network volume" in out["error"] and "download_weights" in out["error"]


def test_tts_without_weights(env):
    out = run(env.H, {"text": "Привет"})
    assert out["error_code"] == "WEIGHTS_MISSING"
    assert "download_weights" in out["error"] and "does not exist" in out["error"]
    assert env.H._server is None  # nothing was started


def test_incomplete_weights_reported(env):
    make_weights(str(env.weights), shards=3, drop_shard=True)
    out = run(env.H, {"text": "x"})
    assert out["error_code"] == "WEIGHTS_MISSING" and "1 of 3 shards missing" in out["error"]


def test_hf_cached_model_layout_is_used(env):
    snap = env.vol / "huggingface-cache" / "hub" / "models--fishaudio--drama-3" / "snapshots" / "abc123"
    make_weights(str(snap))
    out = run(env.H, {"action": "health"})
    assert out["weights"]["ok"] and out["weights"]["source"] == "hf_cache"
    assert out["weights"]["path"].endswith("abc123")


def test_health_without_weights_does_not_start_anything(env):
    out = run(env.H, {"action": "health"})
    assert out["status"] == "degraded" and not out["weights"]["ok"]
    assert "download_weights" in out["hint"]
    assert out["server"]["state"] == "not_started" and env.H._server is None
    assert out["gpu"]["name"] == "NVIDIA A40"
    assert out["max_text_length"] == 3000 and out["device"] == "cuda:0"


def test_boot_warms_up_server(env):
    make_weights(str(env.weights))
    env.H.boot()
    srv = env.H._server
    assert srv is not None
    srv.wait_ready()
    out = run(env.H, {"action": "health"})
    assert out["status"] == "ok" and out["server"]["state"] == "ready"
    assert out["server"]["load_time_s"] is not None


def test_boot_without_weights_logs_and_waits(env, caplog):
    env.H.boot()
    assert env.H._server is None
    assert "WEIGHTS_MISSING at startup" in caplog.text


# ------------------------------------------------------------------ tts happy path
def test_tts_wav_end_to_end(env, ref_b64, monkeypatch):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "[тихо] Кира. Ты в порядке?", "format": "wav", "seed": 42,
                      "temperature": 0.7, "top_p": 0.8, "max_new_tokens": 1024,
                      "reference_audio": [ref_b64], "reference_text": ["Это мой голос."]})
    assert "error" not in out, out
    audio = base64.b64decode(out["audio_base64"])
    rate, dur = wav_info(audio)
    assert out["format"] == "wav" and out["sample_rate"] == rate == 44100
    assert abs(out["duration_sec"] - dur) < 0.002
    assert out["seed_used"] == 42 and out["gen_time_s"] >= 0
    assert out["vram_peak_gb"] == pytest.approx(44.15, abs=0.01)
    assert out["cold_start"] is True and out["server_load_s"] is not None
    assert out["model"] == "fishaudio/drama-3" and out["references"] == 1
    rec = env.records()[-1]
    # what reached the api_server, as msgpack
    assert rec["text"] == "[тихо] Кира. Ты в порядке?" and rec["format"] == "wav" and rec["seed"] == 42
    assert rec["temperature"] == 0.7 and rec["top_p"] == 0.8 and rec["max_new_tokens"] == 1024
    assert rec["references"][0]["audio_type"] == "bytes" and rec["references"][0]["text"] == "Это мой голос."
    # second job on the warm worker
    out2 = run(env.H, {"text": "Ещё раз."})
    assert out2["cold_start"] is False and out2["server_load_s"] is None
    assert isinstance(out2["seed_used"], int)


@pytest.mark.parametrize("fmt,magic", [("mp3", "mp3"), ("flac", "flac"), ("opus", "ogg")])
def test_tts_encoded_formats(env, fmt, magic):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "Формат.", "format": fmt, "seed": 1})
    assert "error" not in out, out
    assert out["format"] == fmt and sniff(base64.b64decode(out["audio_base64"])) == magic
    assert out["sample_rate"] == 44100 and out["duration_sec"] > 0
    assert env.records()[-1]["format"] == "wav"  # flac never reaches the server


def test_reference_id_forwarded(env):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "x", "reference_id": "kira"})
    assert "error" not in out and env.records()[-1]["reference_id"] == "kira"


def test_server_command_flags(env):
    make_weights(str(env.weights))
    srv = env.H.get_server(start=False)
    cmd = srv.command()
    assert cmd[cmd.index("--device") + 1] == "cuda:0"
    assert cmd[cmd.index("--listen") + 1] == "127.0.0.1:5010"
    assert cmd[cmd.index("--llama-checkpoint-path") + 1] == str(env.weights)
    assert cmd[cmd.index("--max-text-length") + 1] == "3000"
    assert "--compile" not in cmd  # not allowed for Drama 3


def test_default_command_uses_fish_venv(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.delenv("FISH_SERVER_CMD")
    cmd = env.H.get_server(start=False).command()
    assert cmd[:2] == ["/app/.venv/bin/python", "tools/api_server.py"]


# ------------------------------------------------------------------ tts errors
def test_bad_reference_error(env):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "x", "reference_audio": ["AAAA"], "reference_text": ["t"]})
    assert out["error_code"] == "BAD_REFERENCE" and out["error"].startswith("BAD_REFERENCE: ")


def test_text_too_long_before_server(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("MAX_TEXT_LENGTH", "20")
    out = run(env.H, {"text": "a" * 21})
    assert out["error_code"] == "TEXT_TOO_LONG" and env.H._server is None
    assert out["error_details"] == {"length": 21, "max": 20}


def test_text_too_long_from_server_is_mapped(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("MAX_TEXT_LENGTH", "30")
    env.H.get_server().wait_ready()          # server started with --max-text-length 30
    monkeypatch.setenv("MAX_TEXT_LENGTH", "0")  # handler check off -> server answers 400
    out = run(env.H, {"text": "b" * 40})
    assert out["error_code"] == "TEXT_TOO_LONG" and "max length is 30" in out["error"]


def test_oom_during_generation(env):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "OOM! длинная сцена"})
    assert out["error_code"] == "CUDA_OOM" and out["refresh_worker"] is True
    assert "shorter text" in out["error"]


def test_server_400_is_invalid_input(env):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "BADREQ!"})
    assert out["error_code"] == "INVALID_INPUT" and "invalid speaker tag" in out["error"]


def test_server_crash_then_restart(env):
    make_weights(str(env.weights))
    out = run(env.H, {"text": "CRASH!"})
    assert out["error_code"] == "SERVER_FAILED" and out["refresh_worker"] is True
    assert "Segmentation fault" in out["error"]
    out2 = run(env.H, {"text": "живой снова"})
    assert "error" not in out2, out2
    assert out2["cold_start"] is True


def test_load_oom(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("FAKE_LOAD_FAIL", "oom")
    out = run(env.H, {"text": "x"})
    assert out["error_code"] == "CUDA_OOM" and "48 GB" in out["error"]


def test_load_crash(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("FAKE_LOAD_FAIL", "crash")
    out = run(env.H, {"text": "x"})
    assert out["error_code"] == "SERVER_FAILED" and "checkpoint is corrupt" in out["error"]


def test_start_timeout(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("FAKE_LOAD_DELAY", "5")
    monkeypatch.setenv("SERVER_START_TIMEOUT", "1")
    out = run(env.H, {"text": "x"})
    assert out["error_code"] == "SERVER_START_TIMEOUT"


def test_generation_timeout(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("GENERATION_TIMEOUT", "1")
    out = run(env.H, {"text": "SLOW!"})
    assert out["error_code"] == "GENERATION_FAILED" and "GENERATION_TIMEOUT" in out["error"]


def test_no_gpu_gives_null_vram(env, monkeypatch):
    make_weights(str(env.weights))
    monkeypatch.setenv("NVIDIA_SMI_BIN", "/nonexistent/nvidia-smi")
    monkeypatch.setattr("gpu.shutil.which", lambda name: None)
    out = run(env.H, {"text": "x"})
    assert "error" not in out and out["vram_peak_gb"] is None


# ------------------------------------------------------------------ runpod SDK path
def test_root_entrypoint_runs_through_runpod_sdk(env, monkeypatch):
    """`python handler.py --test_input ...` = the real RunPod SDK job loop, locally."""
    make_weights(str(env.weights))
    e = dict(os.environ, WARMUP_ON_START="0")
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "handler.py"), "--test_input",
                           json.dumps({"input": {"action": "health"}})],
                          capture_output=True, text=True, timeout=120, env=e, cwd=ROOT)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0, log
    assert "completed successfully" in log and "fishaudio/drama-3" in log
    # import after the subprocess so we assert the version the entrypoint actually embeds
    import handler as _h
    assert "'worker_version': %r" % _h.WORKER_VERSION in log


def test_root_shim_exports_handler():
    import importlib.util
    spec = importlib.util.spec_from_file_location("root_handler", os.path.join(ROOT, "handler.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(mod.handler) and callable(mod.main)


def test_boot_blocks_until_server_ready(env):
    """boot() must not return before the model is loaded (Runpod would mark the worker ready too early)."""
    make_weights(str(env.weights))
    env.H.boot()
    assert env.H._server.state == "ready" and env.H._server.load_time_s is not None
