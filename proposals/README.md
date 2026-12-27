# Proposals (every 2 months)

A scheduled task writes one file here every two months, `proposals/YYYY-MM.md`, and asks the user to approve or reject each item. Nothing in a proposal happens until he approves it. The daily lesson runs only follow approved story changes, through `cast.json` `planned`.

## What a round contains

1. **One story change** (required), with 1–2 alternatives so he can choose. Sizes:
   - **small**: a new character, one or two characters leaving or going LINE-only, a new running goal or subplot.
   - **medium**: a new job or placement in the same region, a new group of friends, a new objective, a trip of several days.
   - **big**: a new base town or region (a new chapter).
   Never too much at once: at most one big change per round, never two big rounds in a row, and never a new base together with most of the cast changing (at least two people he sees in person carry over, or his ongoing threads do). A big change is foreshadowed for at least two weeks before it happens.
2. **2–4 other proposals**: app features, the rhythm, topics and fields, how the learning works, anything worth improving. Each says what, why, and how big the work is.

## Format of `YYYY-MM.md`

```
# Proposals YYYY-MM

Status: waiting for approval | answered YYYY-MM-DD

## 1. Story: <title>  (size: small|medium|big · from: YYYY-MM-DD)
What happens, in 3–6 lines. Why it helps (new topics, new prefectures, new voices).
Alternatives: A) … B) …
Decision: pending | approved | approved with changes: … | rejected

## 2. <Feature / learning / rhythm>: <title>  (effort: small|medium|big)
What, why.
Decision: pending
```

## When an item is approved

- Story: add `{"from", "change", "size", "proposal": "YYYY-MM", "status": "approved"}` to `cast.json` `planned`; a new base also gets a new entry in `cast.json` `chapters` dated `from`. A new main character gets a `cast.json` entry, an original chibi portrait and LINE icon (`icons/cast/<id>.svg`, `icons/line/<id>.svg`) and a fixed voice in `voices.json`.
- Anything else: made in the same session, checked (`python3 scripts/lessons.py check` prints OK; app changes are looked at on a phone-size screen), committed and pushed.
- The proposal file records each decision.
