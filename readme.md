# 🏥 AI-Powered Medical Appointment Assistant

## Local Django backend

The active Django project lives in **config**. The original chatbot overview below describes the earlier prototype. Patient search and booking through MCP remain disabled. Use the Django APIs for synthetic data. See [the refactoring plan](REFACTORING_PLAN.md) for the remaining phases.

Use the existing medenv. For a fresh checkout, configure a local .env from .env.example, supply a unique SECRET_KEY and credentials, and create a new PostgreSQL database named medical_assistant_phase1. Leave the old database untouched. Start Redis for throttling and RabbitMQ for Celery. Email defaults to disabled.

~~~powershell
.\medenv\Scripts\python.exe -m pip install -r requirements.txt
.\medenv\Scripts\python.exe manage.py check
.\medenv\Scripts\python.exe manage.py migrate
.\medenv\Scripts\python.exe manage.py seed_demo
.\medenv\Scripts\python.exe -m pytest
.\medenv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
~~~

The seed command creates three synthetic doctors and patients, with four slots per doctor for tomorrow in UTC. Repeating it on the same day preserves existing schedules. Demo and API-provisioned accounts start with unusable passwords. Use the interactive commands below to set a local password for a demo patient or create a superadmin. pytest-django uses a separate PostgreSQL test database and requires permission to create it.

~~~powershell
.\medenv\Scripts\python.exe manage.py changepassword patient1@example.invalid
.\medenv\Scripts\python.exe manage.py createsuperuser
~~~

POST email and password to **/api/token/** and send the access token as a Bearer token. Both /api/token/refresh/ and /api/api/token/refresh/ accept a refresh token.

| API | GET | POST |
| --- | --- | --- |
| /api/doctors/ | Public directory | Superadmin supplies name, email, speciality, location and optional is_available |
| /api/patients/ | Own profile, assigned patients for doctors, all for superadmins | Superadmin supplies name, email and optional preferred doctor ID |
| /api/availability/ | Public schedules | Doctor for own schedule or superadmin supplies doctor, date, start_time, end_time and slot_duration in minutes |
| /api/availability-slots/ | Future unbooked slots with nested doctor_availability | Doctor or superadmin can fill a missing slot using doctor_availability ID, start_time and end_time |
| /api/book-appointments/ | Own bookings, assigned bookings for doctors, all for superadmins | Patient supplies doctor and slot IDs. Only superadmins can select a different patient ID |

Schedules must comprise whole slots. An optional preferred doctor grants no access. The authenticated patient identity determines ownership. The chatbot app reserves the conversation boundary for later phases.

---

## Phase 4 sidecar

Run the commands below in three PowerShell terminals from the project root after the setup above. Configure a unique nonempty INTERNAL_API_TOKEN in the local .env. Django, FastMCP and the CLI share this local service credential. Keep it out of code and chat messages.

~~~powershell
.\medenv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
.\medenv\Scripts\python.exe -m ai_sidecar.server
.\medenv\Scripts\python.exe -m ai_sidecar.assistant
~~~

The CLI reads GROQ_API_KEY and GROQ_MODEL from .env. The default model is openai/gpt-oss-20b. Check [Groq free limits](https://console.groq.com/docs/rate-limits) and [tool support](https://console.groq.com/docs/tool-use/overview) before changing models. Use synthetic data only. The assistant sends structured selections and directory results to Groq for response generation. Groq also receives the minimized turn text when NLU fallback is needed. The server and indexing command work without a Groq key.

MCP_SERVER_URL defaults to http://127.0.0.1:8001/mcp using the existing SSE transport. DJANGO_API_URL defaults to http://127.0.0.1:8000/api/. Both addresses must be local. The service token permits read-only directory access through internal/doctors/ and internal/availability-slots/. It grants no Django patient or booking access.

Try “Find a dermatologist” followed by “Show tomorrow's slots” after seeding. Type “exit” to quit. The CLI exposes only doctor and slot lookup to the model. The existing vector and shared memory tools remain available to trusted local MCP clients for synthetic tests only. The MCP server uses local CPU embeddings for doctor profiles, sample intents and demo memory. Symptom-based search remains disabled for chat.

### Dialogflow ES and Groq intent routing

Use an English Dialogflow **ES** agent in the global region. Set DIALOGFLOW_PROJECT_ID and provide Application Default Credentials or set GOOGLE_APPLICATION_CREDENTIALS to a service-account JSON path outside Git. The account needs permission to detect intents. Keep billing disabled and review [Dialogflow ES quotas](https://cloud.google.com/dialogflow/quotas) before live use. The CLI still needs GROQ_API_KEY for responses. Missing Dialogflow configuration selects Groq for classification.

Configure intent display names and parameters to match this contract. Add representative synthetic training phrases in the ES console. No webhook or write action is required.

| Intent | Sample phrase | Parameters |
| --- | --- | --- |
| FIND_DOCTOR | Find dermatology in Chennai | specialty, location |
| CHECK_AVAILABILITY | Show slots tomorrow | date using @sys.date |
| SELECT_DOCTOR | The second doctor | doctor_index using @sys.ordinal |
| SELECT_SLOT | The first slot | slot_index using @sys.ordinal |
| BOOK_APPOINTMENT, CANCEL_APPOINTMENT, RESCHEDULE_APPOINTMENT | Book an appointment | Recognition only |
| GREETING, GENERAL_CONVERSATION, CONFIRM, DENY | Hello | None |

The CLI uses one opaque ES session per conversation. It masks common contact details and labeled identifiers before classification. This is best-effort filtering. Use synthetic data only. No patient records or past conversation messages are included in classification calls.

Set USER_TIMEZONE to an IANA zone such as Asia/Kolkata. It defaults to UTC. Relative dates resolve to calendar days in that zone. Django schedules still use the configured clinic clock. A single day is YYYY-MM-DD. This week and next week preserve the existing rolling seven-day window. Doctor and slot IDs must belong to the current result lists. Indexes start at one.

NLU_MIN_CONFIDENCE defaults to 0.70. A lower Dialogflow score, fallback intent, missing project or request failure triggers Groq JSON classification. Groq confidence is always null. Competing choices and invalid dates or selections trigger clarification. If both services are unavailable, the CLI reports the outage. The CLI only permits directory reads.

~~~powershell
.\medenv\Scripts\python.exe -m pytest ai_sidecar/tests/test_nlu.py -q
~~~

### Local vectors

With Django running, refresh the doctor and intent indexes after changing the directory or EMBEDDING_MODEL.

~~~powershell
.\medenv\Scripts\python.exe -m ai_sidecar.server --reindex
~~~

The first embedding run downloads the all-MiniLM-L6-v2 weights into the Hugging Face cache. After caching, set $env:HF_HUB_OFFLINE="1" in PowerShell for fully offline inference. Use --seed instead of --reindex to refresh and then serve. Model-specific Chroma collections keep previous vectors intact. Memory is stored separately and is never imported from an older model.

For a regression run without a provider key, use the pytest command below. It exercises both local servers and a scripted Groq conversation against the isolated PostgreSQL test database.

~~~powershell
.\medenv\Scripts\python.exe -m pytest ai_sidecar/tests -q
~~~

## Historical prototype

An intelligent medical appointment booking system built using **Django**, **FastMCP**, **Google Gemini**, **ChromaDB**, and **PostgreSQL**.

This project was created as an exploration into **Agentic AI**, **Model Context Protocol (MCP)**, semantic search, memory systems, and AI-assisted healthcare workflows.

The application combines a traditional Django backend with a dedicated AI sidecar service powered by FastMCP, enabling natural language interactions for doctor discovery, appointment booking, patient lookup, and conversational memory management.

---

# 🚀 Project Overview

Traditional healthcare applications require users to manually search for doctors, browse schedules, and fill multiple forms before booking appointments.

This project introduces an AI assistant capable of understanding natural language requests such as:

> "I have chest pain."

> "Find me a heart specialist."

> "Book an appointment tomorrow."

> "Show available slots for Dr. John."

The assistant can:

* Understand symptoms
* Identify the appropriate medical specialty
* Recommend available doctors
* Search patients
* Retrieve appointment slots
* Book appointments
* Remember useful user preferences

---

# 🧠 Key Concepts Implemented

## 1. Model Context Protocol (MCP)

This was my first implementation using MCP.

The FastMCP server acts as a tool execution layer that exposes business capabilities as AI-callable tools.

Examples:

* semantic_search_doctors
* get_doctors
* search_patients
* get_patient
* get_available_slots
* book_appointment
* save_memory
* recall_memory

Instead of giving the LLM direct database access, all actions are routed through MCP tools, creating a safer and more structured architecture.

---

## 2. Sidecar Architecture

The system follows a Sidecar AI pattern.

```text
+------------------+
| Django Backend   |
| Business Logic   |
+--------+---------+
         |
         |
         v
+------------------+
| PostgreSQL       |
+------------------+

         ^
         |
         |
+------------------+
| FastMCP Sidecar  |
| Tool Layer       |
+--------+---------+
         |
         |
         v
+------------------+
| Gemini Agent     |
+------------------+
```

### Why Sidecar?

Keeping the AI layer separate from Django provides:

* Loose coupling
* Independent scaling
* Easier experimentation
* Cleaner AI integrations
* Safer tool execution

The Django application remains the source of truth while FastMCP acts as the AI orchestration layer.

---

## 3. Agentic AI Workflow

The chatbot operates as an AI agent capable of:

### Reasoning

Understanding user intent from natural language.

Example:

```text
User:
"My heart hurts."
```

The agent determines that:

```text
Intent = Find Doctor
Speciality = Cardiology
```

---

### Tool Selection

The model dynamically decides which MCP tool should be executed.

Example:

```text
semantic_search_doctors()
```

---

### State Management

The chatbot maintains conversation state:

```python
{
    "intent": None,
    "doctor_id": None,
    "doctor_name": None,
    "appointment_date": None,
    "slot_id": None,
    "patient_id": None
}
```

This allows the agent to collect information across multiple user messages before completing a task.

---

### Multi-Step Planning

Example booking flow:

```text
User:
Book an appointment.
```

Agent plan:

1. Identify doctor
2. Identify patient
3. Ask for date
4. Retrieve slots
5. Select slot
6. Book appointment

The agent gathers missing information step-by-step before executing the final booking action.

---

# 🔍 Semantic Doctor Discovery

Instead of relying on exact keyword matching, doctor discovery uses embeddings.

## Workflow

Doctor profiles are converted into vector embeddings using:

```text
Gemini Embedding Model
```

Stored inside:

```text
ChromaDB
```

When a user describes symptoms:

```text
"I have chest pain."
```

The symptom description is embedded and compared against stored doctor vectors.

The most relevant specialty is selected automatically.

---

# 🧠 Long-Term Memory System

The project includes a basic semantic memory implementation.

## Save Memory

Stores important user facts:

* Chronic conditions
* Preferred doctors
* Preferred appointment times

Tool:

```text
save_memory()
```

---

## Recall Memory

Retrieves semantically related memories.

Tool:

```text
recall_memory()
```

Memory retrieval is vector-based rather than keyword-based.

---

# 🏗 Technology Stack

## Backend

* Django
* Django ORM
* PostgreSQL

## AI Layer

* Google Gemini 2.5 Flash
* Gemini Embeddings

## Agent Framework

* FastMCP
* MCP Tools

## Vector Database

* ChromaDB

## Communication

* MCP SSE Transport

---

# 📂 Project Architecture

```text
project/
│
├── Django Backend
│   ├── Models
│   ├── APIs Views
│   ├── Serializers
│   ├── urls
│   └── PostgreSQL
│
├── FastMCP Sidecar
│   ├── Tool Registry
│   ├── Memory Tools
│   ├── Doctor Search Tools
│   ├── Appointment Tools
│   └── ChromaDB Integration
│
├── Gemini Agent
│   ├── Function Calling
│   ├── Planning
│   ├── Tool Selection
│   └── Conversation Management
│
└── ChromaDB
    ├── Doctor Vectors
    ├── Intent Vectors
    └── Memory Vectors
```

---

# ⚙ Available MCP Tools

| Tool                    | Description                          |
| ----------------------- | ------------------------------------ |
| semantic_search_doctors | Find doctors using symptom semantics |
| get_doctors             | Retrieve doctors by filters          |
| search_patients         | Search patient records               |
| get_patient             | Retrieve patient details             |
| get_available_slots     | Fetch appointment availability       |
| book_appointment        | Book appointment                     |
| save_memory             | Store conversation memories          |
| recall_memory           | Retrieve memories                    |

---

# 💡 Example Conversation

### Doctor Discovery

```text
User:
I have chest pain.
```

```text
AI:
I found the following cardiologists available.
Would you like to book an appointment?
```

---

### Slot Retrieval

```text
User:
Tomorrow.
```

```text
AI:
Available slots:

1. 10:00 AM
2. 10:30 AM
3. 11:00 AM
```

---

### Booking

```text
User:
Book the first slot.
```

```text
AI:
Appointment booked successfully.
```

---

# 🔒 Safety Considerations

The AI agent:

* Never generates SQL queries
* Never fabricates IDs
* Relies exclusively on MCP tool outputs
* Validates doctor existence
* Validates patient existence
* Validates slot ownership
* Prevents double booking

This keeps business logic under backend control rather than the LLM.

---

# 📈 Future Improvements

Planned enhancements:

* Appointment cancellation
* Appointment rescheduling
* Multi-patient context management
* Doctor recommendation ranking
* RAG-based medical knowledge assistant
* Authentication-aware memory
* Multi-agent orchestration
* Voice-enabled consultations

---

# 🎯 What I Learned

This project was my first hands-on implementation of:

* Model Context Protocol (MCP)
* Agentic AI workflows
* AI tool calling
* Semantic search
* Vector databases
* Long-term memory systems
* Sidecar architecture patterns

A major takeaway was understanding how LLMs can act as orchestrators while business logic remains securely controlled through MCP tools and backend services.

The result is a practical AI-powered healthcare assistant capable of reasoning, planning, retrieving information, and executing actions through structured tool usage.
