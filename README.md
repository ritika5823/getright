# GetRight

GetRight is a local, database-backed spare-parts discovery and exchange platform for industrial businesses in Vidarbha. It combines exact, fuzzy, TF-IDF, technical-specification, availability, and geographical matching signals without claiming that similar names are interchangeable.

## Requirements

- Windows 10/11
- Python 3.11 or newer

## Setup

```bat
cd "C:\Users\HP\OneDrive\Desktop\round 1\GetRight"
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and replace the default secret before sharing the application beyond local use.

## Initialise and seed

The database is created automatically on first startup. Seed optional fictional demonstration records:

```bat
.venv\Scripts\python.exe seed.py
```

The seed is repeatable and uses `demo_key` values to prevent duplicates.

## Demo accounts

All demo accounts use password `GetRight@2027`.

| Role | Login email |
|---|---|
| Factory | factory@demo.getright |
| Industrial Supplier | supplier@demo.getright |
| Spare Parts Dealer | dealer@demo.getright |
| Repair Shop | repair@demo.getright |
| Demo Factory | maintenance@demo.getright |

## Run

```bat
.venv\Scripts\python.exe app.py
```

Or run `run.bat`. Open http://127.0.0.1:5000.

## Test

```bat
.venv\Scripts\python.exe -m pytest -q
```

## Storage

- SQLite database: `database/getright.db`
- Uploaded inventory sheets: `uploads/inventory/`
- Part images: `uploads/parts/`
- Request documents: `uploads/documents/`

All records persist across restarts. Do not delete `database/getright.db` if existing data must be retained.

## Troubleshooting

- If a port is occupied, set `PORT=5001` before starting the app.
- If dependencies fail to install, verify `python --version` is 3.11+ and upgrade pip with `python -m pip install --upgrade pip`.
- If a browser shows an expired form, refresh the page and submit again; Flask-WTF CSRF protection is enabled.
