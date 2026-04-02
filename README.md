# Instagram Parser

Instagram scraper that reads target URLs from `inputs/targets.txt`, filters posts by `start_date`, and writes a flattened CSV in Apify-style format with columns like `hashtags/0` and `mentions/0`.

## Install

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

## Project Structure

```text
instagram_parser/
├── inputs/
│   └── targets.txt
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

Add one Instagram URL per line to [targets.txt](C:/Users/raibe/Desktop/instagram_parser/inputs/targets.txt), then run:

```powershell
python -m instagram_parser --start-date 2026-03-15
```

The CSV is written to `outputs/instagram_posts.csv`.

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
