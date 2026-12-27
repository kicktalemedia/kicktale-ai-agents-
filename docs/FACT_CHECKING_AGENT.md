# Fact-Checking Agent

The Fact-Checking agent independently audits exact claim wording against evidence supplied in the handoff. It is separate from Research so it can challenge earlier conclusions.

## Implemented
- Preserves claim IDs and exact wording.
- Requires exactly one verdict per input claim.
- Restricts source references to supplied source IDs.
- Separates verdict from confidence.
- Records recommended action, severity, blockers and coverage limitations.
- Requires `needs_input` and `not_checked` when no evidence is supplied.
- Makes audit scope explicit; script-only review cannot be represented as a final-video audit.

## Verdicts
supported, qualified, disputed, unsupported, false, unverifiable, nonfactual, not_checked.

## Current limitation
This agent does not yet browse or retrieve evidence. It only evaluates supplied source material. A URL/title alone is not proof the source was inspected. Live search, browser extraction, original-media inspection and dataset calculation integrations remain future work.

## Tests
```bash
python -m unittest tests.test_fact_checking -v
```
Tests use a fake provider and make no network calls or paid API requests.
