# Phase 0 baseline

The original implementation is preserved in commit fd7bedb. Use medenv\Scripts\python.exe for all Python commands. Copy .env.example only for a new installation and supply local credentials. Keep notifications disabled during local checks. RabbitMQ is the Celery broker and Redis provides the Django cache. No result backend is required.

## Authentication decision

Phase 0 keeps Django's built-in user active. The abstract User in testApp is a migration-free draft. In Phase 1 move it and UserManager into the approved accounts app, remove the abstract flag, install accounts and set AUTH_USER_MODEL to accounts.User **before** making the initial migrations for the new database. Create User in accounts' first migration. Keep historical migrations and the original database intact.

Email is the unique login identifier. Require a display name, use date_joined for account creation and keep email verification separate from staff permissions. Normalize email, hash passwords and save through the manager's database alias. Ordinary accounts default to PATIENT. Only trusted provisioning can select DOCTOR. Never accept role, staff flags, verification state or account ownership from public registration or chatbot arguments. Superuser creation requires SUPERADMIN and both Django privilege flags.

| Role | Permitted scope |
| --- | --- |
| SUPERADMIN | Manage accounts, provision doctors, maintain schedules and administer appointments across profiles. Requires staff and superuser flags. |
| DOCTOR | Manage own professional profile and availability. Read own schedule and only patient details required for assigned appointments. No general patient search or account management. |
| PATIENT | Read public doctors and availability, manage own profile and book or view own appointments. Cancellation and rescheduling follow the later workflow phase. |

Use a one-to-one relation to settings.AUTH_USER_MODEL from each of doctors.Doctor and patients.Patient. Provision exactly one matching profile with its user in a transaction. SUPERADMIN needs neither profile. Use the account for identity. Do not infer access from Patient.doctor. Preserve that legacy field until the Phase 1 schema review. Appointments link patient, doctor and slot. Doctors own availability and slots. Django enforces ownership and booking rules. Chatbot owns authenticated conversation access. The sidecar must never authorize a patient ID.

## Existing contracts

All five business endpoints support GET lists and POST creation. Success responses contain status, status_code, message and data. Validation failures use errors. Preserve the speciality spelling.

| Path | Current POST fields or behavior |
| --- | --- |
| /api/doctors/ | name, speciality, location, optional is_available |
| /api/availability/ | doctor, date, start_time, end_time, slot_duration in minutes. Creates slots. |
| /api/availability-slots/ | GET includes nested doctor_availability and doctor_name. The depth-based serializer makes the required relationship read-only. Direct POST needs repair in Phase 1. |
| /api/patients/ | name, doctor |
| /api/book-appointments/ | patient, doctor, slot |

Retain /api/api/token/refresh/ for compatibility. The internal user count requires a staff session. The unrelated books route has been retired. Patient and appointment endpoints are temporarily staff-only. The legacy APIs lack profile ownership and concurrent booking guarantees. Use synthetic local data only.

## Existing AI dependencies

chatbot_agent uses the FastMCP client with legacy SSE on port 8080, Gemini and chatbot_utils. Importing mcp_server initializes Chroma collections. mcp_utils wraps tool results. The server uses asyncpg SQL tied to testApp table names, including a direct booking insert. Keep patient lookup, symptom search and booking tools unregistered until safe authenticated replacements are ready. Do not use the legacy chat for real patient data. The future MCP_SERVER_URL is reserved for the later transport change. No provider calls are needed for Django checks.

## Local checks

Run from the project root in PowerShell. The tests use SimpleTestCase and require no application tables.

    .\medenv\Scripts\python.exe -m pip install -r requirements.txt
    .\medenv\Scripts\python.exe -m pip check
    .\medenv\Scripts\python.exe manage.py check
    .\medenv\Scripts\python.exe manage.py test testApp

Do not generate or apply migrations against the old database. The development secret is local. Replace any exposed Gmail app password at the provider before enabling mail.
