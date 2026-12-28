# API design, on hold

**Do not build this unless the user asks for Phase 9.** It exists so that a later backend matches the rest of the system.

## Agree first
1. Who calls it: a website, a mobile app or another school system?
2. How many people and how many sheets a day?
3. Where will it run, and who manages that server? **Answered (user, 2026-12-29):** a free Hugging Face Space, managed by the user. Phase 9 is on hold until 2027-01-01.
4. How do users log in?
5. Is storing student data there permitted?

## Endpoints

| Method and path | Purpose | Success |
|---|---|---|
| `POST /v1/sheets` | Upload one sheet | `202` with a job ID |
| `POST /v1/batches` | Upload many | `202` with a job ID |
| `GET /v1/jobs/{id}` | Progress and resulting sheet IDs | `200` |
| `GET /v1/records` | List, filter by status, paged | `200` |
| `GET /v1/records/{id}` | One full record | `200` |
| `PATCH /v1/records/{id}` | Correct fields | `200` |
| `DELETE /v1/records/{id}` | Delete a record and its images | `204` |
| `GET /v1/export` | CSV, JSON or XLSX | `200` |
| `GET /health` | Service is up and models are loaded | `200` |

Records use the same JSON as `MASTER_PROMPT.md` section 5.

Errors all look like this:

```json
{"error": {"code": "page_not_found", "message": "Retake the photo with all four corners visible."}}
```

| Status | Meaning |
|---|---|
| 400 | Bad request |
| 401, 403 | Not logged in, not allowed |
| 404 | No such record |
| 409 | Someone else changed the record first |
| 413, 415 | File too large, wrong type |
| 422 | Value fails validation |
| 429 | Too many requests |

A sheet that cannot be read is not an API error. The job finishes and the record has the status `failed`.

## Design notes
- OCR is slow, so uploads return at once and a background worker does the job.
- Handlers only call `ExtractionService`. If a handler needs a rule, the rule belongs in the service.
- Use HTTPS, logins, roles (operator, reviewer, admin), rate limits and an access log.
- Move from SQLite to PostgreSQL when several people write at once.
