# Fish Audio Drama 3 — серверный воркер Runpod Serverless

Синтез речи и клонирование голоса моделью **Fish Audio Drama 3** (`fishaudio/drama-3`, 35B MoE / 3B
активных, эксперты FP8, 44.1 кГц, 80+ языков, включая русский) на [Runpod](https://www.runpod.io)
Serverless.

Воркер запускает официальный fish-speech `tools/api_server.py` (образ `fishaudio/fish-speech:server-cuda`,
зафиксирован по digest) на `127.0.0.1:8080` внутри контейнера и ставит перед его **msgpack**-эндпоинтом
`/v1/tts` обычный **JSON**-API. Вызывать его нужно через `/run` или `/runsync` Runpod.

Английский текст (основной): [README.md](README.md).

[![Runpod](https://api.runpod.io/badge/mortedancer/fish-drama3-runpod-worker)](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker)

[Карточка в Hub](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker) ·
[Релизы](https://github.com/mortedancer/fish-drama3-runpod-worker/releases)

## Благодарности

**Built with Fish Audio.**

Вся речевая технология здесь — работа **Fish Audio (39 AI, Inc.)**, авторов **Fish Audio Drama 3** и
**fish-speech**. Этот репозиторий — тонкая обёртка Runpod вокруг их модели и сервера инференса.
Спасибо команде Fish Audio за публикацию.

| | |
|---|---|
| Модель: Fish Audio Drama 3 | [huggingface.co/fishaudio/drama-3](https://huggingface.co/fishaudio/drama-3) |
| Сервер инференса: fish-speech (`tools/api_server.py`, образ `fishaudio/fish-speech`) | [github.com/fishaudio/fish-speech](https://github.com/fishaudio/fish-speech) |
| Лицензия: Fish Audio Community License v1.0 | [LICENSE](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE) (полная копия в [`LICENSE-FISH-AUDIO`](LICENSE-FISH-AUDIO)) |
| Fish Audio | [fish.audio](https://fish.audio) |

These Fish Audio Materials are licensed under the Fish Audio Community License, Version 1.0. Copyright © 39 AI, INC. All Rights Reserved.

Что наше и что ихнее, перечислено в [`NOTICE`](NOTICE).

> **Статус:** код воркера впервые проверен вживую на Runpod Serverless как v0.1.1 (27.11.2026) на L40S
> и RTX 6000 Ada, с кэшированной моделью `fishaudio/drama-3` и образом, собранным GitHub Actions в
> GHCR. Этот релиз — **v0.1.5** (бейдж Hub в README, более устойчивые тесты Hub, `worker_version`). См.
> *Измерения на нашем эндпоинте*.

## Возможности

* Выразительный многоязычный TTS, включая русский, с ремарками и тегами Drama 3 (`[устало]`, `<emphasis>` и т. д.).
* Клонирование голоса по одному или нескольким референс-клипам **вместе с расшифровкой** (base64, `data:` URI или http(s) URL).
* На вход и на выход — JSON: WAV / MP3 / FLAC / Opus как `audio_base64` (не ссылка на файл).
* Задания `health` и одноразовое `download_weights`, чтобы заполнить network volume, не зашивая веса в образ.
* Прогрев модели при старте воркера, чтобы короткий idle timeout не убивал загрузку на середине.


## Примеры звука

Сначала послушайте: четыре клипа с нашего эндпоинта (L40S, кэшированная модель `fishaudio/drama-3`, воркер v0.1.1, 27.11.2026). Голос **по умолчанию у модели**: без референса и без клона голоса реального человека. Реплики — короткие оригинальные фразы, написанные для смоука этого воркера.

По Fish Audio Community License v1.0 выход модели **не** является Derivative Work (§V), и в отношениях с Fish Audio эти записи принадлежат нам в пределах закона (§IV(c)(iii)). §IV(b) по-прежнему запрещает изображать голос конкретного человека без согласия; в этих клипах референса нет.

| Клип | Язык | Источник голоса | Текст |
|---|---|---|---|
| [01_ru_warm.mp3](samples/01_ru_warm.mp3) | русский | Голос модели по умолчанию (без референса) | `[спокойно, тепло] Привет! Это проверка голоса Drama 3.` |
| [02_ru_joyful.mp3](samples/02_ru_joyful.mp3) | русский | Голос модели по умолчанию (без референса) | `[радостно] Ура! Мы наконец-то закончили репетицию.` |
| [03_ru_tired.mp3](samples/03_ru_tired.mp3) | русский | Голос модели по умолчанию (без референса) | `[устало] Ладно, давай ещё раз с самого начала.` |
| [04_ru_thoughtful.mp3](samples/04_ru_thoughtful.mp3) | русский | Голос модели по умолчанию (без референса) | `[задумчиво] Знаешь, я долго думала, стоит ли тебе это говорить. Мы столько лет работали вместе, и я всегда считала тебя самым честным человеком в театре. Но вчера вечером, когда все уже разошлись, я случайно увидела, как ты выходил из кабинета директора с той самой папкой. [тихо] Объясни мне, пожалуйста. Я хочу услышать это от тебя, а не от других.` |

Источники и лицензия: [samples/README.md](samples/README.md).

## Кто использует

* [**LocalPlayTTS**](https://github.com/mortedancer/localplaytts): инструмент озвучки пьес (текст → реплики персонажей → звук). Бэкенд `runpod_fish` отправляет каждую реплику на эндпоинт с этим воркером, клонирует голос персонажа по клипу и транскрипту, переводит разметку сценария в теги Drama 3 и ведёт счётчик расходов с жёстким лимитом на задание. 27.11.2026 сцена из 6 реплик была озвучена через него на L40S примерно за $0.02.

## Требования и рекомендации по машинам

| Что | Значение | Зачем |
|---|---|---|
| **Минимум VRAM** | **48 ГБ Ada** | официальный минимум для Drama 3 FP8 |
| **Пул GPU (по умолчанию в Hub)** | `ADA_48_PRO`, без среза `NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 2g.48gb` | карты 48 ГБ Ada: L40, L40S, RTX 6000 Ada |
| **Проверено** | L40S и RTX 6000 Ada, 27.11.2026 | живые задания Serverless с кэшированной моделью |
| **Рекомендуем** | L40S или RTX 6000 Ada (тот же пул) | то, на чём реально гоняли |
| **Не рекомендуем / не тестировали** | `AMPERE_48` (A40 / A6000) | нет нативного FP8; здесь не проверяли |
| **CUDA** | драйвер хоста **≥ 12.9** (разрешить 12.9, 13.0, 13.1, 13.2) | базовому образу нужен `cuda>=12.9`. 27.11.2026 хосты Runpod с L40S сообщали только 12.4 и 13.2, поэтому эндпоинт, ограниченный 12.9/13.0, не получал воркера |
| **Хранение весов** | **network volume ≥ 80 ГБ** или *cached model* Runpod | чекпоинт ≈ 75.5 ГиБ (81.1 ГБ) |
| **Диск контейнера** | 30 ГБ (значение Hub) | базовый образ ≈ 6.1 ГБ в сжатом виде |
| **`DEVICE`** | `cuda:0` (пресет) | иначе Drama 3 может пытаться занять до 4 GPU |

Веса **никогда не зашиваются в образ**.

## Быстрый старт: деплой из Runpod Hub

Карточка: [mortedancer/fish-drama3-runpod-worker](https://console.runpod.io/hub/listing/mortedancer/fish-drama3-runpod-worker).
Hub читает `.runpod/hub.json`, `.runpod/tests.json` и README из **GitHub-релиза** (не из произвольного коммита), обычно в течение примерно 30–60 минут после нового тега.

1. Откройте карточку и нажмите **Deploy → Create Endpoint**. Hub подставит пул `ADA_48_PRO`, диск контейнера 30 ГБ, CUDA 12.9–13.2 и пресеты окружения.
2. **Хранение** (нужно выбрать один вариант — в образе весов нет):
   * **Cached model (рекомендуем):** в поле *Model* эндпоинта укажите `fishaudio/drama-3`. Runpod скачает её в `/runpod-volume/huggingface-cache/...`, пока воркер выключен (это не тарифицируется). Воркер находит её сам. Одна cached model на эндпоинт.
   * **Network volume:** Storage → *New Network Volume*, **≥ 80 ГБ**, в дата-центре, где есть L40S / 6000 Ada. Подключите том (*Advanced → Network Volumes*). Он монтируется в `/runpod-volume`. Затем один раз запустите `download_weights` (шаг 5).
3. При желании выберите пресет: *Network volume (default)* (`MAX_TEXT_LENGTH=3000`) или *Short lines (dialogue)* (`MAX_TEXT_LENGTH=600`).
4. Настройки эндпоинта, которые рекомендуем (так и стояло на нашем, кроме FlashBoot — см. *Холодный старт и FlashBoot*):
   * Max workers 1, Active workers 0 (масштаб до нуля)
   * Idle timeout **60 с**, если вы отправляете несколько реплик подряд; 5 с дешевле в «хвосте», но каждый простой снова даёт холодный старт
   * Execution timeout ≥ 900 с, Initialization timeout 600–1800 с
   * FlashBoot **включить**, если в тарифе ещё есть свободный слот
5. Если используете network volume, заполните его один раз (около 5–10 минут GPU, пока с Hugging Face копируются ~81 ГБ):

   ```bash
   curl -s -X POST https://api.runpod.ai/v2/$ENDPOINT_ID/run \
     -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' \
     -d '{"input": {"action": "download_weights"}, "policy": {"executionTimeout": 3600000}}'
   ```

   Загрузка возобновляемая, не стартует, если на томе свободно меньше ~83 ГБ, и берёт lock, чтобы два воркера не писали в один том. Для cached model этот шаг не нужен.
6. Проверьте `{"input": {"action": "health"}}`, затем отправьте TTS-задание (ниже).

Примеры `curl` и Python, полный список полей API, переменных окружения, ошибок и лицензии — в английском [README.md](README.md). Кратко по API:

* Тело задания: `{"input": { ... }}`. Действие по умолчанию — TTS (`text` обязателен).
* Референс: `reference_audio` (base64 / `data:` / http(s) URL, ≤ 20 МБ, ≥ 0.5 с, не больше 8 клипов) и столько же `reference_text` (расшифровка каждого клипа). Либо `reference_id` голоса, сохранённого на *этом* воркере, не id с fish.audio.
* Форматы: `wav` (по умолчанию), `mp3`, `flac`, `opus`.
* Ответ: всегда **`audio_base64`**, не URL файла, плюс `format`, `sample_rate`, `duration_sec`, `seed_used`, `gen_time_s`, `cold_start` и др.
* Первое задание на холодном воркере лучше слать через **`/run` и опрос `/status`**: один только холодный старт уже ~45 с, плюс генерация. Короткий `/runsync` может оборваться по HTTP.

Пошаговая инструкция для агента (на английском): [`skills/deploy-runpod/SKILL.md`](skills/deploy-runpod/SKILL.md). Сухой прогон без запросов к Runpod: [`scripts/deploy_endpoint.py`](scripts/deploy_endpoint.py). Соглашения для агентов: [`AGENTS.md`](AGENTS.md).

## Холодный старт, FlashBoot и стоимость

Измерено на нашем эндпоинте с кэшированной моделью, воркер v0.1.1, L40S (27–28.11.2026). Это не опубликованный бенчмарк.

* Очередь → старт первого задания на холодном воркере: **43.7 с** (метрика холодного старта Runpod 42–46 с).
* Загрузка Drama 3 внутри воркера (`server_load_s`): **36.1 с**.
* RTF на L40S: 0.52 на реплике 27 с (350 символов), 0.56–0.77 на репликах 3–4 с.
* VRAM: 42.1 ГБ после загрузки (из 44.99 ГБ видимых на L40S); пик 44.3 ГБ на 350 символах.
* Публичный тариф Flex пула 48 ГБ Ada: **$1.89/ч = $0.000525/с** (карточка [runpod.io/pricing](https://www.runpod.io/pricing), 27.11.2026). Скачивание cached model при выключенном воркере не тарифицируется.
* **Около $0.002 за реплику**, когда воркер остаётся тёплым. При **idle timeout 60 с** пакет реплик дал **≈ $0.0021–0.0022 за реплику** (задание `4a6fe56b` 28.11.2026: в ledger $0.1071 на 50 запросов ≈ $0.0021; более ранний пакет из 94 реплик ≈ $0.21 ≈ $0.0022). Сцена из 6 реплик 27.11.2026 стоила около **$0.02**.
* **Около $0.024 за реплику**, если каждая реплика платит холодный старт. При idle timeout **5 с** и выключенном FlashBoot сцена 2: 39 запросов / 1792.9 GPU-с → примерно 46 GPU-с и **$0.024 за реплику**. Большая часть — надбавка холодного старта ~45 с, а не 9–12 с синтеза.
* Хвост простоя 60 с сам по себе — один кусок GPU-времени в конце пачки (60 × $0.000525 ≈ **$0.032**), а не $0.032 на каждую реплику.

**FlashBoot** (настройка эндпоинта Runpod) должен сокращать *повторные* холодные старты. Включайте, если тариф позволяет. На нашем эндпоинте пришлось оставить **OFF**: слоты FlashBoot аккаунта уже были заняты (лимит плана — 3; четвёртая попытка вернула `FLASHBOOT_ENDPOINT_LIMIT_EXCEEDED`). С включённым FlashBoot этот воркер мы **не измеряли**. У новых эндпоинтов FlashBoot часто включён по умолчанию.

## Лицензия (кратко)

Это **шаблон**: кода и Dockerfile, без весов и без хостинга. Каждый разворачивает его у себя в аккаунте Runpod и сам скачивает веса с Hugging Face по [Fish Audio Community License v1.0](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE). Вы становитесь лицензиатом. Публикация шаблона по §III(c) — не Hosted Service. Если вы отдаёте эндпоинт третьим лицам, чтобы они отправляли *свой* текст или голос на синтез, это Hosted Service и нужна отдельная лицензия Fish Audio (`business@fish.audio`). Клонировать голос можно только с согласия говорящего (§IV(b)). Полный текст — в [README.md](README.md), [`LICENSE-FISH-AUDIO`](LICENSE-FISH-AUDIO) и [`NOTICE`](NOTICE).

## Локальные тесты

Юнит-тесты **не** скачивают Drama 3 и **не** требуют GPU. Поднимается поддельный msgpack `api_server` и поддельный `nvidia-smi`.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
hadolint Dockerfile
```
