# How GoalGullak calculates

No number comes from AI. Everything below is plain code in `backend/app/services/`, tested without a
database or a network. Gemini only understands what you say and words what the planner found.

A month is 365.25 / 12 = 30.44 days everywhere, so February does not make a goal look easier.

## 1. A normal day (`spending_history.py`)

| Day | Counts as |
| --- | --- |
| Filled in | What you spent |
| "Spent nothing" | ₹0 |
| Left blank | The average of the last 7 filled-in days before it |
| Today | Nothing yet, because it is not over |

Filling a blank day in later replaces its estimate. Estimates are never averaged into other estimates.

```
normal day = everyday spending on finished days / number of finished days      (last 60 days)
```

**Big purchases** such as a phone or rent would make every day look expensive, so they are counted by the
month instead. A purchase is big when it is both far above your other purchases (more than 3 times the
usual spread above the upper quarter) and at least 5% of your income. **Event** spending is left out,
because events are planned for separately.

```
spending a month = normal day x 30.44 + big purchases / months of history
```

## 2. What you can save (`goal_planner.py`)

```
saving a month = income - autopays - spending a month + trims you promised
```

- A promised trim counts only for the part you have not achieved yet. As your real spending falls, the
  promise shrinks to match, so nothing is counted twice.
- With fewer than 3 filled-in days there is nothing to go on. Then 20% of income is assumed, never more
  than what is left after autopays, and the app says it is a guess.

## 3. Will a goal be ready in time?

All goals and coming events share one saving. They are paid for in the order they are due, so a rupee is
never promised twice.

```
days to a goal = (what it still needs + everything due before it) x 30.44 / saving a month
expected date  = today + days, rounded up
```

| Result | When |
| --- | --- |
| Reachable | The expected date is on or before your date |
| Reachable, but tight | It is, but not with 5% to spare |
| Not by this date | The expected date is later |
| Nothing left to save | Spending uses up the income |

If everything does not fit, the largest thing in the way waits and the others keep their dates. This is
the Moore-Hodgson scheduling method, and it keeps as many goals on time as possible.

**Example.** Income ₹45,000, autopays ₹12,119, a normal day ₹483 and ₹4,649 a month of big purchases leave
₹13,520. A Goa trip that still needs ₹24,000 takes 24,000 x 30.44 / 13,520 = 54.03, so 55 days.

## 4. The three ways forward

Each one is tried on a copy of your data and the whole plan is calculated again. What you read before
choosing is therefore exactly what you get.

| Choice | What changes |
| --- | --- |
| Take more time | The first month-end that works with 5% to spare |
| Aim smaller | What can be saved by your date, less 5%, rounded down to two leading digits |
| Change how I spend | The missing amount is taken from your categories in proportion to the room each has |

**Room in a category** comes from you, not from a rule of thumb:

```
room a week = your average week - your lightest quarter of weeks
```

It needs three full weeks. Before that, 20% is used. Nobody is told to cut a category by more than half,
and never one marked **Hands off**. If trims cannot save the date, the app says so and shows the date they
do lead to.

## 5. In the table and on the board

```
days closer or further = (normal day - spent that day) / (saving a month / 30.44)
```

- **On autopilot**: the same thing bought on at least 4 days, and at least every 10 days on average.
- **An accepted idea** runs for 28 days. Its allowance grows only with days you fill in, and it needs half
  of the days filled in to count as kept.
- **Tempted by something?** plans again with the price as a cost today, and compares the goal dates.

## Every number you can change

Put any of these in `backend/.env`, or in Render's **Environment**.

| Name | Default | Meaning |
| --- | --- | --- |
| `HISTORY_DAYS` | 60 | How far back spending is read |
| `MISSING_DAY_AVERAGE_DAYS` | 7 | Filled-in days averaged for a blank one |
| `DAYS_TO_LEARN_PACE` | 3 | Filled-in days before real numbers replace the guess |
| `STARTER_SAVING_PERCENT` | 20 | Assumed saving until then |
| `STARTER_TRIM_PERCENT` | 20 | First cut suggested before your own weeks are known |
| `DEEPEST_TRIM_PERCENT` | 50 | The most a category is ever cut |
| `BIG_PURCHASE_INCOME_PERCENT` | 5 | Smallest share of income that counts as a big purchase |
| `PLAN_BUFFER_PERCENT` | 5 | Room to spare in every plan |
| `SUGGESTION_TRIAL_DAYS` | 28 | Length of an accepted idea |
| `COACH_EVERY_DAYS` | 7 | How often the robot looks for new ideas |
| `MAX_OPEN_IDEAS` | 3 | Most unanswered ideas on the board |
| `IDEA_REST_DAYS` | 30 | How long before a settled idea may come back |
