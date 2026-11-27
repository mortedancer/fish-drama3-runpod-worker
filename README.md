# Fish Audio Drama 3 — RunPod Serverless worker

Text-to-speech and voice cloning with **Fish Audio Drama 3** (`fishaudio/drama-3`, 35B MoE / 3B active,
FP8 experts, 44.1 kHz, 80+ languages incl. Russian) on RunPod Serverless.

The worker runs the official fish-speech `tools/api_server.py` (image `fishaudio/fish-speech:server-cuda`,
pinned by digest) on `127.0.0.1:8080` inside the worker and exposes a plain **JSON** job API in front of
its **msgpack** `/v1/tts` endpoint.

## Credits / Acknowledgements

**Built with Fish Audio.**

All of the speech technology here is the work of **Fish Audio (39 AI, Inc.)**, the authors of
**Fish Audio Drama 3** and **fish-speech**. This repository is only a thin RunPod wrapper around their
model and inference server. Thank you to the Fish Audio team for releasing them.

| | |
|---|---|
| Model: Fish Audio Drama 3 | [huggingface.co/fishaudio/drama-3](https://huggingface.co/fishaudio/drama-3) |
| Inference server: fish-speech (`tools/api_server.py`, image `fishaudio/fish-speech`) | [github.com/fishaudio/fish-speech](https://github.com/fishaudio/fish-speech) |
| License: Fish Audio Community License v1.0 | [LICENSE](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE) (full copy in [`LICENSE-FISH-AUDIO`](LICENSE-FISH-AUDIO)) |
| Fish Audio | [fish.audio](https://fish.audio) |

These Fish Audio Materials are licensed under the Fish Audio Community License, Version 1.0. Copyright © 39 AI, INC. All Rights Reserved.

What is ours and what is theirs is listed in [`NOTICE`](NOTICE).

> **Status:** v0.1.1 verified live on RunPod Serverless (27.11.2026): L40S and RTX 6000 Ada, cached model
> `fishaudio/drama-3`, image built by GitHub Actions into GHCR. See *Measured on RunPod*.

## Где используется / Used by

* [**LocalPlayTTS**](https://github.com/mortedancer/localplaytts): a tool for voicing plays (scripts → per-character
  lines → audio). Its `runpod_fish` TTS backend sends each line to an endpoint running this worker, clones each
  character's voice from a reference clip plus transcript, maps the script markup to Drama 3 tags, and keeps a
  spend counter with a hard per-job limit. On 27.11.2026 a 6-line scene was voiced through it on L40S for about $0.02.

## Requirements

| What | Value | Why |
|---|---|---|
| GPU | **48 GB Ada**: pool `ADA_48_PRO` (L40/L40S/6000 Ada; exclude the "PRO 6000 MIG 2g.48gb" slice) | the official minimum for Drama 3 FP8. Verified on L40S and RTX 6000 Ada. `AMPERE_48` (A40/A6000) has no native FP8 and is untested |
| CUDA | host driver **≥ 12.9** (allow 12.9, 13.0, 13.1, 13.2) | the base image needs `cuda>=12.9`; on 27.11.2026 RunPod L40S hosts reported only 12.4 and 13.2, so an endpoint restricted to 12.9/13.0 got no worker |
| Weights storage | **network volume ≥ 80 GB**, or a RunPod *cached model* | the checkpoint is ~75.5 GiB (81.1 GB) |
| Container disk | 30 GB | the base image is ~6.1 GB compressed |
| `DEVICE` | `cuda:0` (preset) | otherwise Drama 3 may try to use up to 4 GPUs |

Weights are **never baked into the image**.

## Deploy in 5–10 minutes

1. **Image.** Use the public image `ghcr.io/mortedancer/fish-drama3-runpod-worker:v0.1.1` (built by
   `.github/workflows/ghcr.yml` on every release; a fork builds its own `ghcr.io/<you>/...`), or connect
   this GitHub repo in RunPod → Serverless → *New Endpoint → Import Git Repository* (RunPod builds the
   Dockerfile on each GitHub release), or `docker build` it yourself.
2. **Storage** (pick one):
   * **Network volume** (default): Storage → *New Network Volume*, **≥ 80 GB**, in a data center that has
     A40/A6000 or L40S. Attach it to the endpoint (*Advanced → Network Volumes*). It mounts at
     `/runpod-volume`.
   * **Cached model**: set the endpoint's *Model* field to `fishaudio/drama-3`. RunPod downloads it to
     `/runpod-volume/huggingface-cache/...` while the worker is scaled down (not billed). The worker
     finds it automatically. One cached model per endpoint.
3. **Endpoint settings:** GPU pool `ADA_48_PRO`, allowed CUDA 12.9–13.2, Max workers 1, Active workers 0,
   Idle timeout 5–30 s, Execution timeout ≥ 900 s, Initialization timeout 600–1800 s, FlashBoot on if
   your plan allows it. The `.runpod/hub.json`
   defaults are fine.
4. **First run with a network volume:** fill it once (this takes about 5–10 minutes of GPU time while the
   ~81 GB are copied from Hugging Face):

   ```bash
   curl -s -X POST https://api.runpod.ai/v2/$ENDPOINT_ID/run \
     -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' \
     -d '{"input": {"action": "download_weights"}, "policy": {"executionTimeout": 3600000}}'
   ```

   It is resumable (re-run after an interruption), refuses to start if the volume has < ~83 GB free,
   and uses a lock file so that two workers never write to the same volume at once.
5. **Check:** `{"input": {"action": "health"}}`, then a TTS job (below).

## API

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
    "seed": 42,
    "max_new_tokens": 1024
  }
}
```

| Field | Type | Maps to fish-speech `/v1/tts` |
|---|---|---|
| `text` | string, required, ≤ `MAX_TEXT_LENGTH` | `text` |
| `format` | `wav` (default), `mp3`, `flac`, `opus` | the server always makes `wav`; mp3/flac/opus are encoded with ffmpeg in the worker (the server has no flac) |
| `reference_audio[]` | base64, `data:` URI or http(s) URL (≤ 20 MB, ≥ 0.5 s) | `references[i].audio` (bytes) |
| `reference_text[]` | one transcript per clip, required with `reference_audio` | `references[i].text` |
| `reference_id` | voice saved on this worker's server (`/v1/references/add`), not a fish.audio id | `reference_id` |
| `temperature`, `top_p` | 0.1–1.0; omitted = model default 0.7 / 0.7 | same |
| `top_k` | int ≥ 0 | same |
| `seed` | int; omitted = drawn by the worker and returned as `seed_used` | `seed` |
| `max_new_tokens` | 0–4096; 0 = model cap (600 frames per chunk) | same |
| `single_chunk` | bool: whole text in one pass (Drama 3) | same |
| `normalize` | bool, default true | same |

`chunk_length` is not accepted: Drama 3 ignores it.

Output:

```json
{
  "audio_base64": "...", "format": "wav", "sample_rate": 44100, "duration_sec": 3.412,
  "seed_used": 42, "gen_time_s": 2.91, "vram_peak_gb": 44.2,
  "cold_start": true, "server_load_s": 141.3, "server_wait_s": 120.4,
  "text_chars": 58, "references": 2, "model": "fishaudio/drama-3", "worker_version": "0.1.1"
}
```

`vram_peak_gb` is sampled with nvidia-smi during generation (null without it). `cold_start`/`server_load_s`
are set on the first job after the model was loaded.

### Other actions

* `{"action": "health"}`: weights (path, source `volume`/`hf_cache`, problems), server state and load
  time, GPU, limits. It never starts a download.
* `{"action": "download_weights", "force": false}`: see *Deploy*, step 4.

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

## Environment

See `.env.example`. The main ones are `WEIGHTS_DIR`, `HF_MODEL_ID`, `HF_REVISION`, `DEVICE`,
`MAX_TEXT_LENGTH`, `SERVER_START_TIMEOUT`, `GENERATION_TIMEOUT`, `WARMUP_ON_START`, and
`FISH_SERVER_EXTRA_ARGS` (e.g. `--reference-sampling`).

## License: read before deploying

> **Template only; weights are downloaded by you from HF under the
> [Fish Audio Community License v1.0](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE). Built with Fish Audio. You become the licensee;
> exposing your endpoint to third parties for their own speech generation is a Hosted Service and needs
> a separate license from Fish Audio (business@fish.audio). Voice cloning only with the speaker's
> consent (§IV(b)).**

* This repository (and its RunPod Hub listing) is a **template**: code and a Dockerfile, no weights and
  no hosted service. Each person deploys it privately on their own RunPod account and downloads the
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
  from other RunPod workers (sdancer/fish-audio-s2-pro publishes no source or license).

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q        # fake msgpack api_server on 127.0.0.1:5010, fake nvidia-smi
hadolint Dockerfile                  # static check (no docker needed)
```

`tests/fake_fish_server.py` takes the same flags as `tools/api_server.py`, decodes msgpack, and can
simulate OOM, crashes, slow generation, load failures and server-side length limits.

## Measured on RunPod (27.11.2026, worker v0.1.1, cached model)

| | value |
|---|---|
| Cold start (queue → first job starts, cold worker) | 43.7 s; RunPod cold-start metric 42–46 s |
| Drama 3 load inside the worker (`server_load_s`) | 36.1 s |
| RTF on L40S (gen time / audio length) | 0.52 on a 27 s line (350 chars), 0.56–0.77 on 3–4 s lines |
| VRAM | 42.1 GB resident after load (of 44.99 GB visible on L40S); peak 44.3 GB on 350 chars |
| Billing of a cold job | ≈ cold start (~46 s) + Σ executionTime + idle timeout |
| Checked | wav / mp3 / flac, clone with reference + transcript, `TEXT_TOO_LONG`, `tts_short_ru`; ASR (faster-whisper) reads the text verbatim, tags are not voiced |

## Limitations

* VRAM headroom on 48 GB cards is under 1 GB at 350 characters. Very long texts may hit `CUDA_OOM`;
  split long passages into several jobs (`MAX_TEXT_LENGTH=600` preset for dialogue).
* A40/A6000 (Ampere, no native FP8) is untested.
* `vram_peak_gb` is device-wide (nvidia-smi), not per process.
* The exact error text of a real OOM is taken from the server log (fish-speech returns a generic 500).
  The markers are `CUDA out of memory` / `OutOfMemoryError`.
* Hub tests (`.runpod/tests.json`) contain only `health`: the Hub test environment has no cached model or
  volume, so a TTS test there would fail with `WEIGHTS_MISSING`. The TTS path (`tts_short_ru` and the
  cases in *Measured on RunPod*) was checked live on an endpoint with the cached model.
