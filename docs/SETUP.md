# Set up GoalGullak

**Already had the first version (Paisa Pilot) running? Go to [Update from the first
version](#update-from-the-first-version).** It takes a few minutes and keeps your data.

Otherwise, Part A runs everything on your computer and Part B puts it online. Do them in order.

Platform limits below were checked on 30 December 2026. They change, so look at the linked pages
before you rely on them. Menu names on these sites may also differ a little from what is written here.

## What connects to what

```
Browser ──HTTPS──> Vercel (Next.js) ──/api/v1──> Render (FastAPI) ──> Neon (PostgreSQL)
                                                        ├──────────> Atlas (MongoDB)
                                                        ├──────────> Gemini API
                                                        ├──────────> Redis (optional)
                                                        └──────────> Cloudflare R2 (optional)
```

| Platform | What it does here | Free plan | What you copy from it |
| --- | --- | --- | --- |
| [Google AI Studio](https://aistudio.google.com) | Gemini key | Free tier; see your limits at aistudio.google.com/rate-limit | `GEMINI_API_KEY` |
| [Neon](https://neon.com) | PostgreSQL | 1 GB, 100 compute hours a month, no time limit | `DATABASE_URL` |
| [MongoDB Atlas](https://www.mongodb.com/atlas) | MongoDB | 512 MB, 100 operations a second | `MONGODB_URL` |
| [Render](https://render.com) | API, and Redis if you want it | 750 hours a month; sleeps after 15 idle minutes | the API's address |
| [Vercel](https://vercel.com) | Website | Hobby plan | the site's address |
| [Cloudflare R2](https://www.cloudflare.com/developer-platform/r2/) | Keeping pictures of bills, optional | 10 GB; may ask for a payment method | five `STORAGE_` values |

Why not Render's own PostgreSQL? Its free database is deleted about a month after you create it.

---

## Update from the first version

Your accounts, spends, autopays and goals stay. Each old goal gets a date worked out from the monthly
amount you had set; change it on the goal's page if it is not what you want.

1. Stop the old backend and frontend with `Ctrl+C`, and unzip the new `goalgullak` folder **next to**
   the old one, not over it.
2. Copy two files from the old folder to the same place in the new one:
   `backend/.env` and `frontend/.env.local`.
3. In `backend/.env`:
   - Delete `GEMINI_AUDIO_MODEL=...` if you added it. The app now waits properly for the default model.
   - Leave `REDIS_URL=` blank if you do not run Docker. Nothing breaks without it.
   - Everything else stays as it is.
4. In the new `backend` folder:

   ```bash
   python -m uv sync
   python -m uv run alembic upgrade head
   python -m uv run uvicorn app.main:app --reload
   ```

5. In the new `frontend` folder, in a second terminal:

   ```bash
   npm install
   npm run dev
   ```

You will be asked to log in once more, because the app's name is part of every login. If the site is
already online, push the new code to the same repository. Render updates the tables by itself.

---

## Part A: run it on your computer

### 1. Install the tools

- [Node.js](https://nodejs.org) 22 or newer
- [uv](https://docs.astral.sh/uv/), which also installs Python for you: `pip install uv`
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), only if you want the databases on
  your own computer

On Windows use Git Bash, and write `python -m uv` wherever this guide says `uv`.

### 2. Choose your databases

**Online (no Docker):** do steps 2 and 3 of Part B now, and use those two addresses below. Leave
`REDIS_URL` blank.

**On your computer:** start Docker Desktop, then

```bash
cd backend
docker compose up -d postgres mongo redis
```

### 3. Create `backend/.env`

Copy `backend/.env.example` to `backend/.env` and fill in these lines. Everything else can stay blank:
a blank line means "use the default".

| Name | With Docker | Online |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/goalgullak` | from Neon |
| `MONGODB_URL` | `mongodb://localhost:27017` | from Atlas |
| `REDIS_URL` | `redis://localhost:6379` | blank |
| `JWT_SECRET` | the output of the command below | the same |

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 4. Get a Gemini key

1. Open https://aistudio.google.com/apikey and choose **Create API key**.
2. Paste it after `GEMINI_API_KEY=` in `backend/.env`.

Without a key, typing still works through a simple built-in parser, and the robot uses its own plain
wording. Voice and bills need the key.

### 5. Start the API

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000/health/ready. `postgresql`, `mongodb` and `gemini_configured` should be
`true`. `redis` is `false` when you left it blank, which is fine. Every endpoint can be tried at http://localhost:8000/docs.

### 6. Start the website

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 and create an account. Add your income, set a goal, then tap **Tell your
day** and talk.

### 7. Run the tests

```bash
cd backend && uv run pytest       # needs the three databases from Docker
cd frontend && npm test
```

### Try load balancing (optional)

This starts three copies of the API behind nginx, with a separate worker:

```bash
cd backend
docker compose --profile full up --build --scale api=3
```

Stop the API from step 5 first, because both use port 8000.

---

## Part B: put it online

### 1. Push the code to GitHub

From the project folder:

```bash
git init
git add .
git status
```

Check that `git status` lists **no `.env` file**, then:

```bash
git commit -m "GoalGullak"
git branch -M main
git remote add origin https://github.com/YOUR-NAME/goalgullak.git
git push -u origin main
```

### 2. Neon: PostgreSQL

1. Sign up at https://neon.com and create a project called `goalgullak`.
2. For the region choose **AWS Asia Pacific (Singapore)**, the same city as the API.
3. Press **Connect** and copy the connection string. It looks like
   `postgresql://user:password@ep-name.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`.
4. Keep it for step 4. This is `DATABASE_URL`. Paste it unchanged; the app adapts it.

You do not create any tables. The API does that when it starts.

### 3. MongoDB Atlas

1. Sign up at https://www.mongodb.com/atlas and create a **Free** cluster in **Singapore**.
2. **Database Access**: add a user with a generated password. Under privileges, choose
   **Specific Privileges**, role `readWrite`, database `goalgullak`. That user can then touch
   nothing else.
3. **Network Access**: allow the outbound IP addresses that Render lists for your service (its
   **Connect** menu, **Outbound** tab). You only have a service after step 4, so allow `0.0.0.0/0`
   for now and tighten it afterwards.
4. **Connect**, **Drivers**: copy the string and put your password in place of `<db_password>`.
   This is `MONGODB_URL`.

If the password contains characters such as `@` or `/`, generate a new one without them.

### 4. Render: the API

1. Sign up at https://render.com with GitHub.
2. **New**, **Blueprint**, then choose your repository. Render reads `render.yaml` and shows two
   things to create: `goalgullak-redis` and `goalgullak-api`.
3. Fill in the values it asks for:

   | Name | Value |
   | --- | --- |
   | `DATABASE_URL` | from Neon |
   | `MONGODB_URL` | from Atlas |
   | `GEMINI_API_KEY` | from AI Studio |
   | `ALLOWED_ORIGINS` | `https://example.com` for now |

   The `VAPID` values can stay empty until you switch on notifications below. `JWT_SECRET` and
   `CRON_SECRET` are generated for you, and `REDIS_URL` is filled in from the Redis instance.
4. **Apply**, and wait until the API shows **Live**.
5. Copy its address, such as `https://goalgullak-api.onrender.com`, and open
   `/health/ready` on it. PostgreSQL, MongoDB and Redis should be `true`.

Render allows one free Key Value instance per workspace. If you already have one, delete the
`keyvalue` block and the `REDIS_URL` entry from `render.yaml`. The app works without Redis.

### 5. Vercel: the website

1. Sign up at https://vercel.com with GitHub. **Add New**, **Project**, import the repository.
2. Set **Root Directory** to `frontend`. This is the step people miss.
3. Add one environment variable: `API_URL` = your Render address, with no `/` at the end.
4. **Deploy**, then copy the site's address.

If you change `API_URL` later, redeploy. It is read while the site is being built.

### 6. Connect them back

1. In Render, open `goalgullak-api`, **Environment**, and set `ALLOWED_ORIGINS` to your exact
   Vercel address, such as `https://goalgullak.vercel.app`. No `/` at the end.
2. In Atlas, replace `0.0.0.0/0` with Render's outbound addresses.

### 7. Check the live site

- Create an account and refresh the page. You should stay logged in.
- Tap **Tell your day**, allow the microphone, and tell a short story in each language.
- Do it on a phone too. The mic needs HTTPS, which Vercel gives you.

The first visit after 15 quiet minutes takes about a minute while Render wakes the API.

---

## Optional: notifications at the end of the day

Inside the app the reminder always works: at the hour you choose, the robot asks about a blank day.
These steps also send a notification when the app is closed.

1. Make a pair of keys, once:

   ```bash
   cd backend
   uv run python -m app.vapid_keys
   ```

2. Put both lines in `backend/.env`, and in Render's **Environment** for the live site. Set
   `VAPID_CONTACT` to `mailto:` and your own email address; browser companies use it if something
   goes wrong with your notifications.
3. In the app, open **Me** and choose **Also notify this device**. On an iPhone, first add the site
   to the Home Screen.

A sleeping Render server cannot send anything, so GitHub wakes it once an hour in the evening. In your
repository open **Settings**, **Secrets and variables**, **Actions** and add:

| Secret | Value |
| --- | --- |
| `API_URL` | your Render address |
| `CRON_SECRET` | the value Render generated, from its **Environment** page |

The timer is `.github/workflows/reminders.yml`. GitHub can start it some minutes late.

## Optional: keep pictures of bills

Bills and tickets are read without this. Add storage only if you want to keep the pictures.

1. In Cloudflare, open **R2** and create a bucket called `goalgullak-receipts`. Leave it private.
2. **Manage API tokens**, **Create API token**: permission **Object Read & Write**, limited to that
   one bucket.
3. Add these to the API's environment on Render:

   | Name | Value |
   | --- | --- |
   | `STORAGE_ENDPOINT_URL` | `https://YOUR-ACCOUNT-ID.r2.cloudflarestorage.com` |
   | `STORAGE_REGION` | `auto` |
   | `STORAGE_BUCKET` | `goalgullak-receipts` |
   | `STORAGE_ACCESS_KEY_ID` | from the token |
   | `STORAGE_SECRET_ACCESS_KEY` | from the token |

Any S3-compatible service works with the same five values.

## Optional: least privilege for PostgreSQL

By default the API connects as the owner of the database. To let it read and write rows but never
change or drop tables:

1. Finish Part B first, so the tables exist.
2. Put a long random password into `backend/deploy/least-privilege.sql` and run the file in Neon's
   **SQL Editor**. Do not commit the password.
3. On Render, copy the current `DATABASE_URL` into a new variable, `MIGRATION_DATABASE_URL`.
4. Change `DATABASE_URL` to the same address with user `goalgullak_app` and the new password.

## Every environment variable

| Name | Needed | Default | Meaning |
| --- | --- | --- | --- |
| `DATABASE_URL` | yes | | PostgreSQL |
| `MONGODB_URL` | yes | | MongoDB |
| `JWT_SECRET` | yes | | Signs logins, 32 characters or more. Changing it ends every access token |
| `ENVIRONMENT` | in production | `development` | `production` turns on secure cookies and HSTS |
| `ALLOWED_ORIGINS` | in production | `http://localhost:3000` | Sites allowed to call the API directly |
| `GEMINI_API_KEY` | for voice and bills | | Without it only typed messages work |
| `REDIS_URL` | no | | Cache and shared rate limits |
| `GEMINI_TEXT_MODEL` | no | `gemini-3.5-flash-lite` | Typed messages, and the robot's wording |
| `GEMINI_AUDIO_MODEL` | no | `gemini-3.8-flash` | Speech and bills |
| `GEMINI_SPEECH_MODEL` | no | `gemini-3.8-flash-lite-tts` | Spoken replies on devices with no voice |
| `GEMINI_AUDIO_THINKING_LEVEL` | no | `low` | `low`, `medium` or `high`. Higher is slower |
| `GEMINI_TIMEOUT_SECONDS` | no | `240` | How long one try may take |
| `GEMINI_ATTEMPTS` | no | `4` | How many tries |
| `GEMINI_GIVE_UP_AFTER_SECONDS` | no | `900` | The most all tries together may take |
| `GEMINI_QUICK_GIVE_UP_AFTER_SECONDS` | no | `90` | The same for typed text, which has a fallback |
| `GEMINI_DAILY_REQUESTS_PER_USER` | no | `100` | Protects the shared free quota |
| `AI_TASKS_AT_ONCE` | no | `3` | How many requests one worker handles together |
| `RUN_WORKER_IN_PROCESS` | no | `true` | `false` when `python -m app.worker` runs separately |
| `WORKER_POLL_SECONDS` | no | `5` | How often a separate worker checks the queue |
| `VAPID_*`, `CRON_SECRET` | no | | Notifications, see above |
| `STORAGE_*` | no | | Pictures of bills, see above |
| `MIGRATION_DATABASE_URL` | no | `DATABASE_URL` | Owner login used only for migrations |
| `API_URL` | on Vercel | `http://localhost:8000` | Where the website sends `/api/v1` |

The numbers behind the goal planner are settings too. They are in
[HOW_IT_CALCULATES.md](HOW_IT_CALCULATES.md#every-number-you-can-change).

## When something goes wrong

| What you see | Likely cause |
| --- | --- |
| API stops at start with "Field required" | An environment variable is missing. The message names it |
| `"postgresql": false` | Wrong `DATABASE_URL`, or the Neon project was deleted |
| `getaddrinfo failed` | Your internet provider's DNS refuses the address. Set your computer's DNS to 8.8.8.8 |
| `"mongodb": false` | Atlas **Network Access** does not allow you, or the password is wrong |
| Website says "Cannot reach the server" | The API is not running, or `API_URL` is wrong. Fix it and redeploy |
| Logged out on every refresh | You opened the site over `http` while `ENVIRONMENT` is `production` |
| "Still working on it" for minutes | Gemini is slow. Keep using the app; the robot calls you when it is ready |
| "Gemini is too busy to answer" | Every try failed. Tap **Try again**; the recording is still there. The log line `gemini request failed` has a status: 400 or 404 means a wrong model name, 403 a bad key, 429 no quota left |
| No mic button | `GEMINI_API_KEY` is not set, or the page is not on HTTPS or localhost |
| PowerShell says scripts are disabled | Use Git Bash, or type `npm.cmd` instead of `npm` |
