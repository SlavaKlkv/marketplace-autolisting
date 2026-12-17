# Маршрутизация LLM/VLM, состав моделей и отказоустойчивость

В проекте используются два независимых роутера с единым механизмом отказоустойчивости:

- **Vision (`ResilientVisionRouter`)** — [`backend/app/providers/vlm/router.py`](../backend/app/providers/vlm/router.py): разбор изображений и страниц PDF-каталогов, извлечение таблиц и товаров.
- **Text (`ResilientTextRouter`)** — [`backend/app/providers/text_router.py`](../backend/app/providers/text_router.py): генерация и нормализация карточек товаров, переводы, structured JSON и адресная регенерация по правкам пользователя.

---

## 1. Разделение списков: `VLM_MODEL_PRIORITY` и `TEXT_MODEL_PRIORITY`

- **`VLM_MODEL_PRIORITY`** — приоритетная цепочка моделей с поддержкой изображений (`image`).
- **`TEXT_MODEL_PRIORITY`** — отдельная цепочка для текстовых задач (позволяет использовать более сильные и дешёвые текстовые модели, не требующие vision).
- **Обратная совместимость:** если `TEXT_MODEL_PRIORITY` пуста, текстовый роутер автоматически использует `VLM_MODEL_PRIORITY` (через `Settings.effective_text_model_priority` в [`backend/app/config.py`](../backend/app/config.py)).
- **Обратного отката `VLM → Text` нет:** любая VLM умеет работать с текстом, но чисто текстовые модели не принимают изображения и возвращают `400 Bad Request`.
- В `.env*` оба списка поддерживают многострочную запись в двойных кавычках (по одной модели на строку, разделитель — запятая). В `TEST`-окружении ([`environments/docker/test/.env.example`](../environments/docker/test/.env.example)) API-ключи пустые, реальные облачные модели не вызываются.

---

## 2. Текущий состав моделей и слои

Цепочки построены по принципу **«бесплатный слой OpenRouter → недорогие платные OpenRouter → прямой Gemini API»**.

### `VLM_MODEL_PRIORITY` (Vision + PDF)

| Слой | Модели | Назначение |
|---|---|---|
| Бесплатные OpenRouter (`:free`) | `nvidia/nemotron-3.5-super-vl:free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`, `meta/muse-ember-1.1:free` | Основной бесплатный трафик (1 000 RPD на аккаунт при пополнении от $10); разные upstream-провайдеры страхуют друг друга при пиковом `429` |
| Платные OpenRouter | `qwen/qwen3-vl-235b-a22b-instruct`, `openai/gpt-5.6-luna`, `anthropic/claude-haiku-5.5`, `qwen/qwen3.8-flash` | Эскалация сложных страниц (плотные таблицы, мелкий текст, китайский/смешанный OCR) и резерв при исчерпании `:free` |
| Прямой Gemini API | `gemini-3.8-flash`, `gemini-4-hydrogen` | Финальный резерв при сбое OpenRouter |

### `TEXT_MODEL_PRIORITY` (генерация и регенерация карточек)

| Слой | Модели | Назначение |
|---|---|---|
| Бесплатные OpenRouter (`:free`) | `nvidia/nemotron-3-ultra-550b-a55b:free`, `google/gemma-4-31b-it:free`, `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3.5-lightning:free`, `google/gemma-4-26b-a4b-it:free` | Массовая первичная генерация карточек и нормализация |
| Платные OpenRouter | `anthropic/claude-haiku-5.5`, `qwen/qwen3-235b-a22b-2507`, `deepseek/deepseek-v4.1-flash`, `openai/gpt-5.6-luna` | Высокая стабильность structured JSON и русского текста, ручная регенерация по правкам пользователя |
| Прямой Gemini API | `gemini-3.8-flash`, `gemini-4-hydrogen` | Финальный резерв при сбое OpenRouter |

### Особенности биллинга провайдеров

- **OpenRouter (`OPENROUTER_API_KEY`):** запросы к `:free` моделям **не списывают кредиты**, даже при положительном балансе. Покупка кредитов на сумму от $10 (за всё время жизни аккаунта) увеличивает общий дневной пул бесплатных запросов с **50** до **1 000 RPD** (до 20 RPM). Кредиты тратятся только на платные модели (без `:free`).
- **Google Gemini API (`GEMINI_API_KEY`):** при включённом биллинге / prepay-кредитах (Paid Tier) **бесплатный дневной лимит Free Tier не действует** — оплачиваются все запросы с первого вызова.

---

## 3. Уровни сложности и эскалация (`standard` / `heavy`)

Оба роутера поддерживают два уровня сложности без дублирования списков в `.env`:

- **`standard`** — обычный порядок: сначала `:free`, затем платные модели.
- **`heavy`** — платный слой переносится в начало: `[*платные, *бесплатные]`.

### Реактивная эскалация (из `standard` в платный слой)

- Если в режиме `standard` бесплатная модель вернула **невалидный JSON / ошибку валидации (`ValueError`)** или VLM-модель вернула **пустой список товаров (`[]`)**, роутер **не перебирает оставшиеся `:free` модели**, а сразу переходит к платному слою.
- При реактивной эскалации **обратного отката на `:free` нет** — если бесплатные уже не справились с задачей, повторно тратить на них запросы бессмысленно.

### Проактивная эскалация (сразу в `heavy`)

- **Text:** ручная регенерация и пользовательские правки карточки через API ([`backend/app/api/v1/stage5_deps.py`](../backend/app/api/v1/stage5_deps.py) → `build_card_agent(..., tier="heavy")`) сразу идут в `heavy`, минуя `:free`. Массовая генерация карточек остаётся в `standard`.
- **VLM:** повторная обработка недоразобранных страниц при resume ([`backend/app/services/job_pipeline/vlm_extract.py`](../backend/app/services/job_pipeline/vlm_extract.py)) запускается с `tier="heavy"`; первичный проход — `standard`.
- **Fallback после проактивного `heavy`:** поскольку при проактивном старте `:free` модели ещё не пробовались, они остаются в хвосте цепочки (`[*платные, *бесплатные]`) и сработают, только если упадут **все** платные модели (например, при обнулении балансов).

---

## 4. Общие fallback-переменные OpenRouter

Обе переменные универсальны — используются **одновременно** и для VLM, и для Text, автоматически подбирая модели под тип задачи:

- **`OPENROUTER_DISCOVER_FREE=true`** — включает кэшированный авто-поиск актуальных бесплатных моделей OpenRouter через `GET /api/v1/models` (`OpenRouterFreeModelDiscovery` в [`backend/app/providers/vlm/resilience.py`](../backend/app/providers/vlm/resilience.py)).
  - Для **VLM** (`require_vision=True`) отбирает только бесплатные модели с `image` в `input_modalities` и `text` в `output_modalities`.
  - Для **Text** (`require_vision=False`) отбирает все бесплатные модели с `text` в `output_modalities`.
  - Найденные модели добавляются после явного списка (`VLM_MODEL_PRIORITY` / `TEXT_MODEL_PRIORITY`), исключая дубликаты. TTL кэша задаётся `OPENROUTER_MODELS_CACHE_SECONDS` (по умолчанию `900` с).
- **`OPENROUTER_AUTO_FREE_FALLBACK=true`** — добавляет в самый конец цепочки системный авто-роутер OpenRouter **`openrouter/free`**, который на стороне OpenRouter сам выбирает доступную бесплатную модель под входящий запрос (vision или text), если все предыдущие модели недоступны.

---

## 5. Механизмы отказоустойчивости и переменные окружения

- **Прогрессивный cooldown (`ModelCooldownTracker`):** при ошибке, `429` или таймауте модель временно исключается с учётом заголовка `Retry-After` и автоматически проверяется single-flight пробой после охлаждения.
- **Ограничение параллельности:** у VLM — адаптивный `AIMDThrottle` (`VLM_CONCURRENCY`), у Text — общий Redis-лок на 2 одновременных запроса.
- **Детерминированный fallback (Text):** если все текстовые модели недоступны, генерация карточек откатывается на детерминированный генератор без LLM.
- **Чекпоинты и resume (VLM):** прогресс по страницам PDF сохраняется в БД, при таймауте этапа или серии ошибок задача возобновляется с незавершённых страниц.

| Переменная | Область | По умолчанию | Назначение |
|---|---|---:|---|
| `VLM_MODEL_PRIORITY` | VLM | 4 базовые модели в `config.py` | Приоритетная цепочка VLM |
| `TEXT_MODEL_PRIORITY` | Text | `""` (откат на `VLM_MODEL_PRIORITY`) | Приоритетная цепочка Text |
| `OPENROUTER_DISCOVER_FREE` | VLM + Text | `true` | Авто-поиск `:free` моделей через `/models` |
| `OPENROUTER_DISCOVER_FREE_LIMIT` | VLM + Text | `3` | Сколько найденных `:free` моделей добавить в цепочку |
| `OPENROUTER_AUTO_FREE_FALLBACK` | VLM + Text | `true` | Финальный fallback на `openrouter/free` |
| `OPENROUTER_AUTO_FREE_ATTEMPTS` | VLM + Text | `1` | Сколько попыток дать `openrouter/free` |
| `OPENROUTER_FREE_TIMEOUT_SECONDS` | VLM + Text | `30.0` | Таймаут `:free` запроса (сек) |
| `OPENROUTER_MODELS_CACHE_SECONDS` | VLM + Text | `900` | TTL кэша `/models` (сек) |
| `LLM_COOLDOWN_SECONDS` | VLM + Text | `30.0` | Базовый cooldown при ошибке (сек) |
| `LLM_TIMEOUT_COOLDOWN_SECONDS` | VLM + Text | `90.0` | Cooldown при таймауте (сек) |
| `LLM_REQUEST_TIMEOUT_SECONDS` | VLM + Text | `60.0` | Таймаут одного HTTP-запроса (сек) |
| `VLM_CONCURRENCY` | VLM | `3` | Максимум параллельных VLM-запросов (AIMD) |
| `VLM_MAX_RESUME_ATTEMPTS` | VLM | `3` | Лимит авто-дозапусков по чекпоинту |
| `VLM_MAX_CONSECUTIVE_FAILURES` | VLM | `5` | Порог circuit breaker по подряд идущим ошибкам |
| `VLM_STAGE_MAX_SECONDS` | VLM | `1200` | Лимит времени на этап VLM (сек) |
