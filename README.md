# Django Multi-Tool Agent

A simple Django frontend for the Python multi-tool agent in `multi_tool_agent.py`.

## Features

- Calculator
- Weather lookup via Open-Meteo
- Web search using DuckDuckGo results
- File reader for workspace files
- Langsmith tracing when the `langsmith` package is installed

## Setup

Install dependencies:

```bash
pip install -r requirements.txt
```

## Run

```bash
python manage.py runserver
```

Then open `http://127.0.0.1:8000`.

## Notes

- The app uses `handle_query()` from `multi_tool_agent.py`.
- If `langsmith` is not installed, the app still works normally.
