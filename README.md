# Instagram Parser

Instagram scraper that reads target URLs from `inputs/targets.txt`, filters posts by `start_date`, writes a raw flattened CSV in Apify-style format, and immediately prepares the final `candidate_posts.csv` for the LLM step.

## Install

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

Copy [`.env.example`](C:/Users/raibe/Desktop/full parsing workflow/instagram_parser/.env.example) to `.env`, then paste your `GEMINI_API_KEY`.
You can also tune `GEMINI_MODEL` and `LLM_PROGRESS_EVERY` there.

## Project Structure

```text
instagram_parser/
├── inputs/
│   └── targets.txt
├── instagram_pipeline/
│   ├── cleaning_pipeline.py
│   ├── env_utils.py
│   ├── gemini_winner_extraction.py
│   ├── llm_winner_extraction.py
│   └── winner_extraction_runner.py
├── outputs/
│   └── .gitkeep
├── instagram_parser/
│   ├── __init__.py
│   ├── __main__.py
│   ├── auth.py
│   ├── cli.py
│   ├── constants.py
│   ├── flattening.py
│   ├── parsing.py
│   ├── profile_api.py
│   ├── scraper.py
│   └── utils.py
├── .gitignore
├── README.md
└── requirements.txt
```

## Run

Add one Instagram URL per line to [targets.txt](C:/Users/raibe/Desktop/full parsing workflow/instagram_parser/inputs/targets.txt), then run:

```powershell
python -m instagram_parser --start-date 2026-03-15
```

The command produces:

- `outputs/instagram_posts.csv` - raw parser output
- `outputs/candidate_posts.csv` - final posts that passed the keyword filter and are ready for LLM extraction
- `outputs/winner_records.csv` - structured LLM extraction output from the candidate posts

`cleaned_posts.csv` is no longer written by default.

The LLM step runs automatically after `candidate_posts.csv` is created.

## Optional Cookies

If Instagram starts returning login walls, export your logged-in cookies to `inputs/cookies.json`. The CLI loads that file automatically when it exists.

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
