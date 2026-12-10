# RD-Olympus — ReliefDesk

ReliefDesk is a UW TECHIN 509 team project for disaster-relief coordinators. It organizes messages from people affected by a disaster and people offering assistance into a draft situation report for human review.

The current command-line prototype accepts typed messages or a JSON file. It uses Ollama with `llama3.2` for language processing, privacy detection, classification, information extraction, incident matching, and claim verification. Report wording is selected from redacted source messages rather than freely rewritten by the model. The application does not receive live SMS or send reports to responders.

> **Temporary demo video thumbnail location — video not yet produced**
>
> Thumbnail URL: `THUMBNAIL_URL_PENDING`
>
> Demo video URL: `VIDEO_URL_PENDING`
>
> Replace these markers with the team's thumbnail and linked video after production.

## What the project does

- Detects message language and translates non-English messages into English, with checks that digit sequences survive translation.
- Redacts detected personal names, phone numbers, and email addresses before classification, extraction, grouping, and report writing.
- Classifies relief messages by primary need and urgency, and routes unrelated or extraordinary messages away from the situation report.
- Extracts message purpose (`request`, `offer`, or `report`), named places, requested or offered resources, quantities, and times.
- Links related messages through `duplicate_of`, retains every processed message, and organizes incident groups under area headings.
- Generates a draft situation report with incident message counts and source-message IDs for accepted claims.
- Writes unusual and unbelievable messages to a separate review note.
- Saves batch progress so interrupted processing can resume, and supports regenerating reports from saved posts.

The standalone report writer preserves source quantities, units, resource associations, negation, uncertainty, and distinct later details. Some report assembly behavior still needs team integration; see [Known limitations](#known-limitations).

## Message processing workflow

```mermaid
flowchart TD
    A[Typed message or JSON batch] --> B[Detect language and translate]
    B --> C[Redact personal details]
    C --> D[Classify need, urgency, and route]
    D -->|Report| E[Extract places, resources, amounts, and times]
    E --> F[Match related incidents]
    F --> G[Save processed posts]
    D -->|Unusual or review| G
    G --> H[Report command or completed batch]
    H --> I[Select source-grounded needs and damage]
    I --> J[Verify claims and cite messages]
    J --> K[Draft situation report]
    H --> L[Separate review notes]
```

### Language and privacy

`llm/language.py` identifies the source language and translates when necessary. It retries translations that lose, add, or change digit sequences. These checks do not establish that every translated fact is correct.

Translation and privacy detection process the incoming text through the configured Ollama server. After privacy processing, downstream message text uses placeholders such as `[NAME]`, `[PHONE]`, and `[EMAIL]`. Privacy processing also checks common contact formats and tries to retain places and quantities.

`data/posts.json` deliberately retains sender and input metadata for human follow-up using message IDs. The saved log is therefore not anonymous. Reports and review notes are intended to exclude personal details, but still require human review.

### Incident information and grouping

The extraction module returns `kind`, `places`, `needs`, `amounts`, and `times`. The `needs` field contains resources or services being requested **or offered**; `kind` supplies that distinction. Extracted fields can be incomplete or incorrect and must be checked against source text.

The grouping module compares messages using location, assistance category, message purpose, text rules, and LLM comparison when needed. Messages are retained individually, with `duplicate_of` linking them to an incident. The report groups incidents by the first extracted place, using `PLACE NOT GIVEN` when no place is available. Phone-coordinate metadata is not used as a substitute for a named incident location.

Expanded cross-category grouping is awaiting team integration; it is not included in this worktree's grouping module.

### Unusual and unbelievable messages

Messages assigned the `unusual` route, such as unrelated questions or spam, and the `review` route, such as extraordinary claims, are excluded from the situation report. Both routes are saved and included in `data/review_notes.txt` as a draft side note for authorities. Routing is a triage decision, not proof that a message is true or false.

### Source-grounded reports

`llm/report_writer.py` selects relevant redacted source clauses. It preserves complete quantity expressions instead of moving numbers between resources or inventing missing measurements. Duplicate comparison allows common number-word/digit equivalents while output retains the selected source's wording. Distinct claims are retained, and quantities are not summed.

The incident writer keeps the existing interface:

```python
write_incident(area, texts, *, posts=None, include_resources=False)
# Returns {"needs": [...], "damage": [...]}
```

Optional `posts` can supply existing extracted fields, but only hints supported by a matching source text are considered. The current `main.py` caller does not yet pass this argument.

Ollama may order selected needs/damage claims. It cannot change their membership or wording: unsupported model output is discarded and missing claims are restored. If the model is unavailable or returns unusable output, source order is used. Other processing stages still require Ollama.

The optional `include_resources=True` mode additionally returns `offers` and `deliveries`, copied from the existing deterministic source selection. These fields survive early returns and model failures, and resource-only messages require no model call. Default calls still return exactly `needs` and `damage`; the shared post schema and model output schema are unchanged.

The legacy `write_section(area_name, post_texts)` returns a string without a model call and can also preserve explicit offers and completed deliveries. The current `main.py` does not activate extended output. Final-report offer/delivery presentation and category preservation still require coordinated caller changes; this capability is implemented only in the writer.

## Interactive follow-up Q&A — draft, not integrated

Follow-up Q&A is intended to let a coordinator ask questions about the processed messages after reviewing a report. No Q&A module or command is integrated into the current entry point. Typing arbitrary text currently logs it as a new message; it does not ask a question about existing incidents.

**Angie and Jasmine must confirm** the final interface, supported questions, evidence citations, privacy behavior, module location, and launch commands. Replace this draft description with verified usage after integration. No Q&A setup or usage command is claimed here.

## Installation and setup

Install Python 3 with pip and [Ollama](https://ollama.com/). This worktree's deterministic tests were run with Python 3.14.0. Run commands below from the repository root.

```sh
git clone https://github.com/soymilk924/RD-Olympus.git
cd RD-Olympus
python3 -m pip install -r requirements.txt
ollama pull llama3.2
```

`requirements.txt` currently lists only the Python `ollama` package. Keep Ollama running, using its desktop application or `ollama serve` if a server is not already running. The code requests the model name `llama3.2`; the tested local installation resolves it to `llama3.2:latest`.

On Windows, replace `python3` with the command or full executable path for your installed Python. If using PowerShell with a quoted executable path, invoke it with `&`. A launcher or Windows Store alias may not resolve to the intended installation.

The clone command retrieves the shared repository's default branch. This README describes the Yvette worktree as well as pending integration boundaries; confirm which reviewed branch contains the writer and its tests before following their test commands.

## Usage

### Process a JSON batch

Input must be a JSON list. Each record requires a nonempty `message` string and a `sender` string. `time` and `location` are optional metadata. This example shows the accepted input structure, not generated output:

```json
[
  {
    "time": "2027-01-12 08:40",
    "sender": "555-0142",
    "location": {
      "latitude": 47.6097,
      "longitude": -122.3331,
      "accuracy_m": 800
    },
    "message": "We are 40 people trapped in Walmart with no clean water since the storm."
  }
]
```

`location` may be `null`. It represents an estimated phone location, not necessarily the incident location. `accuracy_m` describes the estimate's radius in meters; the current application retains this metadata without validating or geocoding it.

Use a disposable test checkout with `data/posts.json` containing `[]` for a fresh batch. Preserve any existing message log and checkpoint before preparing a fresh test; do not clear a working team's data.

```sh
python3 main.py data/test_messages.json
```

The application refuses a new batch when saved posts already exist. To resume an interrupted batch with an existing checkpoint, rerun the same input command. After processing, the application saves posts and generates reports. If only report generation failed, use `--report-only` rather than reprocessing the messages.

### Type messages interactively

```sh
python3 main.py
```

At the prompt:

| Input | Behavior |
|---|---|
| A message | Process and append it to the saved message log |
| `demo` | Process the sample posts from `data/cases.json` into the current log |
| `report` | Generate reports from saved posts and print the situation report |
| `quit` or `exit` | End the session |

Typing a message alone does not regenerate the report. Run `report` when ready. Use `demo` in a test checkout because it adds records to the current log.

### Regenerate reports from saved posts

```sh
python3 main.py --report-only
```

This skips message processing, but claim verification and report ordering may still call Ollama.

### Saved files and report layout

| File | Purpose |
|---|---|
| `data/posts.json` | Processed message log, extracted details, incident links, and sender metadata |
| `data/report.txt` | Draft situation report for coordinator review |
| `data/review_notes.txt` | Separate draft note containing `review` and `unusual` messages |
| `data/.batch_checkpoint.json` | Batch progress and input identity used for resumption |

Generated reports and the checkpoint are ignored by Git. The message log is tracked, so inspect Git status after running batches.

The situation report starts with `DRAFT situation report, for coordinator review. Not sent to anyone.` Area headings contain incident message counts and IDs, followed by accepted `Needs` and `Damage` claims with source IDs. Counts represent messages in the incident group, not independently verified witnesses or summed resource quantities.

## Project structure

```text
RD-Olympus/
  main.py                    # CLI, batch processing, report assembly, persistence
  requirements.txt           # Python dependencies
  llm/
    language.py              # Language detection and translation
    privacy.py               # Personal-detail detection and redaction
    sorter.py                # Need, urgency, and routing decisions
    details.py               # Structured message information extraction
    duplicates.py            # Incident matching
    report_writer.py         # Source-grounded report claims
    fact_check.py            # Claim verification against numbered sources
    utils.py                 # Shared data, text, and location helpers
  data/
    posts.json               # Saved processed messages
    cases.json               # Ten supplied tool cases and source information
    integration_cases.json   # 52-message hospital/school integration scenario
    test_messages.json       # 52-message mall/bridge/shelter scenario
    test_answer_key.json     # Expected groups for test_messages.json
    my_cases/                # Additional standalone tool cases
  test_report_writer.py      # Independent writer regressions and live benchmark
  test_integration.py        # Mocked pipeline and component regressions
  test_duplicates.py         # Individual incident-matching scenarios
  test_duplicates_batch.py   # Repeated-message grouping scenarios
  score.py                   # Standalone tool scoring
  check_results.py           # Saved batch output checks against the answer key
```

## Testing

### Deterministic report regressions and mocked integration

These commands require the Python dependency but no running Ollama server. Tests keep their fixtures in memory or temporary directories rather than replacing project data.

```sh
python3 -B -m unittest test_report_writer -v
python3 -B -m unittest test_integration -v
```

The verified results are 60 passing report-writer tests and 12 passing existing mocked integration tests. These cover source fidelity, quantities, offers versus requests, deliveries, later details, placeholders, optional extracted data, privacy safeguards, input validation, and pipeline behavior. Passing mocked tests does not establish full-system accuracy.

### Live writer benchmark

With Ollama and `llama3.2` available:

```sh
python3 -B test_report_writer.py --live
```

This runs two independent calls for each of six representative scenarios and prints raw model responses and final claims. The recorded benchmark passed 12/12 checks. Offer-only string formatting is checked separately without a model call. The sample is small and does not establish a general reliability percentage.

### Standalone tools and grouping

```sh
python3 score.py sorter
python3 score.py privacy
python3 score.py language
python3 score.py details
python3 score.py fact_check
python3 test_duplicates.py
python3 test_duplicates_batch.py
```

These checks can call Ollama. `score.py` uses the supplied cases plus available cases in `data/my_cases/`; it also accepts `given` or `mine` to select a set. It has no report-writer scorer. The duplicate scripts print their scenario results; inspect the output rather than assuming process completion means every case passed.

### Full batch checks

In a disposable checkout prepared with an empty message log:

```sh
python3 main.py data/test_messages.json
python3 check_results.py
```

`test_messages.json` contains 52 messages: three repeated incidents with intended counts of 20, 15, and 10; four single incidents; two unusual messages; and one unbelievable message. `test_answer_key.json` records the intended grouping independently of program output. `check_results.py` checks saved-message counts, grouping, report headings, review routing, and selected privacy strings. Read every report claim against its cited sources as well.

`data/integration_cases.json` is a different 52-message scenario involving Central Hospital, Lincoln School, and other locations. It can be passed to `main.py` in a separate fresh test checkout, but `check_results.py` uses the answer key for `test_messages.json`, not this alternative scenario.

A complete live batch run with coordinated grouping, report assembly, offer/delivery presentation, and Q&A remains pending. No such full-system result is claimed here.

## Known limitations

- This is a local command-line prototype. Live SMS ingestion, automatic dispatch, and responder messaging are not implemented.
- Classification, translation, extraction, grouping, and verification can be wrong. Human coordinators must review the draft and its sources.
- The current caller does not pass structured posts to the writer. Its direct-copy shortcut can label offers as needs; its category inference can label sinkholes as needs; resource-level suppression can discard distinct claims. These are confirmed integration issues, not completed fixes.
- Production display of offers and completed deliveries requires coordinated caller changes. The writer supports opt-in `offers` and `deliveries` output, but `main.py` still uses the default needs/damage contract.
- Source selection is conservative and rule-based. It may omit unusual wording or unsafe mixed clauses and retain paraphrased duplicates. Conflicting updates are not reconciled automatically.
- Privacy detection is not guaranteed. The saved post log retains sender metadata and should not be treated as a public report.
- Grouping improvements and follow-up Q&A require team integration and testing. Angie and Jasmine must confirm the Q&A interface and documentation.
- The demo video and thumbnail are temporary markers awaiting production.

## Data attribution

`data/cases.json` includes source references and licensing information for examples from the [Disaster Response Messages dataset](https://github.com/rmunro/disaster_response_messages). Its records identify the source material as CC BY 4.0. Consult those records when reusing the examples; this attribution is not a license declaration for the entire repository.
