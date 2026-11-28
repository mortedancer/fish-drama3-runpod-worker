---
name: deploy-runpod
description: Deploy this Fish Audio Drama 3 worker as a Runpod Serverless endpoint from the Hub listing or from a custom image. Use when asked to deploy, create or tear down an endpoint, attach weights, or run a paid smoke test. Do not use for unrelated endpoints or other projects.
---

# Deploy Fish Audio Drama 3 on Runpod Serverless

Follow this skill to deploy **this repository** as a private queue-based Serverless endpoint. The worker is a JSON front end around official fish-speech `tools/api_server.py`. Image tag for this release: `ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.4` (`worker_version` `0.1.4`).

Read [README.md](../../README.md) for the API, measured numbers, and license. A dry-run helper that only prints a plan (unless you pass explicit spend flags) is [scripts/deploy_endpoint.py](../../scripts/deploy_endpoint.py).

Docs and flags below were checked against this repo (commit of this skill) and public Runpod docs on 28.11.2026. Do not invent fields.

## 1. Safety rules (do these first)

1. **Confirm with the human before any spend.** Creating the endpoint with `workers.min = 0` does not start a GPU by itself, but the first job, a `download_weights` job, a network volume, and a warm idle tail all cost money. State the expected cost band and wait for an explicit yes.
2. **Never print, log, commit, or paste secrets.** That includes `RUNPOD_API_KEY`, `HF_TOKEN`, `Authorization` headers, `?api_key=` query strings, and `~/.runpod/config.toml`. To check a key is present: `test -n "$RUNPOD_API_KEY" && echo "RUNPOD_API_KEY is set"`. Redact values if a command echoes a request.
3. **Never touch unrelated endpoints.** Before create/update/delete, list endpoints (`runpodctl serverless list`, without `--include-template` — that output can contain secrets). Do not modify or delete an endpoint you did not just create in this session. Do not touch endpoints used by other projects (including MFlow / Mary Studio, or a production LocalPlayTTS endpoint) unless the human named that exact endpoint ID and asked you to change it.
4. **One generator at a time.** Set `workers.max = 1`. Do not deploy a second test endpoint in parallel. Do not run two `download_weights` jobs on the same volume (the worker uses a lock; a second job fails or can corrupt the volume). Send TTS jobs one after another on the same warm worker.
5. **Do not expose the endpoint as a public TTS API** for other people's text or voice samples. That is a Fish Audio **Hosted Service** (§III(c)) and needs a separate license (`business@fish.audio`). Private use, and studio work where the deployer runs every generation, is not a Hosted Service. Voice cloning only with the speaker's consent (§IV(b)).
6. **Prefer a dry run.** Run `python3 scripts/deploy_endpoint.py` first. Do not pass `--apply` until the human has confirmed spend.

## 2. Prerequisites

* A Runpod account with enough credit for the test (see Cost guardrails). API key from the Runpod console, in the environment only:

  ```bash
  export RUNPOD_API_KEY=...   # typed or sourced, never echoed
  test -n "$RUNPOD_API_KEY" && echo "RUNPOD_API_KEY is set"
  ```

  Scope needed to create an endpoint: `serverless:write`. Optional: `account:read` to read spend limits.
* Optional: `HF_TOKEN` — `fishaudio/drama-3` is public (`gated: false`); a token only raises Hugging Face rate limits. Needed only for `download_weights` if you hit rate limits, not for the worker's TTS path when using a cached model.
* Tooling, at least one of: the [Runpod console](https://console.runpod.io), [runpodctl](https://docs.runpod.io/runpodctl/overview), or `curl` + `python3`. `runpodctl` is the easiest path for a cached model (see unverifiable notes).
* GPU target: **48 GB Ada**. Official minimum for Drama 3 FP8. **Recommended / tested** (27.11.2026): **L40S** or **RTX 6000 Ada**. Hub / pool: `ADA_48_PRO`, excluding the MIG slice `NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 2g.48gb` (see `.runpod/hub.json`). Do not pick `AMPERE_48` (A40 / A6000): no native FP8, untested here.
* Host CUDA **≥ 12.9**. Allow **12.9, 13.0, 13.1, 13.2**. On 27.11.2026 Runpod L40S hosts reported only 12.4 and 13.2, so an endpoint restricted to 12.9/13.0 got no worker. The base image is `fishaudio/fish-speech:server-cuda` (needs `cuda>=12.9`).
* Weights are **not** in the image (~6.1 GB compressed). Provide storage:
  * **Cached model (recommended):** endpoint Model = `fishaudio/drama-3`. Runpod downloads to `/runpod-volume/huggingface-cache/hub/models--fishaudio--drama-3/snapshots/<hash>/` while the worker is scaled down (**not billed**). The worker finds it automatically (`source: hf_cache`). One cached model per endpoint. Checkpoint size ~75.5 GiB (81.1 GB).
  * **Network volume:** ≥ **80 GB**, in a data center that has L40S / 6000 Ada, mounted at `/runpod-volume`. Then run `download_weights` once (GPU time is billed, ~5–10 minutes). Volume storage is billed even when `workers.min = 0`.

## 3. Recommended endpoint settings

These match README recommendations (used on the authors' endpoint except FlashBoot):

| Setting | Value | Notes |
|---|---|---|
| Type | Queue-based (`QUEUE` / `QB`) | This worker uses `/run` and `/runsync`, not a load-balancer HTTP server |
| GPU pool | `ADA_48_PRO` minus the Blackwell 2g.48gb MIG slice | 1 GPU |
| CUDA | allow 12.9, 13.0, 13.1, 13.2 (or `minCudaVersion` 12.9) | Do not send both an allow-list and a floor on v2 REST (400) |
| Container disk | 30 GB | Hub default |
| `workers.min` / Active workers | **0** | Scale to zero |
| `workers.max` | **1** | One generator |
| Idle timeout | **60 s** | 5 s is cheaper in the tail but every pause is a cold start |
| Execution timeout | ≥ **900 s** (v2 REST `timeout` is **milliseconds**, e.g. `900000`) | `download_weights` jobs should set job `policy.executionTimeout` to `3600000` |
| Initialization timeout | **600–1800 s** (v2 REST `workers.initTimeout`, seconds) | Leave `WARMUP_ON_START=1` so load happens during init |
| FlashBoot | **on** if the plan still has a free slot | Authors had to leave it off (`FLASHBOOT_ENDPOINT_LIMIT_EXCEEDED`, plan limit 3). This worker was **not** measured with FlashBoot on. New endpoints often have it on by default. |

Environment variables (set on the endpoint; also listed in `.env.example` and `.runpod/hub.json`):

| Variable | Default | Role |
|---|---|---|
| `DEVICE` | `cuda:0` | Required; plain `cuda` may try up to 4 GPUs |
| `HF_MODEL_ID` | `fishaudio/drama-3` | Repo to download / name in job output |
| `WEIGHTS_DIR` | `/runpod-volume/checkpoints/drama-3` | Network-volume checkpoint; ignored when a cached model is found |
| `HF_REVISION` | empty = `main` | Optional pin for `download_weights` |
| `MAX_TEXT_LENGTH` | `3000` (`600` in the dialogue preset) | Characters per job; `0` = no limit |
| `SERVER_START_TIMEOUT` | `1200` | Seconds to wait for api_server to load |
| `GENERATION_TIMEOUT` | `600` | Seconds allowed for one generate |
| `WARMUP_ON_START` | `1` | Load Drama 3 during worker init |
| `HF_TOKEN` | empty | Optional; only for HF rate limits on `download_weights` |

`RUNPOD_API_KEY` is **not** a worker env var. It is only for your client scripts.

## 4. Path A — deploy from the Runpod Hub

Listing: [mortedancer/fish-drama3-runpod-worker](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker). The Hub reads `.runpod/hub.json`, `.runpod/tests.json`, and README from a **GitHub release**, usually 30–60 minutes after a new tag. If the listing is missing or **Deploy** is unavailable (moderation still pending), use Path B with the public GHCR image.

### Console

1. Open the listing → **Deploy → Create Endpoint**. The Hub fills GPU pool `ADA_48_PRO`, container disk 30 GB, CUDA 12.9–13.2, and env presets.
2. Storage: set **Model** to `fishaudio/drama-3` (recommended), **or** attach a ≥ 80 GB network volume.
3. Optional preset: *Network volume (default)* (`MAX_TEXT_LENGTH=3000`) or *Short lines (dialogue)* (`MAX_TEXT_LENGTH=600`).
4. Apply the settings in the table above (`workers.min` 0, `workers.max` 1, idle 60 s, execution ≥ 900 s, init 600–1800 s, FlashBoot if a slot is free).
5. Deploy. Record the new **endpoint ID**. Do not change any other endpoint.

### runpodctl

The Hub listing's opaque `--hub-id` is not stored in this repo. Look it up, then create:

```bash
runpodctl hub search fish-drama3-runpod-worker
# Confirm the row is mortedancer/fish-drama3-runpod-worker, then:

runpodctl serverless create \
  --hub-id "$HUB_ID" \
  --name "fish-drama3-tts" \
  --gpu-id ADA_48_PRO \
  --workers-min 0 \
  --workers-max 1 \
  --idle-timeout 60 \
  --execution-timeout 900 \
  --flash-boot \
  --model-reference https://huggingface.co/fishaudio/drama-3:main \
  --env DEVICE=cuda:0 \
  --env WARMUP_ON_START=1 \
  --env MAX_TEXT_LENGTH=3000
```

`--env` is honored with `--hub-id` (it overrides Hub release defaults). With `--template-id`, `--env` is ignored; put env on the template instead. `--execution-timeout` is in **seconds** (the CLI converts to ms). `--model-reference` is the documented way to attach a cached model; the format is the Hugging Face URL plus a ref (`:main`, a tag, or a commit). If `hub search` fails, use the console (Path A) or Path B.

If FlashBoot returns `FLASHBOOT_ENDPOINT_LIMIT_EXCEEDED`, create again without `--flash-boot` (or set it off in the console).

## 5. Path B — your own image, then an endpoint

Use this when the Hub listing is not available, you forked the repo, or you need a locally built image.

### 5a. Choose or build an image

Public release image (no build required):

`ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.4`

Built by `.github/workflows/ghcr.yml` on each GitHub release. The package must stay **public** so Runpod can pull it without a registry credential. A fork builds `ghcr.io/<you>/fish-drama3-runpod-worker:<tag>`.

Or build and push yourself (from the repo root):

```bash
docker build -t ghcr.io/<you>/fish-drama3-runpod-worker:dev .
docker push ghcr.io/<you>/fish-drama3-runpod-worker:dev
```

Or connect this GitHub repo in Runpod → Serverless → *New Endpoint → Import Git Repository* (Runpod builds the Dockerfile on each GitHub release). Do not bake weights into the image.

### 5b. runpodctl (preferred for a cached model)

Each Serverless template can be bound to only one endpoint. Create a fresh template per endpoint:

```bash
runpodctl template create \
  --name "fish-drama3-tts-tpl" \
  --image "ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.4" \
  --serverless \
  --container-disk-in-gb 30 \
  --env '{"DEVICE":"cuda:0","HF_MODEL_ID":"fishaudio/drama-3","WEIGHTS_DIR":"/runpod-volume/checkpoints/drama-3","MAX_TEXT_LENGTH":"3000","WARMUP_ON_START":"1","SERVER_START_TIMEOUT":"1200","GENERATION_TIMEOUT":"600"}'

# Note the template id, then:
runpodctl serverless create \
  --template-id "$TEMPLATE_ID" \
  --name "fish-drama3-tts" \
  --gpu-id ADA_48_PRO \
  --workers-min 0 \
  --workers-max 1 \
  --idle-timeout 60 \
  --execution-timeout 900 \
  --flash-boot \
  --min-cuda-version 12.9 \
  --model-reference https://huggingface.co/fishaudio/drama-3:main
```

`--min-cuda-version 12.9` is an open floor (accepts 13.x). That is the intended equivalent of the Hub allow-list. To exclude the Blackwell MIG slice, set the same exclusion as `.runpod/hub.json` in the console or via v2 REST `gpu.excludedTypes` after create if the CLI has no exclude flag.

If you use a network volume instead of a cached model, drop `--model-reference` and add `--network-volume-id "$VOLUME_ID"` (volume ≥ 80 GB, same region as the GPU).

### 5c. v2 REST

`POST https://api.runpod.io/v2/serverless` with `Authorization: Bearer $RUNPOD_API_KEY` and `Content-Type: application/json`. Scope: `serverless:write`. Returns **201**. `timeout` is milliseconds. `workers.initTimeout` is seconds.

```bash
python3 scripts/deploy_endpoint.py --print-curl
# Review the body. After the human confirms spend:
# python3 scripts/deploy_endpoint.py --apply --i-confirm-spend
```

Equivalent body (Path B, no cached-model field — see unverifiable notes):

```json
{
  "name": "fish-drama3-tts",
  "image": "ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.4",
  "type": "QUEUE",
  "disk": 30,
  "gpu": {
    "pools": ["ADA_48_PRO"],
    "count": 1,
    "excludedTypes": ["NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 2g.48gb"],
    "allowedCudaVersions": ["13.2", "13.1", "13.0", "12.9"]
  },
  "workers": {"min": 0, "max": 1, "idleTimeout": 60, "initTimeout": 1800},
  "scaling": {"type": "QUEUE_DELAY", "queueDelay": 4},
  "flashboot": "FLASHBOOT",
  "timeout": 900000,
  "env": {
    "DEVICE": "cuda:0",
    "HF_MODEL_ID": "fishaudio/drama-3",
    "WEIGHTS_DIR": "/runpod-volume/checkpoints/drama-3",
    "MAX_TEXT_LENGTH": "3000",
    "WARMUP_ON_START": "1",
    "SERVER_START_TIMEOUT": "1200",
    "GENERATION_TIMEOUT": "600"
  }
}
```

Then attach the cached model in the console (**Model** = `fishaudio/drama-3`) or with:

```bash
runpodctl serverless update "$ENDPOINT_ID" \
  --model-reference https://huggingface.co/fishaudio/drama-3:main
```

If you use a volume instead, add a `mounts.network[].volumeId` field (or create the endpoint, then attach the volume in the console).

### 5d. GraphQL (template + `saveEndpoint`)

GraphQL `saveEndpoint` **requires** `name`, `templateId`, and `gpuIds`. Create a Serverless template first (`runpodctl template create --serverless`, or the templates API). Then:

```bash
curl -s -X POST https://api.runpod.io/graphql \
  -H "Authorization: Bearer $RUNPOD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"query":"mutation ($input: EndpointInput!) { saveEndpoint(input: $input) { id name gpuIds workersMin workersMax idleTimeout } }","variables":{"input":{"name":"fish-drama3-tts","templateId":"YOUR_TEMPLATE_ID","gpuIds":"ADA_48_PRO,-NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 2g.48gb","type":"QB","scalerType":"QUEUE_DELAY","scalerValue":4,"workersMin":0,"workersMax":1,"idleTimeout":60}}}'
```

Set FlashBoot in the console or via v2 REST (`flashboot: "FLASHBOOT"`) if you want it; GraphQL examples use enum `flashBootType: FLASHBOOT` (unquoted in a raw query string). Prefer a Bearer header over `?api_key=` (query strings leak into logs). Attach the cached model afterwards with runpodctl or the console, as for v2 REST. Official examples: [Manage endpoints](https://docs.runpod.io/sdks/graphql/manage-endpoints).

## 6. Fill weights, smoke test, decode audio

If you attached a **network volume** and no cached model, fill it once (skip when Model is `fishaudio/drama-3`):

```bash
curl -s -X POST "https://api.runpod.ai/v2/$ENDPOINT_ID/run" \
  -H "Authorization: Bearer $RUNPOD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"input": {"action": "download_weights"}, "policy": {"executionTimeout": 3600000}}'
```

The job is resumable, refuses to start if the volume has < ~83 GB free, and takes a lock so two workers cannot write at once. Poll `/status/$JOB_ID` until `COMPLETED`. Success looks like `{"status":"downloaded",...}` or `{"status":"already_present",...}`.

### Health

Do not use a short-lived `/runsync` for the first call on a cold worker (~44–46 s plus model load). Use `/run` and poll `/status`:

```bash
JOB=$(curl -s -X POST "https://api.runpod.ai/v2/$ENDPOINT_ID/run" \
  -H "Authorization: Bearer $RUNPOD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"input": {"action": "health"}}')
JOB_ID=$(printf '%s' "$JOB" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -s "https://api.runpod.ai/v2/$ENDPOINT_ID/status/$JOB_ID" \
  -H "Authorization: Bearer $RUNPOD_API_KEY"
```

`health` never starts a download. Expected `output` when weights are present and the server is up (or still starting):

* `status`: `"ok"` if weights were found and the server is not `failed`, else `"degraded"`
* `worker_version`: `"0.1.4"`
* `model`: `"fishaudio/drama-3"`
* `weights.ok`: `true`; `weights.source`: `"hf_cache"` or `"volume"`; `weights.path` set
* `gpu` present; `max_text_length`: `3000` (or `600`); `device`: `"cuda:0"`; `ffmpeg`: `true`
* If `weights.ok` is false, `hint` explains how to fix `WEIGHTS_MISSING`

### TTS smoke test (default voice, no clone)

Use a short original line (the first Hub sample). No `reference_audio` — do not clone a real person.

```bash
JOB=$(curl -s -X POST "https://api.runpod.ai/v2/$ENDPOINT_ID/run" \
  -H "Authorization: Bearer $RUNPOD_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"input":{"text":"[спокойно, тепло] Привет! Это проверка голоса Drama 3.","format":"mp3","seed":42}}')
JOB_ID=$(printf '%s' "$JOB" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
# poll /status until COMPLETED / FAILED / CANCELLED / TIMED_OUT
```

A completed job has `status: COMPLETED` and the TTS object under `output`. Expected keys:

* `audio_base64` (not a URL), `format` `"mp3"`, `sample_rate` **44100**, `duration_sec` > 0
* `seed_used` `42`, `gen_time_s`, `text_chars` (character count of the text), `references` `0`
* `model` `"fishaudio/drama-3"`, `worker_version` `"0.1.4"`
* First job after a load: `cold_start` `true` and `server_load_s` set (measured ~36 s on L40S with a cached model)

On failure, `output` has `error` (`"CODE: readable text"`) and `error_code`. Common codes: `WEIGHTS_MISSING`, `INVALID_INPUT`, `TEXT_TOO_LONG`, `CUDA_OOM`, `SERVER_START_TIMEOUT`, `GENERATION_FAILED`, `DOWNLOAD_FAILED`.

### Decode audio

Write `output.audio_base64` to a file. Example, with the `/status` JSON on stdin:

```bash
curl -s "https://api.runpod.ai/v2/$ENDPOINT_ID/status/$JOB_ID" \
  -H "Authorization: Bearer $RUNPOD_API_KEY" \
  | python3 -c 'import base64,json,pathlib,sys
body=json.load(sys.stdin); out=body.get("output") or body
if "error" in out: raise SystemExit(out)
fmt=out.get("format") or "wav"
path=pathlib.Path("smoke."+fmt)
path.write_bytes(base64.b64decode(out["audio_base64"]))
print("wrote", path, out["duration_sec"], "s, seed_used=", out["seed_used"])'
```

Play `smoke.mp3` (or `smoke.wav`). Do not commit generated audio unless the human asked.

## 7. Cost guardrails

Measured on the authors' L40S (`ADA_48_PRO`) endpoint, FlashBoot **off**, 27–28.11.2026 (not a published benchmark). Public Flex rate then: **$1.89/h = $0.000525/s** ([runpod.io/pricing](https://www.runpod.io/pricing); re-check before quoting a live price).

* Warm worker, idle timeout 60 s: about **$0.002 per line**. A 6-line scene was about **$0.02**. The 60 s idle tail is one slice at the end of a burst (60 × $0.000525 ≈ **$0.032**), not $0.032 per line.
* Every line paying a cold start (idle 5 s, FlashBoot off): about **$0.024 per line** (~45 s cold-start add-on).
* Cached-model download while scaled down is **not** billed. `download_weights` **is** billed (GPU, ~5–10 min, on the order of a few tenths of a dollar at $1.89/h). Network volume storage is billed even with zero workers.
* A single health + short TTS smoke test on a cold worker is roughly: cold start + load + generate + idle tail. Budget a few times $0.05 and stop if it overruns.

**There is no documented per-endpoint spend cap** you can set to an arbitrary dollar amount. The account-level spend-rate limit (default **$80/hour**, visible with `runpodctl user` or `GET /v2/account/limits`) is a safety ceiling, not a test budget. Practical controls:

1. Agree a test budget with the human (credits already on the account, not auto-pay if they want a hard stop).
2. `workers.min = 0`, `workers.max = 1`.
3. Do not leave a worker warm after the test; scale stays at zero once idle timeout elapses.
4. Prefer a cached model over a billed `download_weights` + volume.
5. **Delete the test endpoint** when the human agrees the test is done (see the next section). Volumes you created only for the test should be deleted too, or they keep accruing storage.

Check balance and the hourly cap (do not paste the email or raw JSON into a public channel):

```bash
runpodctl user
# or: curl -s https://api.runpod.io/v2/account/limits -H "Authorization: Bearer $RUNPOD_API_KEY"
```

## 8. Tear down a test endpoint

Only delete the endpoint ID you created in this session, after listing and confirming the name/ID with the human.

```bash
runpodctl serverless list
runpodctl serverless get "$ENDPOINT_ID"    # confirm name; do not pass --include-template
runpodctl serverless delete "$ENDPOINT_ID"
```

v2 REST: `DELETE https://api.runpod.io/v2/serverless/$ENDPOINT_ID` (204, irreversible; workers stop and jobs cancel). GraphQL docs also say to set `workersMin` and `workersMax` to 0 before `deleteEndpoint`. Prefer `runpodctl` / v2 REST and only delete the agreed ID.

## 9. Troubleshooting

| Symptom | What to check |
|---|---|
| `WEIGHTS_MISSING` | Set Model to `fishaudio/drama-3`, or attach ≥ 80 GB and run `download_weights`. `health` reports path and problems. |
| Endpoint stays without workers | CUDA allow-list must include 13.2 (or use `minCudaVersion` 12.9). Pool must be `ADA_48_PRO`. |
| Job fails mid-load / idle kills the worker | Keep `WARMUP_ON_START=1`, init timeout 600–1800 s, do not use a 5 s idle while the model is still loading. |
| Every line is slow and expensive | Worker went cold. Idle 60 s for batches; FlashBoot if a slot is free. |
| `CUDA_OOM` / VRAM ~44 GB | Split the text; use `MAX_TEXT_LENGTH=600`. Headroom on 48 GB is under 1 GB at 350 characters. `CUDA_OOM` recycles the worker. |
| `SERVER_START_TIMEOUT` | Raise `SERVER_START_TIMEOUT` and the endpoint init timeout; confirm the cached model / volume is complete. |
| `/runsync` times out on the first job | Use `/run` and poll `/status`. A cold start is already ~45 s plus generation. |
| `FLASHBOOT_ENDPOINT_LIMIT_EXCEEDED` | Leave FlashBoot off. The worker works without it (that is how it was measured). |
| `DOWNLOAD_FAILED` / lock file | Wait for the other job, or re-run after 3 h; do not start a second writer on the same volume. |
| CUDA / driver mismatch | Image needs host CUDA ≥ 12.9. A 12.4 host will not run this worker. |

## 10. Unverifiable / do not invent

* Whether the Hub listing is live right now (it is submitted as v0.1.4; moderation can lag). If Deploy is missing, use Path B.
* The opaque Hub `--hub-id` string — look it up with `runpodctl hub search`, do not guess.
* A **cached-model field on `POST /v2/serverless`**. The v2 create schema fetched on 28.11.2026 (`CreateEndpointRequest`, `unevaluatedProperties: false`) had no model-reference property. Use the console Model field or `runpodctl --model-reference` / `serverless update`.
* Whether `runpodctl` can exclude the Blackwell MIG slice at create time (v2 REST `gpu.excludedTypes` and GraphQL `gpuIds` with a `-NVIDIA …` prefix can). If the exact type id is rejected, list types from `GET /v2/catalog/gpus?include=AVAILABILITY&product=SERVERLESS` and use the catalog id. The string in this skill is the one in `.runpod/hub.json`.
* A user-settable per-endpoint dollar spend cap — not found in public docs on 28.11.2026.
* Live Flex pricing after 27.11.2026 — re-check the pricing page.
* FlashBoot latency for this worker — not measured.

Official references: [README.md](../../README.md), [create endpoint (v2)](https://docs.runpod.io/api-reference-v2/serverless/create-a-serverless-endpoint), [runpodctl serverless](https://docs.runpod.io/runpodctl/reference/runpodctl-serverless), [runpodctl template](https://docs.runpod.io/runpodctl/reference/runpodctl-template), [GraphQL manage endpoints](https://docs.runpod.io/sdks/graphql/manage-endpoints), [cached models](https://docs.runpod.io/serverless/endpoints/model-caching), [FACL v1.0](../../LICENSE-FISH-AUDIO).
