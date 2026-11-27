"""Static checks for files that cannot be exercised on the box (no docker, no RunPod)."""

import json
import os
import re
import shutil
import subprocess

import pytest

from conftest import ROOT

DIGEST = "sha256:b5d72a2f39aa3e08c897140c5f381171d2aac57779cb3ef416a0324b445772a0"


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


def instructions():
    out = []
    for line in read("Dockerfile").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            out.append(s)
    return out


def test_base_image_pinned_by_digest():
    text = read("Dockerfile")
    m = re.search(r"^ARG FISH_BASE=(\S+)$", text, re.M)
    assert m and m.group(1) == "fishaudio/fish-speech:server-cuda@" + DIGEST
    assert re.search(r"^FROM \$\{FISH_BASE\}$", text, re.M)


def test_no_weights_in_image():
    text = read("Dockerfile").lower()
    for bad in ("snapshot_download", "huggingface-cli download", "hf download", "git lfs", ".safetensors",
                "codec.pth", "copy checkpoints", "add checkpoints"):
        assert bad not in "\n".join(i.lower() for i in instructions()), bad
    assert "checkpoints" in read(".dockerignore") and "*.safetensors" in read(".dockerignore")


def test_entrypoint_reset_and_handler_cmd():
    ins = instructions()
    assert "ENTRYPOINT []" in ins
    assert 'CMD ["/opt/worker-venv/bin/python", "-u", "/worker/handler.py"]' in ins
    assert "HEALTHCHECK NONE" in ins
    # every COPY source exists in the repo
    for i in ins:
        if i.startswith("COPY "):
            for src in i.split()[1:-1]:
                if not src.startswith("--"):
                    assert os.path.exists(os.path.join(ROOT, src.rstrip("/"))), src


def test_handler_deps_in_separate_venv():
    text = read("Dockerfile")
    assert "uv venv /opt/worker-venv" in text
    assert "/app/.venv/bin/pip" not in text and "--python /app/.venv" not in text


def test_single_gpu_env():
    assert "DEVICE=cuda:0" in read("Dockerfile")


@pytest.mark.skipif(not shutil.which("hadolint") and not os.path.exists("/tmp/hadolint"), reason="hadolint not installed")
def test_hadolint_clean():
    exe = shutil.which("hadolint") or "/tmp/hadolint"
    proc = subprocess.run([exe, os.path.join(ROOT, "Dockerfile")], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_hub_json_matches_runpod_reference():
    hub = json.loads(read(".runpod", "hub.json"))
    for key in ("title", "description", "type", "category", "config"):
        assert hub.get(key), key
    assert hub["type"] == "serverless" and hub["category"] == "audio"
    cfg = hub["config"]
    assert cfg["runsOn"] == "GPU" and isinstance(cfg["containerDiskInGb"], int)
    assert cfg["gpuCount"] == 1
    pools = {"AMPERE_16", "AMPERE_24", "ADA_24", "AMPERE_48", "ADA_48_PRO", "AMPERE_80", "ADA_80_PRO", "HOPPER_141"}
    ids = [g.strip() for g in cfg["gpuIds"].split(",")]
    assert ids and all(g in pools or g.startswith("-NVIDIA ") for g in ids)   # "-<GPU id>" excludes one type
    assert all(not g.endswith("_24") and not g.endswith("_16") for g in ids)  # Drama 3 FP8 needs 48 GB
    keys = set()
    for env in cfg["env"]:
        assert "key" in env and ("value" in env or "input" in env)
        keys.add(env["key"])
        if "input" in env:
            assert env["input"]["type"] in ("string", "number", "boolean", "huggingface")
            assert "name" in env["input"] and "description" in env["input"]
    assert {"DEVICE", "WEIGHTS_DIR", "MAX_TEXT_LENGTH"} <= keys
    for preset in cfg.get("presets", []):
        assert preset["name"] and set(preset["defaults"]) <= keys


def test_tests_json_matches_runpod_reference():
    t = json.loads(read(".runpod", "tests.json"))
    assert t["tests"]
    for case in t["tests"]:
        assert case["name"] and isinstance(case["input"], dict)
        assert isinstance(case.get("timeout", 1), int)
    assert t["config"]["gpuTypeId"] in ("NVIDIA A40", "NVIDIA RTX A6000", "NVIDIA L40S", "NVIDIA L40")
    assert t["config"]["gpuCount"] == 1


def test_hub_required_files_present():
    for name in ("handler.py", "Dockerfile", "README.md"):
        assert os.path.isfile(os.path.join(ROOT, name)), name


def test_license_and_notice():
    assert "FISH AUDIO COMMUNITY LICENSE AGREEMENT" in read("LICENSE-FISH-AUDIO")
    notice = read("NOTICE")
    assert "Fish Audio Community License, Version 1.0" in notice and "Built with Fish Audio" in notice
    readme = read("README.md")
    assert "Hosted Service" in readme and "80 GB" in readme and "48 GB" in readme


def test_env_example_has_no_values_for_secrets():
    for line in read(".env.example").splitlines():
        if re.match(r"^\s*(RUNPOD_API_KEY|HF_TOKEN)\s*=", line):
            assert line.split("=", 1)[1].strip() == "", line


ATTRIBUTION = "These Fish Audio Materials are licensed under the Fish Audio Community License, Version 1.0. Copyright © 39 AI, INC. All Rights Reserved."


def test_full_attribution():
    assert read("LICENSE-FISH-AUDIO").startswith("# FISH AUDIO COMMUNITY LICENSE AGREEMENT")
    assert "Version 1.0" in read("LICENSE-FISH-AUDIO")
    notice = read("NOTICE")
    assert ATTRIBUTION in notice and "Our own code" in notice and "39 AI, Inc." in notice
    readme = read("README.md")
    assert readme.index("## Credits / Acknowledgements") < readme.index("## Requirements")
    for link in ("https://huggingface.co/fishaudio/drama-3", "https://github.com/fishaudio/fish-speech", "https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE", "https://fish.audio"):
        assert link in readme and link in notice, link
    assert "Built with Fish Audio" in readme and ATTRIBUTION in readme
    import json as _json
    # Hub card descriptions are stored in a short varchar (community reports: 191).
    # Keep the blurb short; the full license and attribution live in README and NOTICE.
    hub = _json.loads(read(".runpod", "hub.json"))
    desc = hub["description"]
    assert "Built with Fish Audio" in desc and "Template only" in desc and "README" in desc
    assert ATTRIBUTION not in desc or len(desc) <= 189  # full legal text does not fit the card
    assert len(desc) <= 189, "hub.json description is %d chars (max 189)" % len(desc)
    assert hub.get("iconUrl", "").startswith("https://")
    for env in hub["config"]["env"]:
        d = (env.get("input") or {}).get("description", "")
        assert len(d) <= 189, "%s description is %d chars (max 189)" % (env.get("key"), len(d))
    assert "GENERATION_TIMEOUT" in {e["key"] for e in hub["config"]["env"]}
