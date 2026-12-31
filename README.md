# GoalGullak

Name a goal, an amount and a date. **Gullu**, a clay money-pot robot, looks at how you really spend and
tells you if you will make it. If not, it works out three ways forward and what each would mean for you.

- **No setup questions.** Log in and you are on the dashboard.
- **A graph for every goal**: where you are heading next to where your date needs you to be.
- **Three ways to record a day**: tell it as a story in Hindi, Marathi or English, scan bills and tickets,
  or type.
- **Blank days** are asked about in the evening, then counted at your recent average.
- **Habits you do not notice** are found and priced in days of your goal.
- **Slow AI is fine.** Everything runs in the background and Gullu calls you when it is ready.

| Part | Built with | Runs on |
| --- | --- | --- |
| `frontend/` | Next.js, TypeScript, Tailwind CSS, React Query | Vercel |
| `backend/` | FastAPI, SQLAlchemy, Alembic | Render |
| Money, and the AI queue | PostgreSQL | Neon |
| Conversations | MongoDB | Atlas |
| Cache, shared rate limits (optional) | Redis | Render Key Value |
| Speech, bills, the robot's wording | Gemini | Google AI Studio |

## Where to go next

- **[docs/SETUP.md](docs/SETUP.md)**: run it, update from the first version, or put it online.
- **[docs/HOW_IT_CALCULATES.md](docs/HOW_IT_CALCULATES.md)**: every formula, with an example.
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**: how it works and why, including CAP, scaling and security.
- **[docs/API.md](docs/API.md)**: every endpoint, with JSON examples.
