# Clinic Booking API

A REST API for a small clinic with 5 doctors. Patients can see a doctor's free 30-minute slots for a day, book one, cancel it with a reason, or move it to another slot.

Built with Python 3.12, FastAPI, SQLAlchemy 2, Alembic and PostgreSQL.

- Booking site: https://clinic-booking.elkardev.co.ke
- API reference: https://clinic-booking.elkardev.co.ke/docs
- Health check: https://clinic-booking.elkardev.co.ke/health

The live site has 5 doctors and 3 patients (ids 1 to 3) loaded. You can book from the web page, or call the API using the `curl` examples on `/docs`.

![Booking site](docs/screenshots/home.png)

---

## 1. System design

### Components

```
 client ──HTTPS──> Cloudflare ──> Traefik ingress ──> FastAPI app ──> PostgreSQL
                                   (rate limit)        (1 pod)         (1 pod, own disk)
```

Inside the app the code is split by job:

| Folder / file | What it does |
|---|---|
| `app/routers/` | HTTP layer only: reads the request, calls the service, shapes the response |
| `app/services/booking.py` | All booking rules: availability, book, cancel, reschedule |
| `app/services/slots.py` | Pure functions that turn working hours into 30-minute slots. No database, easy to test |
| `app/models.py` | Database tables and constraints |
| `app/schemas.py` | Request and response shapes (Pydantic) |
| `app/errors.py` | Error types and the single JSON error format |
| `migrations/` | Alembic migrations. The app never creates tables on its own |
| `app/seed.py` | Loads the 5 doctors and 3 demo patients, only into an empty database |
| `app/web/` | The booking web page: routes, Jinja2 templates, one stylesheet and four photos |

### The booking web page

The brief only asks for an API, but a clinic's patients won't call an API, so the same app also serves a small booking site at `/`. Patients pick a doctor, pick a day and a free time, and book with their name and phone number. From "My appointments" they can move or cancel a booking.

- **Server-rendered, with no JavaScript of its own.** Every step is a normal link or form post, rendered by FastAPI with Jinja2. Styling is Bootstrap 4.3 from its CDN (pinned with a subresource integrity hash) plus one stylesheet. This keeps it fast on a slow phone connection and means there is no second app to build or deploy.
- **It calls the same `BookingService` as the API.** Every rule (working hours, 1-hour lead time, double booking, cancel and reschedule checks) is enforced in one place, so the site and the API can never disagree.
- **No passwords.** A patient is identified by name and phone number. On first booking they are registered; later they find their appointments by entering the same name and phone. The browser remembers them in a signed session cookie (`itsdangerous`, secret from `CLINIC_SECRET_KEY`, `Secure` and `SameSite=Lax` in production). A patient can only see, move or cancel their own appointments. For a real clinic I would add a one-time code sent by SMS before showing someone's bookings.
- **The day picker opens on the first day with free times**, not on today, so a patient visiting in the evening doesn't land on an empty day.
- **Opening hours are calculated from the doctors' working hours**, so they can't drift out of date.

| | |
|---|---|
| ![Choose a time](docs/screenshots/choose-time.png) | ![Confirm](docs/screenshots/confirm.png) |
| ![My appointments](docs/screenshots/my-appointments.png) | ![Cancel](docs/screenshots/cancel.png) |
| ![Find my appointments](docs/screenshots/find.png) | ![Phone](docs/screenshots/mobile-choose-time.png) |

### The API reference page

FastAPI's built-in Swagger UI and ReDoc are switched off. `/docs` is a reference page of my own, server-rendered in the same style as the booking site. It is built at request time from the app's OpenAPI schema, so it can't fall out of step with the code:

- each endpoint shows its method, path, parameters, body fields with their limits (for example "3–500 characters"), the response model and every error code it can return
- the error codes come from `responses=documented(...)` on each route, which also puts them in `/openapi.json`
- every endpoint has a `curl` example with a real future date, and GET examples are links that open the live JSON
- `/openapi.json` is still there for client generators and tools like Postman

![API reference](docs/screenshots/api-reference.png)

Photos are from [Unsplash](https://unsplash.com/license) and stored in the repository, so the site does not depend on their servers.

### Data model

| Table | Main columns | Notes |
|---|---|---|
| `doctors` | id, name, specialty | |
| `working_hours` | doctor_id, weekday (0 = Monday), start_time, end_time | A doctor can have more than one block per day, which is how a lunch break works |
| `patients` | id, name, phone (unique), email | |
| `appointments` | doctor_id, patient_id, start_at, end_at, status (`booked` / `cancelled`), reason, cancel_reason, cancelled_at, created_at, updated_at | Times stored in UTC |

Slots are **not stored**. They are worked out from `working_hours` each time:

```
free slots = every 30-min step inside the doctor's working blocks for that weekday
           - slots that already have a booked appointment
           - slots that start less than 1 hour from now
```

### Key decisions

1. **Slots are calculated, not stored as rows.** A slot table would need to be filled in ahead of time and kept in step whenever working hours change. Calculating them is cheap (a doctor has at most about 20 slots a day) and there is nothing to keep in sync. The cost is that time off and public holidays need their own table later (see "Growing" below).

2. **The database stops double booking, not only the code.** There is a partial unique index on `(doctor_id, start_at) WHERE status = 'booked'`. The service checks first so it can return a clear message, but two requests that arrive at the same moment can both pass that check. The index makes sure only one of them is saved, and the other gets a `409 SLOT_TAKEN`. There is a test that forces this race with two threads, and it passes on both SQLite and PostgreSQL.

3. **Cancelling keeps the row.** The status changes to `cancelled` and the reason and time are saved. Because the unique index only covers `booked` rows, the slot is free again straight away, and the history is kept.

4. **Rescheduling moves the same appointment.** The id stays the same and only `start_at` / `end_at` change. The new slot goes through exactly the same checks as a new booking, and the old slot frees up as soon as the row moves. Changing to a different doctor counts as cancel and book again, because it is really a different appointment.

5. **Times.** Everything is stored in UTC. Responses use clinic time (`Africa/Nairobi`, `+03:00`). If a request sends a time without an offset, for example `2027-01-04T09:00:00`, it is read as clinic time, since that is what a patient at a Nairobi clinic means.

6. **Sync SQLAlchemy, not async.** For a 5-doctor clinic this is plenty, and the code is simpler. FastAPI runs sync endpoints in a thread pool.

7. **PostgreSQL in production, SQLite allowed for a quick local run.** The partial unique index works on both. CI runs the full test suite on both.

8. **Cancel and reschedule lock the row** (`SELECT ... FOR UPDATE` on PostgreSQL), so two changes to the same appointment at the same time cannot overwrite each other.

### Choices I made where the brief was not specific

| Question | What I decided |
|---|---|
| Can a patient have two appointments at the same time with different doctors? | No. Returns `409 PATIENT_BUSY`. Backed by a second partial unique index on `(patient_id, start_at)` |
| Can you cancel or reschedule an appointment that has already started? | No. Returns `409 APPOINTMENT_STARTED` |
| Is a cancel reason required? | Yes, 3 to 500 characters. The brief says "cancel with a reason" |
| Rescheduling to the same time | `422 SAME_SLOT` |
| A time like 09:15 | `422 SLOT_NOT_ALIGNED`. Bookings must start on a slot from the availability list |
| Availability for a past date or a day off | `200` with an empty `slots` list, not an error |
| The 1-hour rule (bonus) | Applies to booking and rescheduling, and those slots are left out of availability too. Set by `CLINIC_MIN_LEAD_MINUTES` (default 60) |
| Login | Out of scope. `patient_id` is sent in the body. In a real system the patient would come from a login token and staff would have their own roles |
| Managing doctors and their hours | Out of scope. They are loaded by the seed script. There are read endpoints (`GET /doctors`, `GET /doctors/{id}`) |
| Upcoming appointments (bonus) | Only `booked` appointments that have not started yet, earliest first |

### Trade-offs

- **No appointment history table.** After a reschedule the old time is not kept. That is fine for now. An `appointment_events` table would be the next step if the clinic needs an audit trail.
- **One slot length for the whole clinic** (`CLINIC_SLOT_MINUTES`). Per-doctor slot lengths would mean a column on `doctors`, and the patient overlap check would then rely on the range query instead of the index.
- **The patient index assumes slots line up across doctors.** All seed hours start on :00 or :30, so the same start time means the same slot. The service also runs a proper overlap query (`start < other_end AND end > other_start`), so odd hours are still handled in the normal path.

### Growing

- **More doctors:** nothing to change.
- **More traffic:** the app holds no state, so more replicas can run behind the ingress. The unique indexes keep bookings correct with any number of replicas.
- **Time off and holidays:** add a `time_off(doctor_id, start_at, end_at)` table and remove those slots in `available_slots`.
- **More branches:** add a `clinics` table with its own time zone, and link doctors to it.
- **Reminders (SMS or email):** write an event when an appointment is booked or changed, and let a background worker send messages, so the API stays fast.

---

## 2. API

| Method | Path | What it does |
|---|---|---|
| `GET` | `/doctors` | List doctors with their working hours |
| `GET` | `/doctors/{id}` | One doctor |
| `GET` | `/doctors/{id}/availability?date=YYYY-MM-DD` | Free 30-minute slots for that day |
| `POST` | `/appointments` | Book a slot |
| `GET` | `/appointments/{id}` | One appointment |
| `PATCH` | `/appointments/{id}/cancel` | Cancel with a reason |
| `PATCH` | `/appointments/{id}/reschedule` | Move to a new slot |
| `POST` | `/patients` | Register a patient |
| `GET` | `/patients/{id}` | One patient |
| `GET` | `/patients/{id}/appointments` | Upcoming appointments, earliest first (bonus) |
| `GET` | `/health` | Database check and running version |

### Example

```bash
curl "https://clinic-booking.elkardev.co.ke/doctors/1/availability?date=2027-01-04"

curl -X POST https://clinic-booking.elkardev.co.ke/appointments \
  -H "Content-Type: application/json" \
  -d '{"doctor_id": 1, "patient_id": 1, "start_at": "2027-01-04T09:00:00+03:00", "reason": "Check-up"}'

curl -X PATCH https://clinic-booking.elkardev.co.ke/appointments/1/reschedule \
  -H "Content-Type: application/json" -d '{"start_at": "2027-01-04T10:30:00+03:00"}'

curl -X PATCH https://clinic-booking.elkardev.co.ke/appointments/1/cancel \
  -H "Content-Type: application/json" -d '{"reason": "Feeling better"}'
```

### Errors

Every error has the same shape:

```json
{ "error": { "code": "SLOT_TAKEN", "message": "That slot is already booked." } }
```

Body validation errors also list the fields: `"fields": [{"field": "start_at", "message": "..."}]`.

| Status | Code | When |
|---|---|---|
| 404 | `DOCTOR_NOT_FOUND`, `PATIENT_NOT_FOUND`, `APPOINTMENT_NOT_FOUND` | Unknown id |
| 409 | `SLOT_TAKEN` | Someone else has that slot |
| 409 | `PATIENT_BUSY` | The patient already has an appointment at that time |
| 409 | `ALREADY_CANCELLED` | Cancelling twice |
| 409 | `APPOINTMENT_CANCELLED` | Rescheduling a cancelled appointment |
| 409 | `APPOINTMENT_STARTED` | Changing an appointment that has already started |
| 409 | `PATIENT_EXISTS` | Registering a phone number that is already used |
| 422 | `SLOT_IN_PAST` | Time is in the past |
| 422 | `TOO_SOON` | Less than 1 hour from now |
| 422 | `OUTSIDE_WORKING_HOURS` | Doctor is not working then |
| 422 | `SLOT_NOT_ALIGNED` | Not on a 30-minute slot (for example 09:15) |
| 422 | `SAME_SLOT` | Rescheduling to the time it already has |
| 422 | `VALIDATION_ERROR` | Missing or badly formed fields |

I used 409 when the request is fine but clashes with the current state of the data, and 422 when the requested time itself can never be valid.

---

## Running it locally

### With Docker (PostgreSQL)

```bash
docker compose up --build
```

The site is on http://localhost:8000 and the API reference on http://localhost:8000/docs. If port 8000 is taken, run `API_PORT=8098 docker compose up --build`. On start the container runs the migrations, loads the seed data if the database is empty, then starts uvicorn.

### Without Docker (SQLite)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

### Tests

```bash
pytest                                   # SQLite
TEST_DATABASE_URL=postgresql+psycopg://clinic:clinic@localhost:5432/clinic_test pytest
ruff check . && ruff format --check .
```

There are 58 tests. The clock is fixed in the tests (Monday 4 January 2027, 07:00 Nairobi time), so the results don't depend on the day you run them.

- `tests/test_slots.py`: slot generation from working hours.
- `tests/test_booking.py`: every rule for book, availability, cancel, reschedule and the patient list, through the HTTP API.
- `tests/test_concurrency.py`: the database index blocks a second booking, cancelled rows don't block, and two threads racing for one slot end with exactly one booking.
- `tests/test_migrations.py`: the migration builds the same schema as the models, and downgrades cleanly.
- `tests/test_web.py`: the API reference page and the booking site, from choosing a time to booking, finding, moving and cancelling, including that one patient cannot touch another's appointment.

### Settings

| Variable | Default |
|---|---|
| `CLINIC_DATABASE_URL` | `sqlite:///./clinic.db` |
| `CLINIC_TIMEZONE` | `Africa/Nairobi` |
| `CLINIC_SLOT_MINUTES` | `30` |
| `CLINIC_MIN_LEAD_MINUTES` | `60` |
| `CLINIC_SEED_DEMO_DATA` | `true` (Docker start script only) |
| `CLINIC_SECRET_KEY` | `dev-only-change-me`. Signs the web session cookie; set a long random value in production |
| `CLINIC_SECURE_COOKIES` | `false`. Set to `true` behind HTTPS |

---

## 3. Deployment and CI/CD

### Where it runs

The API runs on a single-node Kubernetes cluster (k3s) on a Contabo VPS, behind Cloudflare. Traefik handles the ingress and cert-manager provides the TLS certificate. Argo CD deploys from a separate GitOps repository that holds a Helm chart for this app: the app, its own PostgreSQL with a persistent disk, the ingress, a rate limit and an uptime probe.

The image runs as a non-root user with a read-only filesystem. The database password is in a Kubernetes secret and is not in git.

### Pipeline (GitHub Actions, `.github/workflows/ci.yml`)

**On every pull request:**

1. `ruff check` and `ruff format --check`.
2. The full test suite twice, once on PostgreSQL 17 (a service container) and once on SQLite.

**When a pull request is merged into `main`** (a push to `main`):

1. The same tests run again on the merged code.
2. If they pass, the `deploy` job builds the Docker image, tags it with the commit SHA and pushes it to GitHub Container Registry.
3. The job commits the new image tag into the GitOps repository, using a deploy key that can only write to that one repository.
4. Argo CD sees the change and rolls out the new version. On start the container runs `alembic upgrade head` first.
5. The job polls `/health` until it reports the new commit SHA, and fails if that does not happen within 10 minutes. So a green deploy means the new code is serving traffic, not only that an image was pushed.

`main` is the only branch that deploys. The `deploy` job never runs for pull requests, so PR code never touches the registry or the GitOps repository.

`main` is protected: a pull request can only be merged once `test (postgres)` and `test (sqlite)` have passed on the latest code from `main`. The `deploy` job also depends on the tests (`needs: test`), so the merged result is tested again before it ships.

### Deploys without downtime

The app runs as a rolling update. Kubernetes starts the new pod first and only sends it traffic once `/health` answers. Then it gives the old pod 5 seconds to drop out of the load balancer before stopping it, and uvicorn finishes any requests still in flight. The health check stays on the whole time a new version goes out.

This has one rule for the future: for a short time the old and new versions run side by side on the same database, because the new pod runs its migrations at start. So migrations must work with the code that is already running. For example, add a column in one release and only remove the old one in a later release.

PostgreSQL itself is not rolled this way. Its disk can only be attached to one pod at a time, so a database restart does cause a short outage. Removing that would need a managed database or a replicated Postgres setup, which is more than a 5-doctor clinic needs today.
