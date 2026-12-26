# Medical Appointment Assistant

A local appointment assistant for **synthetic patients only**. Django owns authentication, scheduling, booking and patient data. A FastMCP sidecar runs LangGraph, retrieves administrative information and optionally classifies requests with Dialogflow ES and Groq. The assistant does not diagnose conditions or prescribe medication.

[Recorded booking demo](evaluations/demo.html) | [Evaluation report](evaluations/results.json) | [Architecture, APIs and testing](wiki/Home.md)

Open the downloaded demo file in a browser. It plays nine turns captured from the Django and LangGraph evaluation, including a parking question and a slot correction. No account, server or internet connection is needed for playback.

## Set up the local project

Run PowerShell from the project root. These commands use the existing Python 3.11 `medenv` environment. PostgreSQL is required for database tests and lock semantics. Docker and cloud accounts are optional.

~~~powershell
.\medenv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
~~~

1. Create an empty local PostgreSQL database named `medical_assistant_phase1` if it does not already exist. Set the five `DB_*` values in `.env`. Use a local development role that owns the database and can create the separate pytest database. Never point this demo at a production database.
2. Set different, random values for `SECRET_KEY` and `INTERNAL_API_TOKEN` in `.env`. Generate each locally with `.\medenv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep the values private. Leave all settings from the example present, including the empty SMTP fields.
3. For the no-cost demo leave `GROQ_API_KEY`, `DIALOGFLOW_PROJECT_ID` and `GOOGLE_APPLICATION_CREDENTIALS` empty. Use `USER_TIMEZONE=UTC`, `EMAIL_NOTIFICATIONS_ENABLED=FALSE` and the example loopback URLs. Boolean settings accept TRUE or FALSE.
4. Start PostgreSQL. For the interactive app start Redis for API throttling and RabbitMQ for Celery. A worker is only needed for background jobs. The tests substitute local memory for Redis, disable real email delivery and mock external AI calls.

## Reproduce the evaluation

~~~powershell
.\medenv\Scripts\python.exe manage.py check
.\medenv\Scripts\python.exe -m pytest -q
.\medenv\Scripts\python.exe -m evaluations.evaluate --demo evaluations/demo.html
~~~

The suite runs against a disposable PostgreSQL test database and needs loopback access for HTTP integration tests. No running Django or MCP servers, model download, Redis, broker or provider credentials are required. The evaluator runs the [50 synthetic scenarios](evaluations/scenarios.json) as pytest tests. It writes `evaluations/results.json` and, on success with `--demo`, replaces the recorded HTML replay. Use `--output another-report.json` to keep a separate report. The evaluation does not seed or book in your development database.

Scores describe the behavior of this scripted test harness. Provider responses and vector scores are simulated. [Metric definitions and coverage](wiki/Home.md#evaluating-conversations) explain what the scores can establish.

## Run a local booking

The following interactive path uses the development database. In terminal 1, apply migrations and create three synthetic patients, three doctors and tomorrow's UTC schedules. Seeding again on the same day preserves existing schedules. Seeded accounts have no usable password until you set one.

~~~powershell
.\medenv\Scripts\python.exe manage.py migrate
.\medenv\Scripts\python.exe manage.py seed_demo
.\medenv\Scripts\python.exe manage.py changepassword patient1@example.invalid
.\medenv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
~~~

In terminal 2, build the doctor, intent and handbook indexes and start Streamable HTTP. The first run needs the local `all-MiniLM-L6-v2` weights or internet access to download them. Once cached, set `$env:HF_HUB_OFFLINE="1"` to avoid model network access.

~~~powershell
.\medenv\Scripts\python.exe -m ai_sidecar.server --seed
~~~

For basic booking without embeddings run `.\medenv\Scripts\python.exe -m ai_sidecar.server` instead. An unindexed handbook will decline to answer. To refresh indexes later, stop the sidecar before running `--reindex` with Django running, or `--ingest` for the handbook alone. Restart the sidecar after either command.

In terminal 3, use an API client to POST the demo patient's email and password as JSON to `http://127.0.0.1:8000/api/token/`. Keep the returned tokens private. Start the CLI and paste only the access token at its hidden prompt.

~~~powershell
.\medenv\Scripts\python.exe -m ai_sidecar.assistant
~~~

Use these turns with a freshly seeded directory and the handbook indexed.

~~~text
remember morning appointments
book
1
Where can I park?
tomorrow
1
change slot
2
confirm
~~~

Check the displayed doctor and time before confirming. The first doctor should have four slots starting at 09:00 UTC, and the second slot should start at 09:30. Previously booked slots will change the numbering. A successful confirmation returns the actual appointment ID. Type `exit` to leave the CLI. Resume with `.\medenv\Scripts\python.exe -m ai_sidecar.assistant --conversation <uuid>`, then type `resume`.

Try `search doctors for skin specialist`, `show preferences`, `forget preferences`, `reschedule appointment` or `cancel appointment`. The single command `cancel` abandons the current flow. Cancelling a saved appointment requires its own selection and confirmation.

## Optional services

- **NLU**. The sidecar reads Dialogflow ES and Groq configuration. The CLI only talks to Django. See the [provider contract](wiki/Home.md#intent-routing). No provider is needed for the scripted demo.
- **Email**. Keep it disabled for synthetic demos. When explicitly testing local background jobs, use the Django console backend and a test sender, enable notifications and start `.\medenv\Scripts\python.exe -m celery -A config worker -l info --pool=solo`. Use only synthetic recipients.
- **Administration**. Run `.\medenv\Scripts\python.exe manage.py createsuperuser` to create a local superadmin.

The earlier prototype documentation is available in the repository history at commit `3db6e9c`. The [refactoring plan](REFACTORING_PLAN.md) records the project milestones.
