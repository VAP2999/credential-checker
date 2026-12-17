# Credential Packet Checker

![Demo: credential packets checked against two facility profiles](demo.gif)

Checks a travel nurse's credential packet (RN license, BLS card, TB test) against a facility's requirements and returns **ready**, **needs review** or **not ready**, with the reason for each issue. It also includes an eval harness that measures how often extraction is wrong *without saying so*, the failure that matters most in credentialing.

All documents are **synthetic**. No real people, licenses or health records are used.

## Why this problem

Before a travel nurse can start, a staffing agency collects and checks a stack of documents, and every facility's rules differ: one accepts a TB test from the last year, another requires a blood test from the last 90 days. It's manual, document-heavy and full of exceptions. The expensive mistake isn't a slow check; it's clearing a nurse whose BLS card expires mid-assignment.

## What it does

```
OCR'd text ──► extractor ──► Extraction (Pydantic) ──► checker + facility profile ──► verdict + issues
```

- **Extract** fields from each document: type, name, license number, state, issuer, dates, TB type and result.
- **Check** the packet against a facility profile loaded from JSON (`profiles/`), so rules change without code changes.
- **Decide:** any blocker means `not_ready`, any review item means `needs_review`, otherwise `ready`. Warnings (e.g. expiring soon after the assignment) are reported but don't block.

| Issue | Severity |
|---|---|
| Missing document, expired, expires during assignment, license state / BLS issuer / TB type not accepted, TB too old | blocker |
| Unreadable field, name mismatch across documents, positive TB, unclassifiable document | review |
| Expires soon after the assignment ends | warning |

**Design choices**

- **Unreadable never means passing.** If the expiration date can't be read, the packet goes to a human. It is never assumed valid.
- **Name mismatches go to a person, not an automatic fail.** "Aisha Jensen" on the license and "Aisha Brooks" on the BLS card may be a legal name change.
- **Cheap cross-checks catch OCR misreads.** Implausible years, a license term under six months, and BLS dates that don't fit a two-year validity window are flagged instead of trusted.

## Results

`python -m eval.run_eval` on 60 synthetic packets (173 documents, about half rendered as messy OCR with label variants, mixed date formats, smudges and digit misreads):

| Documents | Correct | Flagged for review | Silent errors |
|---|---|---|---|
| clean | 100.0% | 0.0% | 0.0% |
| messy | 93.1% | 6.6% | 0.3% |

- **False clears (marked ready when they shouldn't be): 0.**
- Packet verdicts matched ground truth in 47/60 cases. 12 of the 13 mismatches went toward caution (ready → needs review because a field was unreadable). One was a false block: a misread year made a valid license look expired.
- The three cross-checks cut silent errors on messy documents from **1.2% to 0.3%** (4 errors to 1).
- On a larger run (500 packets, 1,470 documents): 93.7% correct, 6.1% flagged, 0.2% silent, **0 false clears**.
- Speed: under 0.1 ms per document. Cost: $0.

**What the numbers say:** rules are cheap and essentially never clear a packet wrongly, but about 6% of messy fields end up with a human. That 6% is where a model could earn its cost, and the harness is built to measure exactly that before paying for one.

## Try a local model (optional, free)

The same eval runs against a local model through [Ollama](https://ollama.com), with no API key and no per-call cost:

```bash
ollama pull llama3.2
python -m eval.run_eval --extractor ollama --model llama3.2
```

Model output must validate against the same `Extraction` schema; anything that doesn't is treated as unreadable and goes to review.

## Run it

```bash
pip install -r requirements.txt
python -m pytest -q                                # 21 tests
python -m scripts.demo                             # packets checked against two facility profiles
python -m eval.run_eval                            # accuracy, flags, silent errors, false clears
python -m eval.run_eval --profile strict_ma_hospital
python -m data.generate --packets 500 --seed 11 --out /tmp/big.json   # regenerate data
```

## Layout

```
app/models.py                  Extraction schema, facility profile, issues, verdicts
app/checker.py                 packet rules and verdict precedence
app/extractors/rule_extractor  regex extraction + cross-checks (free, deterministic)
app/extractors/ollama_...      optional local-model extractor, schema-validated
app/extractors/dates.py        mixed date formats, card-style MM/YYYY, plausibility
profiles/*.json                per-facility requirements
data/generate.py               synthetic packets with ground truth and OCR noise
eval/run_eval.py               field- and packet-level evaluation
```

## Assumptions and limits

- **Synthetic data.** Real documents are far more varied: scanned images, multi-page PDFs, handwriting, many more layouts. The generator covers a narrow slice.
- **Simplified requirements.** Real packets include more items (immunizations, physicals, drug screens, background checks, references). Three document types were enough to show the approach.
- **No primary-source verification.** Real credentialing confirms licenses directly with state boards and certifications with the issuer. This checks documents only.
- **US date order assumed** (MM/DD/YYYY).
- **Card renewal dates** in MM/YYYY form are treated as valid through the end of that month.
- **The cross-checks are heuristics.** The two-year BLS window and six-month license minimum should be confirmed against real issuer and state rules.
