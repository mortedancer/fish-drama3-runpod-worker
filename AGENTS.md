# Agent notes

This repository is a **Runpod Serverless template** for Fish Audio Drama 3 (`fishaudio/drama-3`). It is not a hosted service. Weights are not in the image or in this repo.

- **Deploy, smoke-test, or tear down an endpoint:** read and follow [skills/deploy-runpod/SKILL.md](skills/deploy-runpod/SKILL.md). Confirm with the human before any spend. Never print `RUNPOD_API_KEY` or `HF_TOKEN`. Never create, update, or delete an endpoint you were not asked to deploy — including endpoints for other projects (MFlow / Mary Studio, a production LocalPlayTTS endpoint, or anything already running in the account).
- **Dry-run first:** `python3 scripts/deploy_endpoint.py` prints a create-endpoint plan and does not call Runpod. Do not pass `--apply` until the human has confirmed spend.
- **Local tests (no GPU, no paid calls, no Drama 3 download):** see README *Development / local tests* (`pytest` with a fake msgpack `api_server`).
- **License:** template only; deployers download weights under the [Fish Audio Community License v1.0](LICENSE-FISH-AUDIO) and become the licensee. Do not expose a public TTS API for third parties' own text or voice samples without a Fish Audio Hosted Service license. Voice cloning only with the speaker's consent. See [README.md](README.md) and [NOTICE](NOTICE).
