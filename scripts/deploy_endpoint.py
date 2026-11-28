#!/usr/bin/env python3
"""Print a Runpod Serverless create-endpoint plan for this Drama 3 worker.

Dry-run by default: no HTTP calls. Never prints RUNPOD_API_KEY or HF_TOKEN.

  python3 scripts/deploy_endpoint.py
  python3 scripts/deploy_endpoint.py --print-curl
  python3 scripts/deploy_endpoint.py --apply --i-confirm-spend   # after a human yes
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_IMAGE = "ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.4"
DEFAULT_NAME = "fish-drama3-tts"
MIG_EXCLUDE = "NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 2g.48gb"
MODEL_REF = "https://huggingface.co/fishaudio/drama-3:main"
CREATE_URL = "https://api.runpod.io/v2/serverless"
SECRET_KEYS = ("RUNPOD_API_KEY", "HF_TOKEN", "AUTHORIZATION", "API_KEY")


def endpoint_body(name: str, image: str, flashboot: str, exclude_mig: bool) -> dict:
    gpu = {
        "pools": ["ADA_48_PRO"],
        "count": 1,
        "allowedCudaVersions": ["13.2", "13.1", "13.0", "12.9"],
    }
    if exclude_mig:
        gpu["excludedTypes"] = [MIG_EXCLUDE]
    return {
        "name": name,
        "image": image,
        "type": "QUEUE",
        "disk": 30,
        "gpu": gpu,
        "workers": {"min": 0, "max": 1, "idleTimeout": 60, "initTimeout": 1800},
        "scaling": {"type": "QUEUE_DELAY", "queueDelay": 4},
        "flashboot": flashboot,
        "timeout": 900000,
        "env": {
            "DEVICE": "cuda:0",
            "HF_MODEL_ID": "fishaudio/drama-3",
            "WEIGHTS_DIR": "/runpod-volume/checkpoints/drama-3",
            "MAX_TEXT_LENGTH": "3000",
            "WARMUP_ON_START": "1",
            "SERVER_START_TIMEOUT": "1200",
            "GENERATION_TIMEOUT": "600",
        },
    }


def redact(value: str) -> str:
    for key in SECRET_KEYS:
        secret = os.environ.get(key)
        if secret:
            value = value.replace(secret, "<redacted>")
    return value


def key_status() -> str:
    return "set" if os.environ.get("RUNPOD_API_KEY") else "missing"


def runpodctl_commands(name: str, image: str, flashboot: str) -> str:
    flash = " \\\n  --flash-boot" if flashboot == "FLASHBOOT" else ""
    return f"""# 1) Serverless template (one template per endpoint):
runpodctl template create \\
  --name "{name}-tpl" \\
  --image "{image}" \\
  --serverless \\
  --container-disk-in-gb 30 \\
  --env '{{"DEVICE":"cuda:0","HF_MODEL_ID":"fishaudio/drama-3","WEIGHTS_DIR":"/runpod-volume/checkpoints/drama-3","MAX_TEXT_LENGTH":"3000","WARMUP_ON_START":"1","SERVER_START_TIMEOUT":"1200","GENERATION_TIMEOUT":"600"}}'

# 2) Endpoint with a cached model (replace TEMPLATE_ID). This is the
#    documented way to attach fishaudio/drama-3; v2 REST create has no
#    model-reference field (see skills/deploy-runpod/SKILL.md).
runpodctl serverless create \\
  --template-id "$TEMPLATE_ID" \\
  --name "{name}" \\
  --gpu-id ADA_48_PRO \\
  --workers-min 0 \\
  --workers-max 1 \\
  --idle-timeout 60 \\
  --execution-timeout 900 \\
  --min-cuda-version 12.9 \\
  --model-reference {MODEL_REF}{flash}
"""


def print_plan(body: dict, args: argparse.Namespace) -> None:
    print("Drama 3 Runpod deploy plan (DRY RUN — no API call)")
    print(f"  RUNPOD_API_KEY: {key_status()}")
    print(f"  HF_TOKEN: {'set' if os.environ.get('HF_TOKEN') else 'not set (ok; model is public)'}")
    print("  After the human confirms spend, attach a cached model or a >= 80 GB volume")
    print("  before sending jobs. Do not touch unrelated endpoints.")
    print()
    print("v2 REST body (POST /v2/serverless):")
    print(json.dumps(body, indent=2, ensure_ascii=False))
    print()
    print("runpodctl (preferred if you want the cached model in the same step):")
    print(runpodctl_commands(args.name, args.image, body["flashboot"]))
    if args.print_curl or True:
        # Always show the curl so a dry-run is complete; --print-curl kept for compatibility.
        payload = json.dumps(body, ensure_ascii=False)
        print("curl (Authorization uses $RUNPOD_API_KEY; do not expand/echo the key):")
        print(
            "curl -sS -X POST https://api.runpod.io/v2/serverless \\\n"
            '  -H "Authorization: Bearer $RUNPOD_API_KEY" \\\n'
            '  -H "Content-Type: application/json" \\\n'
            f"  -d '{payload}'"
        )
        print()
        print("This body does not attach a cached model. After a 201, run:")
        print(
            f'  runpodctl serverless update "$ENDPOINT_ID" --model-reference {MODEL_REF}'
        )
        print("or set Model = fishaudio/drama-3 in the console.")


def apply(body: dict) -> int:
    if not os.environ.get("RUNPOD_API_KEY"):
        print("error: RUNPOD_API_KEY is not set; refusing to apply", file=sys.stderr)
        return 2
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        CREATE_URL,
        data=data,
        method="POST",
        headers={
            "Authorization": "Bearer " + os.environ["RUNPOD_API_KEY"],
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", "replace")
        print(
            f"error: POST /v2/serverless returned HTTP {exc.code}: {redact(err_body)}",
            file=sys.stderr,
        )
        return 1
    except urllib.error.URLError as exc:
        print(f"error: request failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except ValueError:
        print(f"error: non-JSON response (HTTP {status})", file=sys.stderr)
        return 1
    endpoint_id = parsed.get("id")
    name = parsed.get("name")
    print(f"created endpoint id={endpoint_id} name={name} (HTTP {status})")
    print("Next: attach Model fishaudio/drama-3, then health + TTS as in the skill.")
    print("Do not update or delete any other endpoint.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Dry-run (default) a Runpod Serverless create request for this worker."
    )
    parser.add_argument("--name", default=DEFAULT_NAME, help="endpoint name (min 3 chars)")
    parser.add_argument("--image", default=DEFAULT_IMAGE, help="container image")
    parser.add_argument(
        "--flashboot",
        choices=("FLASHBOOT", "OFF", "PRIORITY_FLASHBOOT"),
        default="FLASHBOOT",
        help="v2 REST flashboot value (default FLASHBOOT)",
    )
    parser.add_argument(
        "--no-exclude-mig",
        action="store_true",
        help="do not add the Blackwell 2g.48gb MIG exclusion from hub.json",
    )
    parser.add_argument(
        "--print-curl",
        action="store_true",
        help="include a curl command (always printed on dry-run; kept as an alias)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="POST the v2 REST body (requires --i-confirm-spend and RUNPOD_API_KEY)",
    )
    parser.add_argument(
        "--i-confirm-spend",
        action="store_true",
        help="required with --apply; means a human already approved this spend",
    )
    args = parser.parse_args()
    if len(args.name) < 3:
        print("error: --name must be at least 3 characters", file=sys.stderr)
        return 2
    body = endpoint_body(args.name, args.image, args.flashboot, not args.no_exclude_mig)
    if args.apply:
        if not args.i_confirm_spend:
            print(
                "error: --apply requires --i-confirm-spend after an explicit human yes",
                file=sys.stderr,
            )
            return 2
        print("Submitting POST /v2/serverless (this creates an endpoint).")
        return apply(body)
    print_plan(body, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
