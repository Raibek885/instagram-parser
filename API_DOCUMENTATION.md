# API Documentation

Полная документация по FastAPI-сервису проекта.

## Назначение API

API покрывает 4 шага:

1. Парсинг Instagram и сохранение `raw` CSV.
2. Cleaning и сохранение финального `candidate_posts.csv`.
3. Отправка `candidate_posts.csv` в LLM и сохранение `winner_records.csv`.
4. Поиск публичных контактных данных по именам из `winner_records.csv` через Perplexity с сохранением результата в CSV.

## Базовый запуск

```powershell
uvicorn fastapi_app:app --reload
```

Доступные страницы:

- Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- OpenAPI JSON: [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

## Переменные окружения

| Переменная | Когда нужна | Обязательна |
|---|---|---:|
| `GEMINI_API_KEY` | для `/pipeline/candidate-llm` при `provider="gemini"` | Да |
| `OPENAI_API_KEY` | для `/pipeline/candidate-llm` при `provider="openai"` | Да |
| `PERPLEXITY_API_KEY` | для `/winner-contacts/save` | Да |
| `LLM_PROVIDER` | дефолтный provider для LLM endpoint | Нет |
| `LLM_PROGRESS_EVERY` | дефолтное значение `progress_every` | Нет |
| `GEMINI_MODEL` | дефолтная модель Gemini | Нет |
| `OPENAI_MODEL` | дефолтная модель OpenAI | Нет |
| `PERPLEXITY_MODEL` | дефолтная модель Perplexity | Нет |
| `PERPLEXITY_BASE_URL` | кастомный base URL для Perplexity | Нет |

## Общие правила по Swagger

Не оставляйте тестовые placeholder-значения вроде:

- `"string"`
- `["string"]`

Если параметр не нужен, лучше:

- удалить его из body
- или передать `null`, если поле nullable

Часть таких плейсхолдеров API уже автоматически игнорирует, но лучше на это не рассчитывать.

## Endpoint: `GET /health`

Проверка состояния сервиса.

### Параметры

Параметров нет.

### Что возвращает

- `status`
- настроен ли `PERPLEXITY_API_KEY`
- какой `winner_records.csv` используется по умолчанию
- какая модель Perplexity используется по умолчанию

## Endpoint: `POST /pipeline/parse-clean`

Запускает:

1. парсинг Instagram
2. cleaning
3. candidate filtering

Сохраняет:

- `outputs/instagram_posts.csv`
- `outputs/candidate_posts.csv`

`cleaned_posts.csv` больше не сохраняется как отдельный финальный файл.

### Тело запроса

| Поле | Тип | Обязателен | Что делает |
|---|---|---:|---|
| `start_date` | `string` | Да | Нижняя граница даты постов в формате `YYYY-MM-DD`. |
| `target_urls` | `string[]` | Нет | Список Instagram target URL. |
| `targets_file` | `string` | Нет | Путь к txt-файлу с target URL, по одному в строке. |
| `raw_output_path` | `string` | Нет | Куда сохранить сырой CSV после парсинга. |
| `candidates_output_path` | `string` | Нет | Куда сохранить финальный `candidate_posts.csv`. |
| `keywords` | `string[]` | Нет | Ключевые слова для candidate filtering. |
| `session_cookies` | `string \| null` | Нет | Путь к cookies JSON для авторизованного доступа к Instagram. |
| `auth_token` | `string \| null` | Нет | Значение cookie `sessionid`. |
| `storage_state_path` | `string \| null` | Нет | Путь к Playwright storage state JSON. |
| `headful` | `boolean` | Нет | Если `true`, браузер запускается с окном. |
| `max_posts_per_target` | `integer \| null` | Нет | Ограничение по числу постов на каждый target. |

### Что важно

- Формально обязательный параметр в body только один: `start_date`.
- Для реального запуска нужен либо `target_urls`, либо существующий `targets_file`.
- Если не передать `max_posts_per_target`, парсер пройдет по всем постам до `start_date`.
- Если не передать `session_cookies`, но файл `inputs/cookies.json` существует, API попробует использовать его автоматически.

### Минимальный рабочий пример

```json
{
  "start_date": "2026-03-15",
  "target_urls": ["https://www.instagram.com/quadrat.kz/"]
}
```

## Endpoint: `POST /pipeline/candidate-llm`

Берет `candidate_posts.csv`, отправляет его в LLM и сохраняет `winner_records.csv`.

### Тело запроса

| Поле | Тип | Обязателен | Что делает |
|---|---|---:|---|
| `input_path` | `string` | Нет | Путь к `candidate_posts.csv`. По умолчанию `outputs/candidate_posts.csv`. |
| `provider` | `"gemini" \| "openai"` | Нет | Какой LLM использовать. |
| `output_records_path` | `string` | Нет | Куда сохранить `winner_records.csv`. |
| `output_merged_path` | `string \| null` | Нет | Опциональный merged CSV с исходными candidate rows. |
| `caption_col` | `string` | Нет | Имя колонки с caption. |
| `owner_col` | `string` | Нет | Имя колонки с owner username. |
| `url_col` | `string` | Нет | Имя колонки с URL поста. |
| `source_id_col` | `string` | Нет | Имя колонки со стабильным id поста. |
| `model` | `string \| null` | Нет | Явный override модели. |
| `reasoning_effort` | `string` | Нет | Параметр OpenAI. Для Gemini игнорируется. |
| `progress_every` | `integer` | Нет | Как часто печатать прогресс по caption. |

### Что важно

- Формально все параметры имеют default и поэтому не обязательны.
- Для реального запуска должен существовать `input_path`.
- Если `provider="gemini"`, нужен `GEMINI_API_KEY`.
- Если `provider="openai"`, нужен `OPENAI_API_KEY`.
- Если `model` не передан, используется дефолт для выбранного provider.

### Минимальный рабочий пример

```json
{
  "input_path": "outputs\\candidate_posts.csv",
  "provider": "gemini",
  "output_records_path": "outputs\\winner_records.csv"
}
```

## Endpoint: `POST /winner-contacts/save`

Ищет публичные контактные данные по именам победителей через Perplexity и сохраняет результат в `outputs/winner_contacts.csv`.

### Источник имен

Endpoint работает в двух режимах:

1. Из CSV.
2. Из списка `names`, переданного в body.

Если `names` не передан, используются имена из `outputs/winner_records.csv`.

### Тело запроса

| Поле | Тип | Обязателен | Что делает |
|---|---|---:|---|
| `names` | `string[] \| null` | Нет | Явный список имен. Если не передан, читается CSV. |
| `csv_path` | `string` | Нет | Путь к `winner_records.csv`. |
| `name_column` | `string` | Нет | Колонка с именами победителей. Обычно `winner_name_or_team`. |
| `model` | `string` | Нет | Модель Perplexity. |
| `limit` | `integer \| null` | Нет | Ограничение по числу уникальных имен. |
| `output_path` | `string` | Нет | Куда сохранить итоговый CSV с контактами. |

### Что важно

- Формально обязательных параметров нет.
- Для типового сценария достаточно не передавать `names`, и endpoint сам прочитает `outputs/winner_records.csv`.
- Если `limit` не передавать, обработаются все уникальные имена.
- Если контактов нет, в ответе и в CSV будет `status: "no_info"` и `summary: "no info"`.
- Endpoint сразу и возвращает JSON, и сохраняет CSV.
- Для школьников и частных лиц `no_info` часто является нормальным результатом.

### Минимальный рабочий пример

```json
{
  "csv_path": "outputs\\winner_records.csv",
  "name_column": "winner_name_or_team",
  "output_path": "outputs\\winner_contacts.csv"
}
```

### Пример ручного списка имен

```json
{
  "names": ["Бакытжан Алишер", "Аружан Нурахметова"],
  "model": "sonar",
  "output_path": "outputs\\winner_contacts.csv"
}
```

### Какие поля будут в CSV

- `winner_name`
- `status`
- `summary`
- `competition_name`
- `school`
- `owner_username`
- `post_url`
- `emails`
- `phones`
- `websites`
- `socials`
- `institutional_contacts`
- `sources`
- `error`

## Рекомендуемый workflow

### Вариант 1: шаг за шагом

1. `POST /pipeline/parse-clean`
2. `POST /pipeline/candidate-llm`
3. `POST /winner-contacts/save`

### Вариант 2: только контакты из уже готового winner CSV

1. Убедиться, что есть `outputs/winner_records.csv`
2. `POST /winner-contacts/save`

## Какие файлы появляются в `outputs`

После `/pipeline/parse-clean`:

- `instagram_posts.csv`
- `candidate_posts.csv`

После `/pipeline/candidate-llm`:

- `winner_records.csv`
- опционально merged CSV, если задан `output_merged_path`

После `/winner-contacts/save`:

- `winner_contacts.csv`

## Значение `no info`

`no info` означает:

- надежных публичных контактных данных не найдено
- контакты не должны быть придуманы или достроены
- для частных лиц, школьников и несовершеннолетних это нормальный и ожидаемый результат

## Типовые ошибки

### `No such file or directory: 'string'`

Обычно это значит, что в Swagger оставили placeholder `"string"` в поле, где ожидался путь к файлу.

### Пустой `candidate_posts.csv`

Обычно это значит:

- слишком ранний `start_date`
- неудачный набор `keywords`
- Instagram не дал прочитать нужные посты без cookies

### `winner_records.csv` пустой

Обычно это значит:

- candidate CSV пустой
- в caption нет явных имен победителей
- LLM не настроен через API key

### В `winner-contacts/save` часто приходит `no info`

Это допустимо. Endpoint ищет только публичные и верифицируемые контакты. Для учеников, частных лиц и локальных победителей нередко не находится ничего, что безопасно и корректно вернуть как контакт.
