# What is this column actually counting?

A warehouse publishes a field called appointment length. It is derived from
video meeting events: who joined, who left, when. The derivation looks sensible,
the values look sensible, and services use it to judge how long appointments
really take.

It is not appointment length. On 12.3% of rows it is measuring one person alone
in an empty meeting room, and on the rest it is measuring how long the room was
open rather than how long two people were in it together.

This project builds the raw events, derives the field the way a warehouse
usually would, and then checks what the field contains before trusting it.

> **The data here is generated.** `generate_data.py` writes it from a fixed seed.
> No real organisation, clinician or patient is represented, and none of the
> numbers below describe anyone's actual service.

---

## 1. Why nobody questions it

Published field against the planned appointment length, by service:

| Service | Planned | Published | Published as % of planned |
|---|---:|---:|---:|
| Feedback | 40.0 | 40.1 | 100.2% |
| Follow-up | 25.0 | 27.6 | 110.5% |
| Initial Assessment | 75.0 | 67.9 | 90.5% |
| Therapy Session | 55.0 | 51.9 | 94.3% |
| Titration Review | 30.0 | 30.7 | 102.4% |

Every service lands between 90% and 110% of what was planned. That is exactly
what a correct field would look like. Nothing here invites a second look, which
is the whole problem.

---

## 2. What the rows contain

![Composition of rows](charts/composition.png)

**12.3% of rows have only one party in them.** No patient ever joined, or no
clinician did. On those rows the published field is the length of time one
person sat in an empty room, averaging 11.1 minutes, and it is being averaged in
alongside real appointments as though it were one.

A further **5.6% have both parties present but together for under five minutes** —
someone joined right at the end. Those rows carry a published duration averaging
45.5 minutes, because the room was open for 45 minutes even though the two people
were in it together for three.

### The derivation, and why nulls are the mechanism

The field is first join to last leave:

```sql
GREATEST(clinician_leave, patient_leave) - LEAST(clinician_join, patient_join)
```

In PostgreSQL, `LEAST` and `GREATEST` **ignore nulls**. So when the patient has
no join or leave time at all, the expression quietly reduces to:

```sql
clinician_leave - clinician_join
```

which is a real number, in a plausible range, describing the wrong thing. No
error, no null, nothing to notice. The guard has to be explicit:

```sql
CASE WHEN cj IS NULL OR pj IS NULL OR cl IS NULL OR pl IS NULL
     THEN NULL
     ELSE MAX(0, MIN(cl, pl) - MAX(cj, pj)) END   -- time both were present
END
```

*(This repo runs on SQLite, whose scalar `MIN`/`MAX` return null if any argument
is null, the opposite of Postgres. `analysis.sql` reproduces the Postgres
behaviour explicitly with `CASE` so the mechanism is visible rather than
inherited from the engine.)*

---

## 3. The size of it

On the rows where both parties were genuinely present, so this is the fairest
possible comparison:

| Service | Published | Actually together | Overstated by |
|---|---:|---:|---:|
| Follow-up | 29.8 | 20.6 | **44.3%** |
| Titration Review | 33.8 | 24.5 | 37.8% |
| Feedback | 43.9 | 33.1 | 32.4% |
| Therapy Session | 57.8 | 46.1 | 25.4% |
| Initial Assessment | 75.9 | 61.8 | 22.8% |

![Distributions](charts/distributions.png)

**Short appointments are overstated most.** The overhead is roughly fixed: a
clinician opens the room a few minutes early and stays a few minutes late
whatever the appointment is. Three minutes of setup on a 75 minute assessment is
noise. The same three minutes on a 25 minute follow-up is 12% of it. Any service
with short appointments will look most efficient on this field while being
measured least accurately.

---

## 4. The two errors cancel, which is why it survived

| | Minutes |
|---|---:|
| Published field, averaged over all rows | **43.7** |
| Published field, both parties present only | 48.2 |
| Time both parties were actually together | **37.3** |

The headline average over all rows is 43.7 minutes. That is *lower* than the
48.2 you get on real appointments, because the one-party rows are short and drag
it down.

So the field has two faults pointing in opposite directions. It overstates real
appointments by inflating each one, and it understates the overall average by
including a block of short junk rows. The two partially cancel, and the surviving
number looks more reasonable than either fault alone would have produced.

A sense check on the headline would not have found this. The only thing that
finds it is asking what a row is.

### Where the phantom time sits

| Behaviour | Meetings | Published | Together | Phantom hours |
|---|---:|---:|---:|---:|
| Patient joined at the very end | 1,010 | 45.3 | 3.5 | **704** |
| Ordinary appointments, room open early and late | 8,306 | 45.6 | 40.9 | 658 |
| Clinician opened the room well in advance | 855 | 70.3 | 41.1 | 416 |
| Patient never joined | 1,070 | 11.7 | — | 208 |
| Clinician stayed to write notes | 350 | 65.4 | 39.7 | 150 |
| Clinician never joined | 409 | 9.5 | — | 65 |

2,201 phantom hours in total, and the largest single block is not the no-shows.
It is the 1,010 meetings where both parties technically attended and were in the
room together for three and a half minutes. Those rows pass every presence
check, which is what makes them the hardest to find and the most misleading.

---

## Running it

```bash
python3 generate_data.py     # writes data/meeting_events.csv from a fixed seed
python3 run_analysis.py      # loads into SQLite, runs analysis.sql, writes charts
```

| File | What it is |
|---|---|
| `generate_data.py` | Builds the raw join and leave events, six attendance patterns |
| `analysis.sql` | Builds both candidate fields and tests them, one line per query |
| `run_analysis.py` | Loads with explicit types, runs the SQL, draws the charts |
| `results.txt` | Output of the last run |

---

## What I would check next, on a real version of this

**Whether the field is used anywhere downstream.** A wrong field that nobody
reads is a tidy-up. A wrong field feeding a capacity model is a decision being
made on it, and the second one has to be raised immediately whether or not the
fix is ready.

**Whether the no-show rows are recoverable.** A patient with no join time might
be a genuine no-show, or might have dialled in by phone and never appeared in the
video events. Those are different facts and this dataset cannot tell them apart.
Reporting the 12.3% as no-shows would be a second wrong number built on top of
the first.
