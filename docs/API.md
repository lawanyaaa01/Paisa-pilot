# API

Everything is under `/api/v1`, except the health checks. The live, always up-to-date version, with
every field, is at `/docs` on the running API.

## Conventions

| Rule | Example |
| --- | --- |
| Plural nouns, not verbs | `GET /goals`, `POST /goals`, `PATCH /goals/{goal_id}` |
| Nesting for ownership | `POST /goals/{goal_id}/contributions` |
| Pages | `?limit=20&offset=40` |
| Filtering and sorting | `?category=food&from=2026-12-01&sort=-amount` |
| Version in the path | `/api/v1/...` |
| Status codes | 201 and the resource on create, 204 on delete, 202 for work that Gemini does in the background |
| Money | Whole paise, in fields ending `_paise`. ₹120.50 is `12050` |
| Dates | `YYYY-MM-DD`, meaning a day in India |

Login (`/auth/...`) is the one place that uses verbs, because logging in is an action and not a record.

Send the access token with every request except `/auth/...` and `/health`:

```
Authorization: Bearer <access_token>
```

## Errors

Always this shape. `message` can be shown to a person as it is.

```json
{
  "error": "invalid_input",
  "field": "spent_on",
  "message": "An expense cannot be dated in the future."
}
```

| Status | `error` | When |
| --- | --- | --- |
| 401 | `not_authenticated` | No token, or it has expired |
| 404 | `not_found` | It does not exist, or belongs to someone else |
| 409 | `conflict` | Not possible right now, such as recovering when nothing is overspent |
| 413, 415 | `file_too_large`, `unsupported_file` | Uploads |
| 422 | `invalid_input` | A field is missing or wrong |
| 429 | `rate_limited` | Wait for the number of seconds in `Retry-After` |
| 503 | `service_unavailable` | PostgreSQL cannot be reached, or the server has no Gemini key |

## Endpoints

| Method and path | Status | What it does |
| --- | --- | --- |
| **Auth** | | |
| `POST /auth/register` | 201 | Create an account |
| `POST /auth/login` | 200 | Get an access token, and a refresh cookie |
| `POST /auth/refresh` | 200 | Swap the cookie for a new access token |
| `POST /auth/logout` | 204 | End this session |
| **Profile** | | |
| `GET /users/me` | 200 | Read the profile |
| `PATCH /users/me` | 200 | Income, payday, language, reminder hour, protected categories, survival mode |
| `DELETE /users/me` | 204 | Delete the account and all its data |
| **Dashboard** | | |
| `GET /dashboard` | 200 | Money, goals, days, the robot's board and habits, in one response |
| `PATCH /suggestions/{suggestion_id}` | 200 | Accept an idea, turn it down, or say it is done |
| `POST /suggestion-views` | 204 | The robot has shown its new ideas |
| `PUT`, `DELETE /no-spend-days/{day}` | 204 | Nothing was spent on this day |
| **Goals** | | |
| `POST /goal-previews` | 200 | Could I reach this in time? Saves nothing |
| `GET`, `POST /goals` | 200, 201 | List or add |
| `PATCH`, `DELETE /goals/{goal_id}` | 200, 204 | Change, pause or delete |
| `POST /goals/{goal_id}/contributions` | 201 | Add money |
| `GET /goals/{goal_id}/plan` | 200 | The verdict, the sum behind it, and the ways forward |
| `POST /goals/{goal_id}/plan-choices` | 201 | Apply a way forward and calculate again |
| `POST /goals/{goal_id}/explanations` | 202 | Have Gemini retell the ways forward |
| **Robot** | | |
| `POST /messages` | 202 | Understand typed text |
| `POST /voice-messages` | 202 | Understand a recording (form fields `file` and `language`) |
| `POST /receipts` | 202 | Read a bill, ticket or statement |
| `GET /ai-tasks`, `GET /ai-tasks/{task_id}` | 200 | Ask whether an answer is ready |
| `POST /ai-tasks/{task_id}/retries` | 202 | Try a failed one again |
| `DELETE /ai-tasks/{task_id}` | 204 | The answer was saved or dismissed |
| `GET /receipts/{receipt_id}` | 200 | A private link to the picture that works for 5 minutes |
| `POST /speech-clips` | 200 | Read text aloud as WAV |
| `GET /features` | 200 | Is AI available, and are notifications switched on? |
| **Reminders** | | |
| `POST`, `DELETE /push-subscriptions` | 204 | Notify this browser, or stop |
| `POST /reminder-runs` | 200 | For the hourly timer. Needs `CRON_SECRET` instead of a login |
| **This month** | | |
| `GET /summary` | 200 | Limits, pace, health score, streak and badges |
| `POST /simulations` | 200 | What if I bought this today? Saves nothing |
| **Expenses** | | |
| `GET /expenses` | 200 | List, filter, sort, page |
| `POST /expenses` | 201 | Add one |
| `POST /expense-batches` | 201 | Add up to 50 together, all or none |
| `PATCH /expenses/{expense_id}` | 200 | Change |
| `DELETE /expenses/{expense_id}` | 204 | Delete |
| `GET /daily-totals` | 200 | Totals by day, for the calendar |
| **Plan** | | |
| `GET /budgets` | 200 | Monthly limits |
| `PUT /budgets/{category}` | 200 | Set a limit |
| `DELETE /budgets/{category}` | 204 | Remove a limit |
| `GET`, `POST /autopays` | 200, 201 | List or add |
| `PATCH`, `DELETE /autopays/{autopay_id}` | 200, 204 | Change, cancel or delete |
| `GET`, `POST /events` | 200, 201 | List or add |
| `PATCH`, `DELETE /events/{event_id}` | 200, 204 | Change or delete |
| **Recovery** | | |
| `GET /recovery-options` | 200 | Preview all five ways to recover |
| `POST /recovery-plans` | 201 | Apply one |
| `GET /recovery-plans` | 200 | What was changed, and why |
| `DELETE /recovery-plans/{plan_id}` | 204 | Undo |
| **Health** (no `/api/v1`) | | |
| `GET /health` | 200 | Is the process running? |
| `GET /health/ready` | 200 or 503 | Which databases can be reached? |

## Examples

### Check a goal

`POST /goal-previews`

```json
{ "target_paise": 6000000, "target_date": "2027-03-31" }
```

```json
{
  "verdict": "short",
  "expected_on": "2027-05-12",
  "needed_monthly_paise": 2006869,
  "saving_monthly_paise": 1373125,
  "gap_monthly_paise": 633744,
  "is_rough_guess": false
}
```

`verdict` is one of `on_track`, `tight`, `short`, `nothing_to_save`, `needs_income`, `reached` or `paused`.

### Pick a way forward

`GET /goals/{goal_id}/plan`, then `POST /goals/{goal_id}/plan-choices`

```json
{ "choice": "change_habits" }
```

`choice` is `more_time`, `smaller_amount` or `change_habits`.

### Tell a story

`POST /messages`

```json
{ "text": "Auto 120, had my usual chai, dinner with Riya 340", "language": "en" }
```

The answer is a task, because Gemini may take a while:

```json
{ "id": "5c0f3a4e-8f6b-4f0e-9d57-0d1f6a2f9b11", "kind": "message", "status": "queued" }
```

Ask `GET /ai-tasks/{id}` until `status` is `done` or `failed`:

```json
{
  "status": "done",
  "message": {
    "transcript": "Auto 120, had my usual chai, dinner with Riya 340",
    "language": "en",
    "reply": "I heard ₹120 auto, ₹20 chai, ₹340 dinner with Riya. Shall I save it?",
    "expense_drafts": [
      {
        "amount_paise": 2000,
        "category": "food",
        "spent_on": "2026-12-30",
        "note": "chai",
        "is_usual_amount": true,
        "confidence": 0.95
      }
    ],
    "is_question": false,
    "interpreted_by": "gemini"
  }
}
```

Only one of the three drafts is shown here, and some fields are left out. `is_usual_amount` means nobody
said a price, so the person's usual one was filled in. Without a usual price `amount_paise` is `null`,
`is_question` is `true`, and the next message is read as the answer. A message can also return a
`goal_draft`, an `income_paise` or a `no_spend_day` to confirm.

### Save it

`POST /expense-batches`

```json
{
  "expenses": [
    {
      "amount_paise": 12000,
      "category": "transport",
      "suggested_category": "transport",
      "spent_on": "2026-12-30",
      "note": "रिक्षा",
      "source": "voice",
      "client_reference": "7a0e6c9e-52c1-4f39-9b0e-0f3f5f0c2b11"
    }
  ]
}
```

`client_reference` is any UUID you generate. Sending the same one again returns the saved expense
instead of adding another, so a retry on a bad connection is safe.

### Recover from an overspend

`GET /recovery-options?category=entertainment`, then `POST /recovery-plans`

```json
{ "strategy": "absorb", "category": "entertainment" }
```

`strategy` is one of `absorb`, `spread`, `borrow`, `delay_goal` or `trim_event`. Send `"category": null`
when the whole month is overdrawn.

## Other services the backend calls

| API | Used for | Called from |
| --- | --- | --- |
| Gemini `models.generateContent` | Speech, text, bills, the robot's wording | `services/gemini_client.py` |
| Gemini `interactions` | Reading replies aloud, only on devices without a Hindi, Marathi or English voice | `services/gemini_client.py` |
| Web Push (the browser maker's servers) | End-of-day notifications | `services/reminder_service.py` |
| S3 API (Cloudflare R2) | Pictures of bills | `services/object_storage.py` |

In the browser, `MediaRecorder` records and `speechSynthesis` reads replies aloud. Both are free and
need no key.
