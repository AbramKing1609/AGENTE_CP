# AGENTS.md

## Project overview

Streamlit app that generates BDD/Gherkin test cases from user stories via the **DeepSeek** API. A Google Sheet acts as the historical test-case repository (searched for reuse and obsolescence detection).

## Run the app

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Required secrets / local config

All three are gitignored. Copy from examples:

| File | Example template | Content |
|---|---|---|
| `.env` | `.env.example` | `DEEPSEEK_API_KEY=sk-...` |
| `credenciales.json` | `credenciales.example.json` | Google service-account key |
| `contexto_empresa.txt` | `contexto_empresa.example.txt` | Business rules/glossary (optional) |

## Architecture

- **`app.py`** — entire Streamlit UI + LLM prompt construction + table parsing. No separate router/API layer.
- **`sheets_manager.py`** — reads the Google Sheet repository via `gspread`. The spreadsheet ID is **hardcoded** (`1Bz_5z9Fm9eTJFbzhOrJOovjNFuhpfo14h8rNNl4pk4c`).
- **`prompt_generador.md`** — prompt template with `{hu}`, `{texto_jerarquico}`, `{contexto}`, `{casos_historicos}` placeholders. Changing prompt logic should be done here, not in `app.py`.

## Key gotchas (ver detalles en memory/)

- **Not OpenAI** → `memory/architecture/api_decision.md`
- **Literal `\n` in Gherkin** → `memory/gotchas/gherkin_newlines.md`
- **Config files** → `memory/gotchas/config_files.md`
- **Streamlit session state** → usar contadores para evitar duplicados

## Changelog / release

No automated versioning or release process. Changes to the prompt template or parsing logic directly affect generated test-case output — review carefully before deploying.
