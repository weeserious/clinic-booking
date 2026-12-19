# Section 4: AI reflection

> DRAFT. Items marked [YOU] need your own answer. Only you know them. Delete this note before you submit.

## 1. What did I use AI for across the four sections?

I used Claude Code (Claude Opus 5.5) as a coding agent in my editor.

- **Section 1 (design):** I gave it the full brief. It proposed the data model, calculating slots from working hours, and using a partial unique index to stop double booking. It also wrote up the decisions and trade-offs in the README.
- **Section 2 (API):** it wrote the FastAPI code, the Alembic migration and the tests, then ran the tests on SQLite and on PostgreSQL in Docker, and ran the API in Docker and called every endpoint with curl.
- **Section 3 (deployment):** it wrote the Dockerfile, the GitHub Actions workflow and the Helm chart, following the same setup as my other apps on my k3s cluster.
- **Section 4:** it drafted the factual parts of this file from what happened in the session. [YOU] add anything else you used AI for.

## 2. One example where an AI suggestion improved my work

- **Prompt:** the assessment brief itself, pasted in full.
- **What it suggested:** not to rely only on a "check, then insert" in the code to stop double booking, because two requests at the same moment can both pass the check. It added a partial unique index, `(doctor_id, start_at) WHERE status = 'booked'`, so the database itself rejects the second booking. Cancelled rows stay for history but don't block the slot.
- **Why it was better:** it wrote a test that forces the race. Two threads both pass the code check and wait at a barrier, then both try to save. Exactly one booking goes through and the other gets `409 SLOT_TAKEN`. The test passes on PostgreSQL and on SQLite. A plain check would have looked right in a normal test and failed under real load.

[YOU] if you prefer another example from your own prompts, replace this one.

## 3. One example where AI output was wrong or incomplete, and how it was caught

There were three real ones in this session:

- **Broken generated migration.** Alembic's autogenerate wrote a migration that used `app.db.UTCDateTime` without importing it, and it would have crashed on a clean database. This was caught by reading the generated file before keeping it. The migration was rewritten by hand with plain `sa.DateTime(timezone=True)`, and `tests/test_migrations.py` was added. It runs the migration on an empty database and checks that the result matches the models exactly, so this can't slip through again.
- **A wrong test.** One test expected `OUTSIDE_WORKING_HOURS` for 07:30 on the test day. But the test clock is set to 07:00, so 07:30 is also within the 1-hour rule and the API correctly returned `TOO_SOON` first. The failing test run showed it. The code was right and the test case was moved to the next day.
- **Old dependency versions.** The first `requirements.txt` pinned versions from late 2024. This was noticed after the first install and they were updated to current releases before the first test run.

[YOU] if you caught something yourself while reviewing, add it here. That is the better answer for this question.

## 4. Two decisions I made without AI, and why I trusted my own judgment

1. [YOU]
2. [YOU]

Some ideas, only if they are true for you: choosing to host on your own k3s cluster instead of Render or Railway, keeping the repository private and sharing it with the reviewers, or how strict the cancel and reschedule rules should be.
