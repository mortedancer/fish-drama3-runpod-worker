# Fish Audio Drama 3 — Runpod Serverless worker

Text-to-speech and voice cloning with **Fish Audio Drama 3** (`fishaudio/drama-3`, 35B MoE / 3B active,
FP8 experts, 44.1 kHz, 80+ languages including Russian) on [Runpod](https://www.runpod.io) Serverless.

The worker runs the official fish-speech `tools/api_server.py` (image `fishaudio/fish-speech:server-cuda`,
pinned by digest) on `127.0.0.1:8080` inside the worker and exposes a plain **JSON** job API in front of
its **msgpack** `/v1/tts` endpoint. Call it with Runpod `/run` or `/runsync`.

A Russian translation is in [README.ru.md](README.ru.md).

[![Runpod](https://api.runpod.io/badge/mortedancer/fish-drama3-runpod-worker)](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker)

[Hub listing](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker) ·
[Releases](https://github.com/mortedancer/fish-drama3-runpod-worker/releases)

## Credits / Acknowledgements

**Built with Fish Audio.**

All of the speech technology here is the work of **Fish Audio (39 AI, Inc.)**, the authors of
**Fish Audio Drama 3** and **fish-speech**. This repository is only a thin Runpod wrapper around their
model and inference server. Thank you to the Fish Audio team for releasing them.

| | |
|---|---|
| Model: Fish Audio Drama 3 | [huggingface.co/fishaudio/drama-3](https://huggingface.co/fishaudio/drama-3) |
| Inference server: fish-speech (`tools/api_server.py`, image `fishaudio/fish-speech`) | [github.com/fishaudio/fish-speech](https://github.com/fishaudio/fish-speech) |
| License: Fish Audio Community License v1.0 | [LICENSE](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE) (full copy in [`LICENSE-FISH-AUDIO`](LICENSE-FISH-AUDIO)) |
| Fish Audio | [fish.audio](https://fish.audio) |

These Fish Audio Materials are licensed under the Fish Audio Community License, Version 1.0. Copyright © 39 AI, INC. All Rights Reserved.

What is ours and what is theirs is listed in [`NOTICE`](NOTICE).

> **Status:** worker code first verified live on Runpod Serverless as v0.1.1 (27.11.2026) on L40S and
> RTX 6000 Ada, with the cached model `fishaudio/drama-3` and an image built by GitHub Actions into
> GHCR. This release is **v0.1.5** (Hub README badge, more resilient Hub tests, `worker_version`). See
> *Measured on our endpoint*.

## Features

* Expressive multilingual TTS, including Russian, with Drama 3 directions and tags (`[устало]`, `<emphasis>`, …).
* Voice cloning from one or more reference clips **plus their transcripts** (base64, `data:` URI, or http(s) URL).
* JSON in, JSON out: WAV / MP3 / FLAC / Opus as `audio_base64` (not a file URL).
* `health` and one-shot `download_weights` jobs, so you can fill a network volume without baking weights into the image.
* Warm-up during worker initialization, so a short idle timeout cannot kill the worker mid-load.


## Sample audio

Listen first: these four clips were generated on our own endpoint (L40S, cached model `fishaudio/drama-3`, worker v0.1.1, 27.11.2026) with the **model's default voice** — no reference audio and no cloned voice of a real person. The lines are short originals written for this worker's smoke test.

Under the Fish Audio Community License v1.0, model output is **not** a Derivative Work (§V), and as between us and Fish Audio we own these outputs to the extent permitted by law (§IV(c)(iii)). §IV(b) still forbids imitating an identifiable person without consent; these samples do not do that.

| Clip | Language | Voice source | Text |
|---|---|---|---|
| [01_ru_warm.mp3](samples/01_ru_warm.mp3) | Russian | Model default (no reference) | `[спокойно, тепло] Привет! Это проверка голоса Drama 3.` |
| [02_ru_joyful.mp3](samples/02_ru_joyful.mp3) | Russian | Model default (no reference) | `[радостно] Ура! Мы наконец-то закончили репетицию.` |
| [03_ru_tired.mp3](samples/03_ru_tired.mp3) | Russian | Model default (no reference) | `[устало] Ладно, давай ещё раз с самого начала.` |
| [04_ru_thoughtful.mp3](samples/04_ru_thoughtful.mp3) | Russian | Model default (no reference) | `[задумчиво] Знаешь, я долго думала, стоит ли тебе это говорить. Мы столько лет работали вместе, и я всегда считала тебя самым честным человеком в театре. Но вчера вечером, когда все уже разошлись, я случайно увидела, как ты выходил из кабинета директора с той самой папкой. [тихо] Объясни мне, пожалуйста. Я хочу услышать это от тебя, а не от других.` |

Sources and license notes: [samples/README.md](samples/README.md).

## Used by

* [**LocalPlayTTS**](https://github.com/mortedancer/localplaytts): a tool for voicing plays (scripts → per-character
  lines → audio). Its `runpod_fish` TTS backend sends each line to an endpoint running this worker, clones each
  character's voice from a reference clip plus transcript, maps the script markup to Drama 3 tags, and keeps a
  spend counter with a hard per-job limit. On 27.11.2026 a 6-line scene was voiced through it on L40S for about $0.02.

## Requirements and GPU recommendations

| What | Value | Why |
|---|---|---|
| **Minimum VRAM** | **48 GB Ada** | official minimum for Drama 3 FP8 |
| **GPU pool (Hub default)** | `ADA_48_PRO`, excluding the `NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 2g.48gb` slice | 48 GB Ada cards: L40, L40S, RTX 6000 Ada |
| **Tested** | L40S and RTX 6000 Ada, 27.11.2026 | live Serverless jobs with the cached model |
| **Recommended** | L40S or RTX 6000 Ada (same pool) | what we actually ran |
| **Not recommended / untested** | `AMPERE_48` (A40 / A6000) | no native FP8; not tested here |
| **CUDA** | host driver **≥ 12.9** (allow 12.9, 13.0, 13.1, 13.2) | the base image needs `cuda>=12.9`. On 27.11.2026 Runpod L40S hosts reported only 12.4 and 13.2, so an endpoint restricted to 12.9/13.0 got no worker |
| **Weights storage** | **network volume ≥ 80 GB**, or a Runpod *cached model* | the checkpoint is ~75.5 GiB (81.1 GB) |
| **Container disk** | 30 GB (Hub default) | the base image is ~6.1 GB compressed |
| **`DEVICE`** | `cuda:0` (preset) | otherwise Drama 3 may try to use up to 4 GPUs |

Weights are **never baked into the image**.

## Quick start: deploy from the Runpod Hub

The Hub listing is [mortedancer/fish-drama3-runpod-worker](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker).
The Hub reads `.runpod/hub.json`, `.runpod/tests.json` and this README from a **GitHub release** (not from an arbitrary commit), usually within about 30–60 minutes of a new tag.

1. Open the listing and click **Deploy → Create Endpoint**. The Hub fills GPU pool `ADA_48_PRO`, container disk 30 GB, CUDA 12.9–13.2, and the environment presets.
2. **Storage** (pick one, required — the image has no weights):
   * **Cached model (recommended):** set the endpoint's *Model* field to `fishaudio/drama-3`. Runpod downloads it to `/runpod-volume/huggingface-cache/...` while the worker is scaled down (not billed). The worker finds it automatically. One cached model per endpoint.
   * **Network volume:** Storage → *New Network Volume*, **≥ 80 GB**, in a data center that has L40S / 6000 Ada. Attach it (*Advanced → Network Volumes*). It mounts at `/runpod-volume`. Then run `download_weights` once (step 5).
3. Choose a preset if you want: *Network volume (default)* (`MAX_TEXT_LENGTH=3000`) or *Short lines (dialogue)* (`MAX_TEXT_LENGTH=600`).
4. Endpoint settings we recommend (and used on our own endpoint, except FlashBoot — see *Cold start and FlashBoot*):
   * Max workers 1, Active workers 0 (scale to zero)
   * Idle timeout **60 s** if you send several lines in a row; 5 s is cheaper in the tail but causes a cold start on every pause
   * Execution timeout ≥ 900 s, Initialization timeout 600–1800 s
   * FlashBoot **on** if your plan still has a free FlashBoot slot
5. If you use a network volume, fill it once (about 5–10 minutes of GPU time while ~81 GB are copied from Hugging Face):

   ```bash
   curl -s -X POST https://api.runpod.ai/v2/$ENDPOINT_ID/run \
     -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' \
     -d '{"input": {"action": "download_weights"}, "policy": {"executionTimeout": 3600000}}'
   ```

   It is resumable (re-run after an interruption), refuses to start if the volume has < ~83 GB free,
   and uses a lock file so that two workers never write to the same volume at once.
   Skip this job if you set the cached model — the worker will find it on its own.
6. Check with `{"input": {"action": "health"}}`, then a TTS job (below).

### Deploy without the Hub

Use the public image `ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.5` (built by
`.github/workflows/ghcr.yml` on every release; a fork builds its own `ghcr.io/<you>/...`), or connect
this GitHub repo in Runpod → Serverless → *New Endpoint → Import Git Repository* (Runpod builds the
Dockerfile on each GitHub release), or `docker build` it yourself. Then apply the same storage and
endpoint settings as above. The `.runpod/hub.json` defaults are a good starting point.

### Agent-executable deploy skill

If you are an agent, or a human handing this repo to one, follow [`skills/deploy-runpod/SKILL.md`](skills/deploy-runpod/SKILL.md). It has concrete Hub and image-based steps, smoke tests, cost guardrails, and safety rules (no secret printing, no unrelated endpoints, confirm before spending). A dry-run helper is [`scripts/deploy_endpoint.py`](scripts/deploy_endpoint.py). Repo conventions for agents are in [`AGENTS.md`](AGENTS.md).

## API

Send JSON to the endpoint's `/run` (async) or `/runsync` (wait for the result). The job body is
`{"input": { ... }}`. The default action is TTS.

For the first job on a cold worker (~44–46 s plus generation, longer if the model is still loading),
prefer **`/run` and poll `/status`**. A short-lived `/runsync` HTTP call can give up before the worker
is ready.

### TTS job (default action)

```json
{
  "input": {
    "text": "[устало, тихо] Я больше не могу так... [вздох] <emphasis>Совсем</emphasis>.",
    "format": "wav",
    "reference_audio": ["<base64 wav/mp3/flac>", "https://example.org/voice2.wav"],
    "reference_text": ["Transcript of clip 1.", "Transcript of clip 2."],
    "temperature": 0.7,
    "top_p": 0.7,
    "top_k": 0,
    "seed": 42,
    "max_new_tokens": 1024,
    "single_chunk": false,
    "normalize": true
  }
}
```

| Field | Type | Maps to fish-speech `/v1/tts` |
|---|---|---|
| `text` | string, required, ≤ `MAX_TEXT_LENGTH` | `text` |
| `format` | `wav` (default), `mp3`, `flac`, `opus` | the server always makes `wav`; mp3/flac/opus are encoded with ffmpeg in the worker (the server has no flac) |
| `reference_audio[]` | base64, `data:` URI or http(s) URL (≤ 20 MB, ≥ 0.5 s); at most 8 clips | `references[i].audio` (bytes) |
| `reference_text[]` | one transcript per clip, required with `reference_audio` | `references[i].text` |
| `reference_id` | voice saved on this worker's server (`/v1/references/add`), not a fish.audio id | `reference_id` |
| `temperature`, `top_p` | 0.1–1.0; omitted = model default 0.7 / 0.7 | same |
| `top_k` | int ≥ 0 | same |
| `seed` | int 0…2³¹−1; omitted = drawn by the worker and returned as `seed_used` | `seed` |
| `max_new_tokens` | 0–4096; 0 = model cap (600 frames per chunk) | same |
| `single_chunk` | bool: whole text in one pass (Drama 3) | same |
| `normalize` | bool, default true | same |
| `action` | omitted or `"tts"`; or `"health"` / `"download_weights"` | — |

`chunk_length` is not accepted: Drama 3 ignores it. Give either `reference_audio`/`reference_text` or `reference_id`, not both.

### Output

A successful TTS job returns JSON. Audio is always **`audio_base64`** — the worker does not upload a file or return an audio URL.

```json
{
  "audio_base64": "...", "format": "wav", "sample_rate": 44100, "duration_sec": 3.412,
  "seed_used": 42, "gen_time_s": 2.91, "vram_peak_gb": 44.2,
  "cold_start": true, "server_load_s": 141.3, "server_wait_s": 120.4,
  "text_chars": 58, "references": 2, "model": "fishaudio/drama-3", "worker_version": "0.1.5"
}
```

`vram_peak_gb` is sampled with nvidia-smi during generation (null without it). `cold_start` / `server_load_s`
are set on the first job after the model was loaded.

### curl: health, /run, /runsync

```bash
# Health (does not start a download)
curl -s -X POST https://api.runpod.ai/v2/$ENDPOINT_ID/runsync \
  -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' \
  -d '{"input": {"action": "health"}}'

# Async TTS, then poll
JOB=$(curl -s -X POST https://api.runpod.ai/v2/$ENDPOINT_ID/run \
  -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' \
  -d '{"input": {"text": "Привет, это проверка Drama 3.", "format": "wav"}}')
echo "$JOB"   # {"id": "...", "status": "IN_QUEUE", ...}
JOB_ID=$(printf '%s' "$JOB" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -s https://api.runpod.ai/v2/$ENDPOINT_ID/status/$JOB_ID \
  -H "Authorization: Bearer $RUNPOD_API_KEY"

# Voice clone (reference clip + transcript). Wait with /runsync only if the worker is already warm.
curl -s -X POST https://api.runpod.ai/v2/$ENDPOINT_ID/run \
  -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' \
  -d "{\"input\": {
        \"text\": \"[тихо] Добрый вечер.\",
        \"format\": \"wav\",
        \"reference_audio\": [\"$(base64 -w0 voice.wav)\"],
        \"reference_text\": [\"The exact words spoken in voice.wav.\"]
      }}"
```

A completed job has `status: COMPLETED` and the TTS JSON under `output`. On failure, `output` contains
`error` and `error_code` (see *Errors*).

### Python

```python
import base64, os, time, requests

ENDPOINT = os.environ["ENDPOINT_ID"]
KEY = os.environ["RUNPOD_API_KEY"]
BASE = f"https://api.runpod.ai/v2/{ENDPOINT}"
HEADERS = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}

def run(input_obj, poll_s=2.0):
    started = requests.post(f"{BASE}/run", headers=HEADERS, json={"input": input_obj}, timeout=60)
    started.raise_for_status()
    job_id = started.json()["id"]
    while True:
        st = requests.get(f"{BASE}/status/{job_id}", headers=HEADERS, timeout=60)
        st.raise_for_status()
        body = st.json()
        if body.get("status") in ("COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"):
            return body
        time.sleep(poll_s)

# Optional: clone a voice from a local clip plus its transcript
with open("voice.wav", "rb") as fh:
    ref = base64.b64encode(fh.read()).decode("ascii")

result = run({
    "text": "[устало, тихо] Я больше не могу так... [вздох] <emphasis>Совсем</emphasis>.",
    "format": "wav",
    "reference_audio": [ref],
    "reference_text": ["The exact words spoken in voice.wav."],
})
output = result["output"]
if "error" in output:
    raise SystemExit(output)
audio = base64.b64decode(output["audio_base64"])
with open(f"out.{output['format']}", "wb") as fh:
    fh.write(audio)
print(output["duration_sec"], "s written; seed_used=", output["seed_used"])
```

Set `ENDPOINT_ID` and `RUNPOD_API_KEY` in your shell only; they are not used by the worker itself.

### Voice / reference audio

Drama 3 clones a voice from **audio + transcript**, not from audio alone.

* `reference_audio[i]` is a WAV/MP3/FLAC (or similar) clip: raw base64, a `data:` URI, or an `http(s)` URL (≤ 20 MB, ≥ 0.5 s).
* `reference_text[i]` must be the words spoken in that clip, same count as the clips (max 8).
* Do not send `reference_id` together with clips. `reference_id` is a voice previously saved on *this* worker's api_server, not a public fish.audio voice id.
* For several speakers in one text, use `<|speaker:0|>` … `<|speaker:15|>` with one reference clip per speaker.

### Other actions

* `{"action": "health"}`: weights (path, source `volume`/`hf_cache`, problems), server state and load
  time, GPU, limits. It never starts a download.
* `{"action": "download_weights", "force": false}`: see *Quick start*, step 5.

### Errors

A failed job has `error` = `"CODE: readable text"` and `error_code` in its output:

| Code | When |
|---|---|
| `INVALID_INPUT` | missing text, bad ranges, unknown action, the server rejected a field |
| `TEXT_TOO_LONG` | `text` longer than `MAX_TEXT_LENGTH` (`error_details.length/max`) |
| `BAD_REFERENCE` | not base64/URL, not audio, broken WAV, < 0.5 s, > 20 MB, missing transcript, count mismatch |
| `UNSUPPORTED_FORMAT` | format not in wav/mp3/flac/opus, or ffmpeg missing |
| `WEIGHTS_MISSING` | no volume / incomplete checkpoint (the text says how to fix it) |
| `CUDA_OOM` | out of GPU memory while loading or generating (the worker is recycled) |
| `SERVER_FAILED`, `SERVER_START_TIMEOUT` | api_server died / did not come up (the worker is recycled) |
| `GENERATION_FAILED` | other server errors, `GENERATION_TIMEOUT` |
| `DOWNLOAD_FAILED` | no volume, < ~83 GB free, concurrent download, network error |

## Drama 3 text syntax (from docs.fish.audio)

* Directions in square brackets before the words, in any language: `[устало, тихо] Я больше не могу.`
* Sounds and pauses where they happen: `[вздох]`, `[short pause]`, `[small laugh]`.
* Paired tags around specific words: `<whisper>`, `<emphasis>`, `<soft>`, `<fast>`, `<slow>`,
  `<stress>`, `<forceful>` (closed with the same tag, no nesting).
* Speakers: `<|speaker:0|>` … `<|speaker:15|>` (one reference clip per speaker).

## Environment variables

See `.env.example`. Set these on the endpoint (the Hub form exposes the main ones). Never put API keys in the worker image or in this repository — `RUNPOD_API_KEY` is only for *your* client scripts.

| Variable | Default | Role |
|---|---|---|
| `DEVICE` | `cuda:0` (fixed in Hub) | single-GPU device string |
| `HF_MODEL_ID` | `fishaudio/drama-3` (fixed in Hub) | Hugging Face repo to download / name in job output |
| `WEIGHTS_DIR` | `/runpod-volume/checkpoints/drama-3` | checkpoint on the network volume; ignored when a cached model is found |
| `HF_REVISION` | empty = `main` | optional commit pin for `download_weights` |
| `MAX_TEXT_LENGTH` | `3000` (`600` in the dialogue preset) | characters per job; `0` = no limit |
| `SERVER_START_TIMEOUT` | `1200` | seconds to wait for api_server to load the model |
| `GENERATION_TIMEOUT` | `600` | seconds allowed for one TTS generate |
| `WARMUP_ON_START` | `1` | load Drama 3 during worker init |
| `FISH_API_LISTEN` | `127.0.0.1:8080` | where the worker starts api_server |
| `FISH_SERVER_EXTRA_ARGS` | empty | extra flags for `tools/api_server.py`, e.g. `--reference-sampling` |
| `FISH_HALF` | `0` | `1` = float16 instead of bfloat16 (Drama 3 already switches on GPUs older than SM80) |
| `DECODER_CHECKPOINT_PATH` | empty | only if `codec.pth` lives outside the Drama 3 checkpoint |
| `MAX_REFERENCE_BYTES` | `20971520` (20 MB) | cap for each reference clip |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `HF_TOKEN` | empty | not required (`fishaudio/drama-3` is public); only raises Hugging Face rate limits |

## Cold start and FlashBoot

Measured on our endpoint with the cached model, worker v0.1.1, L40S (27.11.2026):

* Queue → first job starts on a cold worker: **43.7 s** (Runpod cold-start metric 42–46 s).
* Drama 3 load inside the worker (`server_load_s`): **36.1 s**.
* Billing of a cold job is roughly: cold start + Σ execution time + idle timeout, at the public Flex rate for the 48 GB Ada pool (**$1.89/h = $0.000525/s**, checked on [runpod.io/pricing](https://www.runpod.io/pricing) on 27.11.2026). Downloading a cached model while the worker is scaled down is not billed.

**FlashBoot** (a Runpod endpoint setting) is meant to shorten *repeat* cold starts. Turn it on if your plan allows it. On our own endpoint we had to leave it **OFF**: the account already used its FlashBoot endpoint slots (a plan limit of 3; a fourth enablement returned `FLASHBOOT_ENDPOINT_LIMIT_EXCEEDED`). We have **not** measured this worker with FlashBoot on. New endpoints often have FlashBoot enabled by default.

`WARMUP_ON_START=1` (the default) loads the model during initialization so a short idle timeout cannot stop the worker halfway through a load. That behaviour was observed on Runpod on 27.11.2026 before this warm-up was made blocking.

## Cost (measured on our endpoint)

These figures are from our L40S (`ADA_48_PRO`) endpoint, FlashBoot **off**, not a published benchmark.

* **About $0.002 per line** when the worker stays warm. With **idle timeout 60 s**, a batch of lines that kept the worker up measured **≈ $0.0021–0.0022 per line** (job `4a6fe56b` on 28.11.2026: ledger $0.1071 over 50 requests ≈ $0.0021/line; an earlier 94-line batch was ≈ $0.21 ≈ $0.0022/line). A 6-line scene on 27.11.2026 cost about **$0.02**.
* **About $0.024 per line** when every line pays a cold start. With idle timeout **5 s** and FlashBoot off, scene 2 was 39 requests / 1792.9 GPU-s → about 46 GPU-s and **$0.024 per line** (27.11.2026). Most of that is the ~45 s cold-start add-on, not the 9–12 s of synthesis.

If you send many lines, keep idle timeout around 60 s (or send them as a batch so the worker does not scale to zero between lines). The 60-second idle tail itself is one slice of GPU time at the end of the burst (60 × $0.000525 ≈ **$0.032**), not $0.032 on every line.

## Limitations

* VRAM headroom on 48 GB cards is under 1 GB at 350 characters. Very long texts may hit `CUDA_OOM`;
  split long passages into several jobs (`MAX_TEXT_LENGTH=600` preset for dialogue).
* A40/A6000 (Ampere, no native FP8) is untested.
* `vram_peak_gb` is device-wide (nvidia-smi), not per process.
* The exact error text of a real OOM is taken from the server log (fish-speech returns a generic 500).
  The markers are `CUDA out of memory` / `OutOfMemoryError`.
* Hub tests (`.runpod/tests.json`) contain only `health`: the Hub test environment has no cached model or
  volume, so a TTS test there would fail with `WEIGHTS_MISSING`. The TTS path (`tts_short_ru` and the
  cases in *Measured on our endpoint*) was checked live on an endpoint with the cached model.
* Output is `audio_base64` only; there is no audio URL or object-storage upload.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `WEIGHTS_MISSING` | Set the endpoint *Model* to `fishaudio/drama-3`, or attach a ≥ 80 GB volume and run `download_weights`. `health` reports the path and the problem. |
| Endpoint stays without workers | Allow CUDA **12.9–13.2**. A 12.9/13.0-only filter missed every L40S host we saw on 27.11.2026. Confirm the GPU pool is `ADA_48_PRO`. |
| Job fails mid-load / idle kills the worker | Leave `WARMUP_ON_START` on, set initialization timeout to 600–1800 s, and do not use a 5 s idle timeout while the model is still loading. |
| Every line is slow and expensive | The worker went cold. Raise idle timeout (we use 60 s for batches) and turn on FlashBoot if a slot is free. See *Cost*. |
| `CUDA_OOM` / VRAM ~44 GB | Split the text; use the *Short lines (dialogue)* preset. Headroom on 48 GB is under 1 GB at 350 characters. |
| `TEXT_TOO_LONG` | Shorten `text` or raise `MAX_TEXT_LENGTH` (or set 0). |
| `BAD_REFERENCE` | Send a transcript per clip, keep each clip ≥ 0.5 s and ≤ 20 MB, and use base64, a `data:` URI, or http(s). |
| `SERVER_START_TIMEOUT` | Increase `SERVER_START_TIMEOUT` and the endpoint initialization timeout; confirm the cached model / volume is complete. |
| `/runsync` times out on the first job | Use `/run` and poll `/status`. A cold start is already ~45 s plus generation. |

## License: read before deploying

> **Template only; weights are downloaded by you from HF under the
> [Fish Audio Community License v1.0](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE). Built with Fish Audio. You become the licensee;
> exposing your endpoint to third parties for their own speech generation is a Hosted Service and needs
> a separate license from Fish Audio (business@fish.audio). Voice cloning only with the speaker's
> consent (§IV(b)).**

* This repository (and its Runpod Hub listing) is a **template**: code and a Dockerfile, no weights and
  no hosted service. Each person deploys it privately on their own Runpod account and downloads the
  weights from Hugging Face themselves; per §III(c) publishing the template is not a Hosted Service.
* The base image and the model are **Fish Audio Materials** under the **Fish Audio Community License
  v1.0** (`LICENSE-FISH-AUDIO`, attribution in `NOTICE`).
* Free for research and non-commercial use, and for commercial use while you **and your affiliates**
  have < USD 500 000 annual revenue.
* **Hosted Service (§III(c)):** letting third parties submit **their own** text or voice samples to your
  endpoint for speech generation (a public API, SDK, website or feature whose main purpose is TTS /
  voiceover / cloning) needs a separate license from Fish Audio (business@fish.audio). Making your own
  content (dubbing, game characters, an assistant voice) and studio work where you run every
  generation and deliver only the audio are **not** a Hosted Service.
* **Voice cloning only with the speaker's consent (§IV(b)).**
* The worker code (`handler.py`, `src/`) was written from scratch for this project. No code was taken
  from other Runpod workers (sdancer/fish-audio-s2-pro publishes no source or license).

## Development / local tests

The unit tests do **not** download Drama 3 and do **not** need a GPU. They start a fake msgpack
`api_server` and a fake `nvidia-smi`.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q        # fake msgpack api_server on 127.0.0.1:5010, fake nvidia-smi
hadolint Dockerfile                  # static check (no docker needed)
```

`tests/fake_fish_server.py` takes the same flags as `tools/api_server.py`, decodes msgpack, and can
simulate OOM, crashes, slow generation, load failures and server-side length limits.

## Measured on our endpoint (27–28.11.2026, worker v0.1.1, cached model)

| | value |
|---|---|
| Cold start (queue → first job starts, cold worker) | 43.7 s; Runpod cold-start metric 42–46 s |
| Drama 3 load inside the worker (`server_load_s`) | 36.1 s |
| RTF on L40S (gen time / audio length) | 0.52 on a 27 s line (350 chars), 0.56–0.77 on 3–4 s lines |
| VRAM | 42.1 GB resident after load (of 44.99 GB visible on L40S); peak 44.3 GB on 350 chars |
| Billing of a cold job | ≈ cold start (~46 s) + Σ executionTime + idle timeout |
| Warm lines with idle 60 s | ≈ $0.002/line (see *Cost*) |
| Checked | wav / mp3 / flac, clone with reference + transcript, `TEXT_TOO_LONG`, `tts_short_ru`; ASR (faster-whisper) reads the text verbatim, tags are not voiced |
