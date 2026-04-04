# Instagram Parser

Instagram scraper that reads target URLs from `inputs/targets.txt`, filters posts by `start_date`, writes a raw flattened CSV in Apify-style format, and prepares the final `candidate_posts.csv` for the LLM step.

The project also includes a FastAPI service for:

- running parsing plus cleaning
- sending `candidate_posts.csv` to an LLM
- searching public contact channels for winners through Perplexity

All exported CSV files now use `no info` instead of `NaN` for missing values.

## Install

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

Copy [`.env.example`](/C:/Users/raibe/Desktop/instagram-parser-feature-gemini-candidate-llm-pipeline/.env.example) to `.env`, then fill in the keys you need:

- `GEMINI_API_KEY` for Gemini extraction
- `OPENAI_API_KEY` for OpenAI extraction
- `PERPLEXITY_API_KEY` for winner contact lookup

Optional settings:

- `GEMINI_MODEL`
- `OPENAI_MODEL`
- `PERPLEXITY_MODEL`
- `LLM_PROVIDER`
- `LLM_PROGRESS_EVERY`

## CLI Run

Add one Instagram URL per line to [targets.txt](/C:/Users/raibe/Desktop/instagram-parser-feature-gemini-candidate-llm-pipeline/inputs/targets.txt), then run:

```powershell
python -m instagram_parser --start-date 2026-03-15
```

The command produces:

- `outputs/instagram_posts.csv` - raw parser output
- `outputs/candidate_posts.csv` - final posts that passed the keyword filter and are ready for LLM extraction
- `outputs/winner_records.csv` - structured LLM extraction output from the candidate posts

`cleaned_posts.csv` is no longer written by default.

## FastAPI

Start the API:

```powershell
uvicorn fastapi_app:app --reload
```

Swagger UI:
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

Full API documentation with required and optional parameters:
[API_DOCUMENTATION.md](/C:/Users/raibe/Desktop/instagram-parser-feature-gemini-candidate-llm-pipeline/API_DOCUMENTATION.md)

Available endpoints:

- `GET /health`
- `POST /pipeline/parse-clean`
- `POST /pipeline/candidate-llm`
- `POST /winner-contacts/save`

### Parse And Clean

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/pipeline/parse-clean" `
  -ContentType "application/json" `
  -Body '{"start_date":"2026-03-15","target_urls":["https://www.instagram.com/quadrat.kz/"]}'
```

This endpoint saves:

- `outputs/instagram_posts.csv`
- `outputs/candidate_posts.csv`

### Candidate To LLM

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/pipeline/candidate-llm" `
  -ContentType "application/json" `
  -Body '{"input_path":"outputs/candidate_posts.csv","provider":"gemini","output_records_path":"outputs/winner_records.csv"}'
```

This endpoint saves:

- `outputs/winner_records.csv`

### Winner Contacts Save

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/winner-contacts/save" `
  -ContentType "application/json" `
  -Body '{"csv_path":"outputs/winner_records.csv","name_column":"winner_name_or_team","output_path":"outputs/winner_contacts.csv"}'
```

This endpoint:

- reads names from `outputs/winner_records.csv`
- searches public and verifiable contact channels through Perplexity
- returns the JSON response
- saves `outputs/winner_contacts.csv`

If no reliable public contact details are found, the result is:

- `status: "no_info"`
- `summary: "no info"`

## Optional Cookies

If Instagram starts returning login walls, export your logged-in cookies to `inputs/cookies.json`. The CLI and API use that file automatically when it exists and you do not pass another cookie source.

Quick export flow:

1. Install a browser extension such as `Cookie-Editor`.
2. Log in to Instagram in that browser.
3. Open `https://www.instagram.com/`.
4. Export cookies as JSON.
5. Save the file as `inputs/cookies.json`.

## Python API

```python
from instagram_parser import instagram_scraper

df = instagram_scraper(
    targets=["https://www.instagram.com/quadrat.kz/"],
    start_date="2026-03-15",
    output_path="outputs/instagram_posts.csv",
)
```
