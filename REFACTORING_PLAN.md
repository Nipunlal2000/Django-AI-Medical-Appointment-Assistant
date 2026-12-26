# Medical Appointment Assistant — Refactoring Plan

## 1. Objective

Refactor the existing Django medical appointment chatbot into a structured, maintainable conversational AI application suitable for a Python backend developer portfolio with approximately two years of experience. Preserve existing functionality before introducing new features. Use synthetic patient data only and keep development costs at zero.

### Engineering principles

- Follow SOLID, DRY, KISS and YAGNI; introduce abstractions only where useful.
- Prefer readable functions and conventional Django modules over excessive classes and layers.
- Use DRF serializers and ordinary dictionaries; use type annotations only where required or clearly useful (e.g. MCP tool schemas and LangGraph state).
- Keep Django responsible for business rules, authorization and database integrity.
- Keep AI orchestration separate from business logic in a FastMCP sidecar.
- Work incrementally; each phase must end in a tested, working state.

## 2. Technology decisions

| Component | Decision |
|---|---|
| Business backend | Django, DRF, Django ORM |
| AI sidecar | FastMCP, separate local process |
| LLM | Groq, replacing Gemini |
| NLU | Dialogflow ES primary; Groq fallback |
| Future NLU | Amazon Lex or local NLU, deferred |
| Conversation orchestration | LangGraph, simple graph and workflows |
| MCP transport | Streamable HTTP, subject to installed SDK compatibility |
| Database | New local PostgreSQL database |
| Vector storage | Existing local ChromaDB, new embedding collections |
| Embeddings | Local Sentence Transformers, all-MiniLM-L6-v2 initially |
| Task broker | RabbitMQ via existing Celery configuration |
| Cache / optional task results | Redis via existing configuration |
| Email | Existing Gmail SMTP configuration |
| Testing | pytest with pytest-django, mocked provider calls |
| Logging | Standard Python logging, redacted execution metadata |

No FastAPI, SQLAlchemy, Alembic, mandatory Pydantic models, Docker Compose dependency, multi-agent framework or paid service is required. Existing Docker files may be retained for future use.

## 3. Development environment

Use a local `.env` file, excluded from Git. Commit only `.env.example` with placeholders. The following preserves the supplied naming conventions, except for explicitly noted additions.

```dotenv
DEBUG=TRUE
ALLOWED_HOSTS=localhost,127.0.0.1,web
DB_NAME=medical_assistant_phase1
DB_USER=postgres
DB_PASSWORD=
DB_HOST=localhost
DB_PORT=5432
CELERY_BROKER_URL=amqp://guest:guest@localhost:5672//
REDIS_URL=redis://localhost:6379/0
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=TRUE
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
DEFAULT_FROM_EMAIL=
EMAIL_NOTIFICATIONS_ENABLED=TRUE
SECRET_KEY=

# New AI settings
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-20b
DIALOGFLOW_PROJECT_ID=
GOOGLE_APPLICATION_CREDENTIALS=
NLU_MIN_CONFIDENCE=0.7
USER_TIMEZONE=UTC
MCP_SERVER_URL=http://127.0.0.1:8001/mcp
DJANGO_API_URL=http://127.0.0.1:8000/api/
INTERNAL_API_TOKEN=
CHROMA_DB_PATH=./chroma_db
EMBEDDING_MODEL=all-MiniLM-L6-v2
MAX_TOOL_CALLS=5
MAX_MESSAGE_LENGTH=2000
AI_REQUEST_TIMEOUT=30
```

### Configuration rules

- Use `TRUE` / `FALSE` for all Boolean environment settings. Parse explicitly; never use `bool(os.getenv(...))`, because `bool('FALSE')` is true.
- Reuse the existing environment loader if it supports strict Boolean parsing. Otherwise use a small helper:

```python
import os


def env_bool(name, default='FALSE'):
    value = os.getenv(name, default).strip().upper()
    if value not in ('TRUE', 'FALSE'):
        raise ValueError(f'{name} must be TRUE or FALSE')
    return value == 'TRUE'
```

- Parse ports and limits as integers and split `ALLOWED_HOSTS` on commas.
- Set `DEFAULT_FROM_EMAIL` to the actual sender address, or fall back to `EMAIL_HOST_USER` in Django settings. A literal `DEFAULT_FROM_EMAIL=EMAIL_HOST_USER` does not automatically reference the other variable.
- RabbitMQ is the Celery broker; Redis is not a replacement broker. Preserve existing result backend settings if present; do not invent a new requirement for results.
- When email notifications are disabled, skip sending. Use Django's console email backend or mocks for local testing where appropriate. Send booking notifications only after a successful commit.
- Generate fresh secrets, revoke the previously exposed Gmail app password, and keep Google service-account credentials outside Git. Never log credentials or tokens.
- Use only synthetic data with external AI providers. Free-tier quotas and availability must be checked during setup; do not enable paid billing to complete this project.

## 4. Target architecture

```text
Client / Postman
       |
       v
Django chat endpoint (authentication, conversation ownership)
       |
       v
FastMCP sidecar (internal authenticated conversation entry point)
       |
       +--> Input and medical safety checks
       +--> Dialogflow NLU / Groq fallback
       +--> LangGraph state and workflow routing
       +--> Groq response generation where needed
       +--> ChromaDB retrieval
       +--> MCP business tools
                 |
                 v
           Django business APIs
                 |
                 v
           Django services / PostgreSQL
```

Django owns patient, doctor and appointment records. The sidecar owns conversational processing, not direct writes to business tables. Use an authenticated internal interface for chat requests and propagate verified user identity to business APIs; never trust an LLM-supplied patient ID. Avoid routing tools back into the chat endpoint. Determine the exact FastMCP entry point after reviewing the existing server; no additional web framework is planned. If the graph and tools share one process, avoid unnecessary loopback MCP calls or blocking self-requests; preserve MCP exposure for external clients and reuse tool implementations locally where appropriate.

## 5. Target folder structure

```text
Django-AI-Medical-Appointment-Assistant/
├── config/
│   ├── __init__.py
│   ├── settings.py
│   ├── urls.py
│   ├── celery.py
│   ├── asgi.py
│   └── wsgi.py
├── accounts/                  # Email login, roles and profile provisioning
├── doctors/
│   ├── migrations/
│   ├── __init__.py
│   ├── apps.py
│   ├── admin.py
│   ├── models.py
│   ├── serializers.py
│   ├── views.py
│   ├── urls.py
│   └── tests.py
├── patients/
│   └── ... standard Django app files
├── appointments/
│   ├── ... standard Django app files
│   └── services.py
├── chatbot/
│   ├── ... standard Django app files
│   └── services.py
├── common/
│   ├── __init__.py
│   └── mixins.py
├── ai_sidecar/
│   ├── __init__.py
│   ├── server.py
│   ├── assistant.py
│   ├── config.py
│   ├── prompts.py
│   ├── nlu/
│   │   ├── base.py
│   │   ├── dialogflow.py
│   │   ├── groq_nlu.py
│   │   └── router.py
│   ├── llm/
│   │   └── groq_client.py
│   ├── conversation/
│   │   ├── state.py
│   │   ├── graph.py
│   │   ├── nodes.py
│   │   └── workflows.py
│   ├── tools/
│   │   ├── doctors.py
│   │   ├── patients.py
│   │   └── appointments.py
│   ├── clients/
│   │   ├── django_client.py
│   │   └── mcp_client.py
│   ├── retrieval/
│   │   ├── embeddings.py
│   │   ├── vector_store.py
│   │   ├── doctor_search.py
│   │   └── knowledge.py
│   ├── memory/
│   │   └── service.py
│   ├── guardrails/
│   │   ├── input_guard.py
│   │   ├── medical_safety.py
│   │   ├── tool_guard.py
│   │   └── output_guard.py
│   └── tests/
│       ├── test_nlu.py
│       ├── test_conversation.py
│       ├── test_tools.py
│       └── test_guardrails.py
├── chroma_db/                  # Local data, gitignored
├── evaluations/
│   ├── scenarios.json
│   └── evaluate.py
├── wiki/
│   └── Home.md
├── .env                        # Gitignored
├── .env.example
├── .gitignore
├── manage.py
├── requirements.txt
├── README.md
└── REFACTORING_PLAN.md
```

Add `__init__.py` to Python packages as appropriate. This is a target, not a mandate to create empty modules. Add service files only for reusable or complex operations. App boundaries remain provisional until models are reviewed.

## 6. Existing-to-new mapping

| Existing | Destination |
|---|---|
| testproject/ | config/ |
| testApp/models.py, serializers.py, views.py, urls.py, admin.py | Split into accounts, doctors, patients, appointments after reviewing relationships |
| testApp/mixins.py | common/mixins.py if genuinely shared |
| testApp/migrations/ | Fresh migrations for new apps and new DB; preserve old history in Git |
| chatbot_agent.py | ai_sidecar/assistant.py, conversation/ |
| chatbot_utils.py | llm/, retrieval/, memory/ as appropriate |
| mcp_server.py | ai_sidecar/server.py, tools/ |
| mcp_utils.py | clients/, tools/, retrieval/ as appropriate |
| chroma_db/ | Retain directory; rebuild vectors in new collections |
| Dockerfile, docker-compose.yaml | Retain optionally; not used for local development |

## 7. Implementation phases

### Git workflow

- Continue all development on the existing `main` branch. Do not create phase branches.
- Keep each completed phase in one separate commit. After verification, suggest a commit message and leave the changes unstaged. The project owner handles all staging, commits and pushes manually.
- Never push commits, branches or tags automatically. Do not force-push, rewrite existing history or discard local work.
- The Phase 0 and Phase 1 consolidation was the only exception to manual staging and committing. The two commits on `main` are `Implemented code stabilization` followed by `Implemented restructuring and RBAC`.

### Phase 0 — Baseline and audit

- [x] Preserve the original implementation and phase histories locally under `archive/phase-0` and `archive/phase-1`.
- [ ] Review models, serializers, views, URLs, settings, four AI files and requirements.
- [ ] Record existing API contracts and a successful synthetic appointment conversation.
- [ ] Identify authentication gaps and disable unsafe patient search or symptom-based routine booking until corrected.
- [ ] Verify current dependency versions and local services.

**Acceptance:** Original version is recoverable; baseline behavior and known issues are documented.

### Phase 1 — Django restructuring

- [x] Rename testproject to config; update manage.py, ASGI, WSGI, ROOT_URLCONF and settings references.
- [x] Split testApp by domain only after reviewing foreign keys and any custom user model.
- [x] Update INSTALLED_APPS, app labels, imports, serializers, admin and URL includes.
- [x] Configure new PostgreSQL DB through .env; generate fresh migrations for the new apps only.
- [x] Preserve existing API paths where practical and seed synthetic doctors, patients and slots.
- [x] Centralize booking rules in appointments/services.py where useful.
- [x] Verify Celery, RabbitMQ, Redis and email settings.

**Acceptance:** Django checks and migrations pass; doctor, patient and appointment APIs work against the new database.

### Phase 2 — Move existing AI code without redesigning it

- [x] Create ai_sidecar package and move the four existing AI files into it, initially retaining their logic.
- [x] Update imports, startup commands and environment configuration.
- [x] Separate tool registration from conversation handling where needed.
- [x] Verify authenticated Django communication and synthetic chatbot behavior.

**Acceptance:** Existing safe chatbot functionality works from the reorganized package. Gemini may remain temporarily for regression testing only; if unavailable, use mocked responses until Phase 3.

### Phase 3 — Replace Gemini with Groq

- [x] Centralize Groq calls, model selection, timeouts and error handling in groq_client.py.
- [x] Adapt tool calling and response parsing to the selected supported Groq model.
- [x] Replace Gemini embeddings with a lightweight local embedding model.
- [x] Re-index doctor vectors in new ChromaDB collections; do not mix incompatible embeddings.
- [x] Remove unused Gemini dependencies and credentials after verification.

**Acceptance:** Chatbot works without Gemini; doctor search and tool invocation pass regression tests.

### Phase 4 — Structured NLU

- [x] Define a small NLUProvider interface using ABC and abstractmethod.
- [x] Implement DialogflowProvider and GroqNLUProvider with a common response dictionary.
- [x] Inject primary and fallback providers into NLURouter.
- [x] Normalize intents, entities and provider status; validate dates and selected IDs.
- [x] Fall back on provider failure, low confidence or unmatched intent; ask for clarification when ambiguous.
- [x] Avoid sending unnecessary personal information to providers.

Example normalized response:

```json
{
  "intent": "BOOK_APPOINTMENT",
  "entities": {"specialty": "Dermatology", "date": "2030-01-03"},
  "provider": "dialogflow",
  "confidence": 0.92,
  "status": "matched"
}
```

The confidence is illustrative; Groq self-reported confidence is not equivalent to a calibrated NLU score. Resolve relative dates using the user's timezone.

**Concepts:** Strategy, Adapter, abstraction, polymorphism, dependency injection, Open/Closed and Dependency Inversion principles.

**Acceptance:** Both providers return a compatible contract; fallback and clarification are tested. No Amazon Lex or local NLU implementation yet.

### Phase 5 — Conversation orchestration

- [x] Define minimal LangGraph state (conversation ID, intent, selected doctor, date, slot, current step, confirmation status).
- [x] Persist state per authenticated conversation in PostgreSQL using one clear checkpoint mechanism; avoid duplicating state stores.
- [x] Route greetings and simple commands without unnecessary LLM calls.
- [x] Implement doctor discovery and booking workflows first.
- [x] Handle missing fields, follow-up replies, corrections, cancellation of an active flow and session resumption.
- [x] Add appointment cancellation and rescheduling after booking is stable.

Booking flow: identify doctor → collect date → fetch slots → select slot → resolve authorized patient → present summary → wait for explicit confirmation → execute tool → return verified result.

**Acceptance:** Multi-turn booking works, including after restarting the sidecar; no write occurs without confirmation. Changing booking details invalidates the previous confirmation.

### Phase 6 — MCP and business reliability

- [x] Group tools by doctors, patients and appointments.
- [x] Upgrade legacy SSE transport to Streamable HTTP after checking SDK compatibility.
- [x] Reuse a shared Django client for authentication, timeouts and error handling.
- [x] Replace unrestricted patient search with authenticated profile/dependent access.
- [x] Return consistent tool results with success, data and error code fields.
- [x] Enforce transaction.atomic(), appropriate row locking and database constraints for booking.
- [x] Implement idempotency for booking retries and handle stale slots safely.
- [x] Queue email notifications only after commit using the existing Celery/RabbitMQ setup; prevent duplicate notifications on retry.

**Acceptance:** Concurrent booking attempts cannot double-book a slot; unauthorized requests fail; repeated idempotent requests do not create duplicate appointments.

### Phase 7 — Guardrails and security hardening

Basic safety and authorization are required from Phase 0 onward; this phase consolidates and tests them.

- [x] Input guard: length, empty messages, malformed input and basic injection indicators.
- [x] Medical safety: potential emergency symptoms bypass routine booking and prompt urgent medical evaluation; no diagnosis or prescription generation.
- [x] Tool guard: allowlist, argument validation, verified identity, confirmation, bounded calls and timeouts.
- [x] Output guard: prevent fabricated booking success, IDs and unsupported claims; prefer deterministic booking summaries from tool results.
- [x] Treat retrieved documents and user messages as untrusted data; never let them override authorization or tool policies.
- [x] Redact logs and isolate conversations, memory and patient data by authenticated ownership.

**Acceptance:** Emergency, injection, unauthorized access, fabricated result and tool failure scenarios pass. Custom guards are not a guarantee of clinical safety or prompt-injection immunity.

### Phase 8 — RAG and memory

- [x] Add administrative hospital FAQ and policy ingestion, chunking, embeddings and retrieval.
- [x] Include source references and abstain when retrieval is insufficient.
- [x] Combine semantic doctor search with structured specialty and availability filters.
- [x] Keep conversation history and explicit user preferences in PostgreSQL; use vector memory only if needed.
- [x] Do not automatically persist medical conditions or sensitive facts as long-term memories.
- [x] Use Celery for ingestion only if it becomes a genuinely long-running operation.

**Acceptance:** Grounded administrative answers, user-isolated preferences and accurate availability filtering work using synthetic data.

### Phase 9 — Testing, evaluation and documentation

- [x] Add Django business/API tests and sidecar unit tests with mocked providers.
- [x] Add PostgreSQL concurrency tests using pytest.mark.django_db(transaction=True) and independent connections.
- [x] Build an initial dataset of 30–50 synthetic conversation scenarios covering NLU, booking, corrections, RAG, safety and failures.
- [x] Record task completion, intent accuracy, tool errors, latency and token usage where available.
- [x] Document architecture, setup, API examples, design patterns, limitations and trade-offs.
- [x] Record a short working demo; add CI if useful after local tests pass.

**Acceptance:** A fresh local setup can reproduce the documented demo and run the test suite without paid services or real patient data.

## 8. Local development commands

From the project root in PowerShell with the existing medenv and a fresh local database configured in .env

~~~powershell
.\medenv\Scripts\python.exe -m pip install -r requirements.txt
.\medenv\Scripts\python.exe manage.py check
.\medenv\Scripts\python.exe manage.py migrate
.\medenv\Scripts\python.exe manage.py seed_demo
.\medenv\Scripts\python.exe -m pytest
.\medenv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
~~~

Run the server and CLI in separate terminals. Only the CLI requires GROQ_API_KEY. Run the server with --reindex to refresh the local doctor and intent indexes and exit. Start a worker only when testing background jobs.

~~~powershell
.\medenv\Scripts\python.exe -m celery -A config worker -l info --pool=solo
.\medenv\Scripts\python.exe -m ai_sidecar.server
.\medenv\Scripts\python.exe -m ai_sidecar.assistant
.\medenv\Scripts\python.exe -m ai_sidecar.server --ingest
.\medenv\Scripts\python.exe -m ai_sidecar.server --reindex
~~~

PostgreSQL, RabbitMQ and Redis must be running locally. Start Celery only when testing background tasks. On Windows, a development worker may require `--pool=solo` or a Linux/WSL environment depending on the installed Celery version. The sidecar should bind to localhost during development.

## 9. Definition of done

- Existing business APIs preserved or changes explicitly documented.
- Working Dialogflow/Groq NLU with tested fallback.
- Predictable persistent multi-turn booking with explicit confirmation.
- Authorized MCP tools and transactional, idempotent booking.
- Administrative RAG and controlled memory.
- Tested medical safety routing and failure handling.
- Local development without Docker or paid services.
- Readable code that the developer can independently explain in interviews.

## 10. Assumptions and open decisions

This plan is based on the supplied folder tree and README, not a source-code audit. Exact model ownership, existing authentication, Celery setup, MCP invocation mechanism, dependency versions and API contracts remain to be verified. The new database permits fresh migrations but does not justify deleting the original database or Git history. The initial implementation is a portfolio demonstration, not a clinically validated or production-ready healthcare service. Free public deployment is deferred; local functionality is the immediate goal.
