# Medical Appointment Assistant developer guide

[Local setup and demo](../readme.md) · [Conversation scenarios](../evaluations/scenarios.json) · [Recorded results](../evaluations/results.json) · [Replay](../evaluations/demo.html)

## Request lifecycle

~~~text
CLI or API client
  | patient JWT
  v
Django /api/chat/  <----> PostgreSQL (users, profiles, schedules, bookings, turns)
  | authenticated POST /internal/chat
  v
FastMCP sidecar on 127.0.0.1:8001
  |-- input checks and deterministic commands
  |-- Dialogflow ES -> Groq fallback for classification
  |-- LangGraph -> directory tools -> authenticated Django directory APIs
  |-- local MiniLM embeddings -> Chroma -> reviewed handbook passages
  v
Proposed checkpoint and reply -> Django verifies, applies and records the turn
  | transaction.on_commit
  v
RabbitMQ -> Celery shared task -> configured email backend
~~~

1. Django authenticates the caller with Simple JWT. Conversation lookups include the owner. Patients see their own records. Doctors manage their schedules and see assigned records. Superadmins provision accounts and manage records across profiles.
2. Django checks the message before contacting the sidecar. An emergency interrupts routine booking. Explicit preference commands run in Django. Routine graph requests include a UUID, checkpoint, message, patient eligibility, upcoming appointments and time preference. Neither the language model nor a tool argument selects the patient.
3. The sidecar interprets the turn, calls bounded tools, and proposes a next step. Graph nodes share the local tool implementations. Separate MCP clients use Streamable HTTP at `/mcp`. The internal service token alone cannot grant patient access. The trusted MCP client forwards the patient JWT in `X-User-Authorization` and sends `X-Confirmed-Turn` only after approval.
4. [Django verification](../chatbot/verification.py) checks candidate doctors, available slots, ownership and deterministic summaries. Handbook responses are rendered again in Django from their source ID. Only an explicit yes or confirm against a saved pending summary can trigger a chat write.
5. Network calls finish before Django locks the conversation row. Django checks the version again, applies the action and saves the checkpoint and history entry atomically. A slot correction invalidates the pending choice. A stale slot expires the approval. Version conflicts return 409.
6. [Booking services](../appointments/services.py) lock the target slot, check the schedule and enforce one active appointment per slot with a conditional database constraint. Cancelling releases the slot. Rescheduling retains the appointment ID. The previous booking stays intact if the move fails.

## API examples

Base URL for the following examples is `http://127.0.0.1:8000/api/`. Use `Content-Type: application/json` and, for protected routes, `Authorization: Bearer <access-token>`. The service token belongs only on trusted internal requests.

### Log in and continue a conversation

~~~http
POST /api/token/
Content-Type: application/json

{"email":"patient1@example.invalid","password":"<local demo password>"}
~~~

The response contains `access` and `refresh`. Send `{"refresh":"<refresh-token>"}` to `POST /api/token/refresh/` to renew access. The legacy `/api/api/token/refresh/` alias is also available.

~~~http
POST /api/chat/
Authorization: Bearer <access-token>
Content-Type: application/json

{"message":"book"}
~~~

Use the returned conversation UUID and version on each subsequent turn. The following is an example for a directory with several doctors.

~~~json
{"message":"1","conversation_id":"00000000-0000-4000-8000-000000000001","version":1}
~~~

Continue with `tomorrow`, a slot number and `confirm`. Each response includes `reply`, `step`, `confirmation`, `appointment_id`, `conversation_id` and `version`. A pending summary has no appointment ID. On a lost confirmation response, retry the same approved version before sending other turns. The immediately preceding confirmed result can be replayed. If a later turn has advanced the conversation, resume and review it before making a new choice.

### Direct booking

The direct business API is separate from the conversational confirmation flow. The authenticated patient submits IDs from the directory and availability endpoints. Only a superadmin may explicitly select a different patient. Replace the illustrative IDs and use a new key for each intended booking.

~~~http
POST /api/book-appointments/
Authorization: Bearer <access-token>
Idempotency-Key: demo-visit-001
Content-Type: application/json

{"doctor":1,"slot":2}
~~~

The optional key contains 1 to 128 visible ASCII characters without spaces. Repeating the same actor, key and normalized IDs returns the original 201 receipt, even after cancellation. Reusing a key with different valid IDs returns 409. Read the current booking list to check its latest state.

### Resources

| Route under /api/ | Read | Write |
|---|---|---|
| doctors/ | Public directory | Superadmin posts name, email, speciality, location and optional is_available |
| patients/ | Role-scoped profiles | Superadmin posts name, email and optional preferred doctor |
| patients/me/ | Authenticated patient's own profile | None |
| availability/ | Public schedules | Doctor for own schedule or superadmin posts doctor, date, start_time, end_time, slot_duration in minutes |
| availability-slots/ | Future, unbooked slots with nested schedule | Doctor or superadmin may fill a missing slot |
| book-appointments/ | Role-scoped list including cancelled records | Direct booking as above |
| book-appointments/mine/ | Patient's upcoming bookings | None |
| book-appointments/confirm/ | None | Patient posts conversation_id, version and explicit confirmation message for a pending summary |
| chat/&lt;uuid&gt;/history/ | Owner's saved turns in version order | None |
| preferences/ | Patient's preferred time | POST `{"period":"morning"}`, afternoon or evening. Use `{"period":null}` to clear |

Malformed requests return 400. An absent or invalid JWT normally returns 401. Forbidden actions return 403. Another owner's conversation returns 404. A conflict returns 409. Unavailable or unverifiable sidecar responses return 503. Do not infer success from a timeout.

## Intent routing

Configure an English Dialogflow ES agent with `DIALOGFLOW_PROJECT_ID` and application credentials outside Git if testing live classification. Set `GROQ_API_KEY` and `GROQ_MODEL` for optional fallback. These settings are consumed by the sidecar. Leave them blank for the provider-free demo described in the README. Never send real patient information. Redaction is best effort.

| Display name | Synthetic phrase | Expected fields |
|---|---|---|
| FIND_DOCTOR | Find dermatology in Demo Clinic | specialty, location |
| CHECK_AVAILABILITY | Show tomorrow's slots | date |
| SELECT_DOCTOR | The second doctor | doctor_index |
| SELECT_SLOT | The third time | slot_index |
| BOOK_APPOINTMENT | Arrange a booking | optional date |
| CANCEL_APPOINTMENT, RESCHEDULE_APPOINTMENT | Move my booking | action inferred from intent |
| GREETING, GENERAL_CONVERSATION, CONFIRM, DENY | Hello | no write authorization |

The router normalizes aliases, limits choices to offered IDs and resolves relative dates in `USER_TIMEZONE`. This week and next week are rolling seven-day windows. Displayed clinic times are UTC. A low Dialogflow score, missing configuration or provider failure can trigger fallback. The default confidence threshold is 0.70. Groq returns a structured intent and entities without calibrated confidence. Ambiguous or inconsistent choices request clarification.

## Retrieval and memory

- The [handbook](../ai_sidecar/retrieval/documents/) contains synthetic JSON sections with title, topics and text. Review the source before ingestion. Paragraphs are split into passages of up to 600 characters. The index uses model-specific collections and removes stale IDs during a refresh.
- Retrieval checks subject coverage and requires one relevant section and a matching passage among the top three with cosine similarity at least 0.35. Unsupported qualifiers or a missing index lead to abstention. Conservative matching can miss paraphrases. Chroma supplies identifiers. Verified source text supplies the answer.
- Semantic doctor search combines local ranking with current Django profiles, location, specialty, and available dates. With explicit specialty filters, the live directory can still supply matches if the index is empty. Refresh the index after a directory or model change.
- PostgreSQL stores one explicit time preference per patient account. It changes ordering within a day and preserves alternatives. Routine commands and verified replies appear in history. Other user inputs are replaced with `[private request]`. History can still contain appointment details. Historical vector memory is not used for preferences.

## Patterns and trade-offs

| Pattern or decision | Application and trade-off |
|---|---|
| Strategy and adapter | [Provider interface](../ai_sidecar/nlu/base.py) and [router](../ai_sidecar/nlu/router.py) normalize two provider contracts. Fallback can add latency. |
| State graph and dependency injection | [Graph construction](../ai_sidecar/conversation/graph.py) accepts tool functions. PostgreSQL owns the single checkpoint. Extra validation costs database reads. |
| Service layer and transactions | Django centralizes booking rules and row locks. PostgreSQL enforces the invariant even during concurrent requests. Contending clients may wait. |
| Durable receipts and deferred delivery | [Shared tasks](../appointments/tasks.py) publish after commit, check delivery state and skip obsolete revisions. A broker outage can leave notices pending. Run `retry_pending_notifications` after recovery. SMTP delivery can duplicate if the worker stops between acceptance and recording success. |
| Local retrieval and fixed templates | Source verification and deterministic summaries limit unsupported claims. The handbook and English safety rules have finite coverage. No clinical validation or prompt-injection immunity is implied. |

## Evaluating conversations

Run `.\medenv\Scripts\python.exe -m evaluations.evaluate --demo evaluations/demo.html` from the root. The [runner](../evaluations/evaluate.py) invokes pytest-django. Each case starts with a fresh synthetic seed inside a rolled-back test, authenticates a patient with a JWT and follows the response version across turns. DRF, LangGraph, the NLU router, guardrails, Django business services and PostgreSQL execute. In-process calls replace HTTP in the evaluation. Separate [loopback tests](../ai_sidecar/tests/test_sidecar.py) exercise Streamable HTTP, the CLI and a sidecar restart.

| Measure | Interpretation |
|---|---|
| Task completion | Passing cases divided by all scenario definitions. Checks include the final state, reply fragment, expected errors, active and cancelled rows and applicable doctor, time and receipt assertions. Correct refusal and recovery count as successful behavior. |
| Intent accuracy | Last observed intent against the labeled subset, including deterministic commands and scripted NLU responses. Missing predictions count as misses. This evaluates routing and normalization. Live provider accuracy requires an independent labeled study. |
| Tool errors | Nonempty error codes from observed doctor, slot and semantic search tool responses. Provider, index and sidecar failures are separate scenario outcomes. |
| Turn latency | Wall-clock milliseconds around a DRF chat request. Includes in-process routing and database work. Excludes seed setup, remote model inference and external network latency. Median and nearest-rank p95 vary by machine. |
| Token usage | JSON null because the scripted providers return no token counts. No token estimate or live billing is involved. |

The [dataset](../evaluations/scenarios.json) covers NLU, booking, corrections, administrative questions, preferences, safety and failures. To extend it, add a unique scenario with messages and expected outcomes. Supply independent provider responses in [the harness](../evaluations/test_scenarios.py) for new language examples. The report excludes message bodies. The HTML replay includes only the designated synthetic demo. Its 4.2-second steps are for readability.

### Troubleshooting

- **Database creation denied**. Check the development role's test database creation permission. Do not run two pytest processes against the same test database. Use PostgreSQL for row-lock tests.
- **401 or 403**. Refresh the patient JWT. Check that the service token matches in both processes and restart them after configuration changes.
- **No slots**. Run `seed_demo` again for tomorrow. A repeated seed preserves taken slots. Check that the doctor is active, the schedule is in the future and the date is interpreted in UTC.
- **No handbook answer**. Review the relevant topic, cached embedding model and Chroma path. Rebuild the handbook with `--ingest`. For directory ranking run `--reindex` with Django available.
- **Local HTTP errors**. Check loopback ports 8000 and 8001, Redis connectivity and allowed hosts. Test servers bind temporary loopback ports. A live SMTP account is unnecessary.

Maintained by Nipunlal2000.
