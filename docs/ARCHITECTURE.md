# How GoalGullak works

## One story about a day, start to finish

```
1. Browser     records audio or shrinks a photo, and sends it
2. FastAPI     checks login, rate limit, size and real file type, saves a row in ai_tasks,
               and answers 202 at once
3. Worker      takes the row and asks Gemini, again and again if it has to
4. Pydantic    rejects any answer that does not match the schema
5. Planner     fills in usual prices, or calculates the answer to a question
6. Browser     asks for the task now and then, and the robot calls the person when it is ready
7. Person      checks the drafts. Nothing is saved before that
```

## Living with a slow model

The first version waited for Gemini inside the request, and gave up after about 50 seconds. Now nobody
waits:

- Requests are rows in PostgreSQL, so closing the page or restarting the server loses nothing.
- One try may take 4 minutes. There are 4 tries with growing random waits, for up to 15 minutes in all.
- If every try fails, the recording is kept and **Try again** uses it. It is wiped once it has been read.
- The JSON schema goes in the instructions instead of Gemini's schema mode, which people report as the
  slow part of `gemini-3.8-flash`. Pydantic checks the answer either way.
- Everything the robot says has plain wording first. Gemini's version replaces it whenever it arrives.
- Typed text falls back to `offline_parser.py` after 90 seconds.

## What AI may and may not do

Gemini understands stories and bills, retells the three choices, and words the robot's ideas. It never
does arithmetic and never decides what to suggest. A line with a number that is not in the facts it was
given is thrown away and the plain wording stays. See [HOW_IT_CALCULATES.md](HOW_IT_CALCULATES.md).

## Layers

| Layer | Knows about | Does not know about |
| --- | --- | --- |
| `routers/` | HTTP, status codes, who is logged in | SQL, money rules |
| `services/` | Business rules, databases | HTTP |
| `spending_history.py`, `goal_planner.py`, `budget_engine.py`, `recovery_engine.py`, `pay_cycle.py` | Pure money maths | Databases, HTTP, time, AI |
| `models.py`, `schemas.py` | Shapes of data | Behaviour |

Routes receive everything through FastAPI's `Depends`: the session, the user, today's date and the
clients. Tests swap any of them, which is how a test can run on a fixed date with a fake Gemini.

`finance_service.py` loads one person's money and runs the planner. Every screen starts from it, so two
screens cannot disagree.

## This month's budget

The goal planner looks years ahead. This rule looks at the current month:

```
pool        = income - autopays due - goal savings - event savings + recovery adjustments
left        = pool - spent
daily limit = what was left this morning / days left, including today
safe today  = daily limit - spent today
```

- Money is an integer number of paise. Floating point never touches it.
- A preview of a recovery option is the real calculation on a changed copy of the data, so what you
  see before pressing Apply is what you get.
- Every change to a limit is a row in `budget_adjustments` with a reason. Undo deletes the rows.
- Pay cycles handle months of 28 to 31 days. A payday on the 31st falls on the last day of shorter
  months, then returns to the 31st.

## Why two databases

| PostgreSQL | MongoDB |
| --- | --- |
| Users, expenses, goals, the robot's board, autopays, events, limits, recovery plans, AI requests | Recent conversation (deleted after 1 day), learned category corrections |
| Must be exact, related and never lost | Loosely shaped data the app can live without |

## CAP theorem

When the network between parts of a distributed system fails, each part must choose: refuse to answer
(consistency) or answer with what it has (availability). CAP is a choice per kind of data, not one
choice for the whole app.

| Data | Choice | What happens in an outage |
| --- | --- | --- |
| Money, in PostgreSQL | **Consistency** | The API answers 503 and changes nothing. A wrong balance is worse than no balance |
| Conversations, in MongoDB | **Availability** | Expenses still save and questions are still answered. The robot forgets context for a while |
| Cache and rate limits, in Redis | **Availability** | Numbers come straight from PostgreSQL, and each server counts rate limits by itself |

MongoDB itself favours consistency by default. It is the app's code that chooses availability, by
treating a MongoDB failure as "no context" and leaving the database alone for 30 seconds.

## Growing

| Concern | Now | When you outgrow the free plans |
| --- | --- | --- |
| **Load balancing** | The API keeps no state in memory, so any copy can serve any request. Try it locally with nginx and three copies | Raise the instance count on a paid Render plan. Render spreads the requests |
| **Caching** | The dashboard is cached for 60 seconds under a per-user version number. Any change raises the version, so nobody sees an old balance. Repeated phrases such as "metro 40" skip Gemini | The same |
| **Queues** | AI requests wait in PostgreSQL. `SKIP LOCKED` lets several workers share the table without taking the same row. The API runs a worker itself | Start `python -m app.worker` as its own service and set `RUN_WORKER_IN_PROCESS=false` |
| **Database** | A pool of 5 connections per copy, indexes on every lookup, paginated lists | Use Neon's pooled address, which is already supported, then read replicas for reports |

Why is the queue not in Redis? A recording must survive a restart, and free Redis plans can lose data.
PostgreSQL is already there and already trusted. The worker inside the API sleeps until it is woken, so an
idle Neon database can sleep as well.

## Security

| Topic | What is done |
| --- | --- |
| **HTTPS** | Vercel and Render provide it. HSTS and `Secure` cookies are on in production |
| **JWT** | Access tokens last 15 minutes and live in page memory. Refresh tokens last 30 days, sit in an HttpOnly cookie, change on every use and are stored hashed. Reusing an old one ends the session |
| **Passwords** | Argon2. Unknown emails take as long to reject as wrong passwords |
| **CORS** | Only the exact origins you list. A wildcard stops the app from starting |
| **Rate limiting** | Per account and address for login, per person for Gemini, shared by all copies |
| **Input validation** | Pydantic on every field, unknown fields refused, uploads checked by content and size |
| **Ownership** | Every lookup filters by the logged-in user. Another person's record is a 404 |
| **Secrets** | Environment variables only. `.env` is ignored by Git and by Docker |
| **Least privilege** | Non-root container, Redis closed to the internet, one-database MongoDB user, one-bucket storage key, optional restricted PostgreSQL role |
| **Privacy** | Recordings and bills are wiped once read, and cleared after 3 days if nobody opens them. Logs hold no emails, transcripts or amounts. Gemini gets totals and the names of things bought often, never a name or email |

Why the website forwards `/api/v1` instead of calling Render directly: the login cookie then belongs
to your own site. Safari and private windows block cookies from a different site, which would log
people out on every refresh.

## Known trade-offs

Written as: what I noticed, why it matters, a suggestion.

1. **Gemini's free tier may use what is sent to improve Google's products.** People will be speaking
   about their money. Before inviting real users, move to the paid tier or say this clearly at sign-up.
2. **The Gemini quota belongs to your project, not to each user.** One busy day can use it up for
   everybody. Watch it in AI Studio and lower `GEMINI_DAILY_REQUESTS_PER_USER` if needed.
3. **Render's free API sleeps after 15 minutes.** The first visitor waits about a minute. A paid
   instance removes the wait.
4. **An autopay that is also logged as an expense counts twice.** Autopays are already set aside, so
   there is no need to log them. Matching the two automatically would be a good next feature.
5. **There is no email verification or password reset.** Someone who forgets a password is locked out.
   Add an email provider before a public launch.
6. **Averages do not know about festivals or salary changes.** A Diwali month makes the next weeks look
   expensive. Lower `HISTORY_DAYS` to react faster, or add seasons once there is a year of data.
7. **The daily numbers use one timezone, India's.** Travellers and people abroad would need their own.
8. **The robot's plain wording is English.** Hindi and Marathi wording comes from Gemini, so without a key
   the board and the three choices stay in English.
