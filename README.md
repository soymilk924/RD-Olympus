# RD-Olympus — ReliefDesk

ReliefDesk is a UW TECHIN 509 team project for disaster-relief coordinators. It processes typed messages or JSON batches, organizes related messages into incidents, writes a draft situation report, and supports follow-up questions about saved messages. It does not receive live SMS or send assistance automatically.

**Integration preview:** the combined processing and `qa` commands described here are published on [`jasmine/p3-integration-review`](https://github.com/soymilk924/RD-Olympus/tree/jasmine/p3-integration-review), inspected at `be6b140`. This README is maintained on `yvette/p3-report-readme`; updating the documentation does not add the integration code to that individual branch. Yuqing's newer grouping, translation/extraction, and privacy updates are published on `yuqing/incident-grouping` at `296c949` but are not yet included in that integration commit. Final combined end-to-end testing remains pending.

[![Watch the ReliefDesk project demo](docs/assets/reliefdesk-demo-thumbnail.png)](https://github.com/user-attachments/assets/b855c18a-472a-4b30-8c19-1500059e52e9)

**Demo video:** [Watch the ReliefDesk project demo](https://github.com/user-attachments/assets/b855c18a-472a-4b30-8c19-1500059e52e9) — 52.174 seconds, 7.396 MB, and 960 × 540; within the five-minute limit.

The recording shows message processing, report checks, and interactive Q&A with follow-up questions. Its displayed 24/24 checker result is evidence of the recorded run, not an independently rerun result for the published integration commit. The thumbnail is an unaltered frame from the existing title slide.

## What ReliefDesk does

- Detects language and translates messages into English, checking that digit sequences survive translation.
- Redacts detected names, phone numbers, and email addresses before downstream processing.
- Classifies need type and urgency, and routes unusual or unbelievable messages for separate review.
- Extracts message purpose (`request`, `offer`, or `report`), places, resources, quantities, and times.
- Links related messages using `duplicate_of` and groups incidents by area, retaining individual source messages.
- Selects source-grounded claims for **Needs**, **Damage**, **Offers**, and **Deliveries**, with message counts and source IDs.
- Answers follow-up questions about saved messages, with conversation context and checks for unsupported numbers, contact details, and offer/request confusion.
- Saves batch progress and supports report regeneration without reprocessing messages.

These are decision-support tools. Coordinators must review reports and answers against their sources.

## Workflow

```mermaid
flowchart TD
    A[Typed message or JSON batch] --> B[Detect language and translate]
    B --> C[Redact personal details]
    C --> D[Classify need, urgency, and route]
    D -->|Report| E[Extract details and match incidents]
    E --> F[Save processed messages]
    D -->|Unusual or review| F
    F -->|report or completed batch| G[Select and verify source claims]
    G --> H[Draft situation report and review notes]
    F -->|qa| I[Build incident facts from saved messages]
    I --> J[Answer with recent conversation context]
    J --> K[Check answer or return a fallback]
```

### Language, privacy, and saved information

Processing uses Ollama with `llama3.2`. Translation and privacy detection see incoming text; later modules receive redacted text. Privacy checks combine model output with contact-format rules and try to retain places and quantities. Digit checks do not prove that a translation preserved every fact.

`data/posts.json` retains sender and input metadata so a human can follow up by message ID. It is not an anonymous public report. The integrated Q&A handoff excludes sender identifiers, phone-network locations, and raw incoming-message fields. Report and Q&A privacy safeguards still require human review.

Extraction returns `kind`, `places`, `needs`, `amounts`, and `times`. The `needs` field can contain resources requested **or offered**; `kind` distinguishes the purpose. Source text remains the factual authority because extracted fields can be wrong.

Incidents are displayed under their first extracted place, or `PLACE NOT GIVEN`. Phone-coordinate metadata is retained but is not used as a substitute for the incident location. Yuqing has published further grouping corrections, but the inspected integration branch still has the earlier grouping module. Until those updates are integrated and tested together, do not assume equivalent places or cross-category reports are always grouped correctly.

Messages routed as `unusual` or `review` are excluded from the situation report and included in `data/review_notes.txt`, the draft side note for authorities. A review label means the claim needs verification, not that it has been disproved.

### Source-grounded reports

The writer copies relevant source clauses, preserving quantities, units, resource associations, negation, and uncertainty. It retains distinct later details, rising-water updates, and safely separable medical descriptions. It does not sum resource quantities or fill missing measurements. Ollama can order selected needs/damage claims but cannot rewrite them or remove them from the writer's result.

Jasmine's integration passes processed incident dictionaries to the writer with `posts=posts` and `include_resources=True`, then renders Needs, Damage, Offers, and Deliveries separately. Default writer calls still return only needs and damage. The shared post schema is unchanged.

The caller fact-checks each claim and appends source IDs. It can still omit a valid copied clause if verification returns a false negative; verification errors can interrupt report generation. The writer's source-order fallback does not make the whole pipeline independent of Ollama.

## Installation and setup

Install Python 3 with pip and [Ollama](https://ollama.com/). Python 3.14.0 was used for the independently verified writer tests. For a **new checkout of the published integration preview**:

```sh
git clone --branch jasmine/p3-integration-review https://github.com/soymilk924/RD-Olympus.git
cd RD-Olympus
python3 -m pip install -r requirements.txt
ollama pull llama3.2
```

Keep Ollama running through its desktop application or `ollama serve` if a server is not already running. Both processing and Q&A request `llama3.2`; the tested installation resolves it to `llama3.2:latest`. `requirements.txt` lists only `ollama`; Q&A adds no dependency. No project-specific configuration file is present in the inspected branch.

Run commands from the repository root. On Windows, replace `python3` with your working Python command or executable path. Use `&` before a quoted executable path in PowerShell.

## Process messages and generate reports

### JSON batch

Input is a JSON list. Each record requires a nonempty `message` string and a `sender` string. `time` and `location` are optional metadata. For example:

```json
[
  {
    "time": "2027-01-12 08:40",
    "sender": "555-0142",
    "location": null,
    "message": "40 people at Walmart need drinking water."
  }
]
```

A non-null `location` can contain `latitude`, `longitude`, and `accuracy_m`, describing an estimated phone location rather than necessarily the incident location.

Use a disposable test checkout with `data/posts.json` containing `[]` for a fresh batch. Preserve existing logs and checkpoints; do not clear a working team's data.

```sh
python3 main.py data/test_messages.json
```

The program saves processed messages and generates reports. It refuses a new batch when saved posts already exist. Rerun the same input command to resume an interrupted batch checkpoint. If processing completed but reporting failed, regenerate only the reports:

```sh
python3 main.py --report-only
```

### Interactive message processing

```sh
python3 main.py
```

| Input at the ReliefDesk `>` prompt | Behavior |
|---|---|
| A message | Process and append it to the saved log |
| `demo` | Add sample messages from `data/cases.json` to the current log |
| `report` | Generate reports from saved posts and print the situation report |
| `qa` | Enter follow-up Q&A about saved posts |
| `quit` or `exit` | End ReliefDesk |

Typing a message alone does not regenerate reports. Use `demo` only in a test checkout because it adds records to the current log.

### Outputs

| File | Purpose |
|---|---|
| `data/posts.json` | Processed posts, extracted details, incident links, and sender metadata |
| `data/report.txt` | Draft situation report for coordinator review |
| `data/review_notes.txt` | Separate draft note for unusual and review messages |
| `data/.batch_checkpoint.json` | Batch progress and input identity for resumption |

Reports start with `DRAFT situation report, for coordinator review. Not sent to anyone.` Incidents have message counts and source IDs, followed by verified category claims. Message counts are not independently verified witness counts or summed resource quantities.

Reports and checkpoints are ignored by Git; `data/posts.json` is tracked. Inspect Git status after running a batch.

## Follow-up Q&A

On the integration preview, start `python3 main.py`, process messages if needed, and type **`qa` at the ReliefDesk prompt**. Q&A reads `data/posts.json`; a generated report is not required. An empty or missing log produces a no-data message. Malformed saved input produces an error message and returns to the prompt.

Ask a question at `Your question:`. Follow-up questions such as “What do they need?” can refer to earlier turns. Each model request includes up to six previous question/answer pairs. Conversation history exists only for the current session and is not saved to disk.

| Q&A command | Behavior |
|---|---|
| `reset` | Clear conversation history and continue with the same loaded posts |
| `restart` or `new` | Aliases for `reset` |
| `exit`, `quit`, or `q` | Leave Q&A and return to the ReliefDesk prompt |

`reset` does not delete posts, clear reports, or reload data. To ask about newly processed messages, leave Q&A, process them at the main prompt, and enter `qa` again. A new Q&A session starts with empty history. The `reset` command applies inside Q&A, not at the main message prompt.

For standalone Q&A on saved processed posts, `python3 llm/follow_up.py` is also available; leaving that session ends the standalone program. There is no implemented `--ask` flag, and `python3 main.py qa` treats `qa` as an input filename rather than entering chat.

Q&A builds incident facts from saved posts rather than parsing `report.txt`. Python computes incident/message counts. The model is instructed to cite supporting message IDs and distinguish requests from offers. The code checks answers for certain unsupported numbers, contact details, and offer/request errors, retries once, and uses a fallback when necessary. These checks do not establish complete factual correctness or guarantee citations.

### Example conversation using sample data

The following conversation was supplied by Angie from a working sample-data session. It is **not** output from the final 52-message dataset and was not independently replayed during this README review. Answer wording can vary.

**User:** Which areas have reported medical assistance needs?

**Assistant:** Northgate Mall and Roosevelt Community Center have reported medical assistance needs. Specifically, Northgate Mall reported needing ambulances, and Roosevelt Community Center reported needing a midwife and a doctor.

**User:** What kind of assistance do they need?

**Assistant:** Northgate Mall needs rescue and ambulances, while Roosevelt Community Center needs a midwife and a doctor.

**User:** How many ambulances were requested?

**Assistant:** Two ambulances were requested for Northgate Mall.

**User:** What resources have people offered?

**Assistant:** People have offered blankets and hot meals. Specifically, 50 blankets were offered for Roosevelt Community Center, and 200 hot meals were offered for Pike Street.

The integration branch includes the 15 processed sample posts in `data/follow_up_sample_posts.json`. Its interface notes describe using them in a disposable checkout; do not replace a working message log to reproduce this example.

## Project structure

The integration preview provides the runtime and test files below. The demo thumbnail is included with this README.

```text
main.py                       # Processing CLI, reports, and qa command
requirements.txt              # ollama dependency
llm/
  language.py                 # Language detection and translation
  privacy.py                  # Personal-detail redaction
  sorter.py                   # Need, urgency, and route classification
  details.py                  # Structured message extraction
  duplicates.py               # Incident matching
  report_writer.py            # Source-grounded claims and resource categories
  fact_check.py               # Claim verification
  follow_up.py                # FollowUpSession and terminal Q&A
  utils.py                    # Shared data and text helpers
data/
  posts.json                  # Saved processed messages
  cases.json                  # Supplied tool cases and attribution
  test_messages.json          # 52-message mall/bridge/shelter scenario
  test_answer_key.json        # Expected groups for test_messages.json
  integration_cases.json      # Separate 52-message hospital/school scenario
  follow_up_sample_posts.json # 15 processed Q&A sample posts
  my_cases/                   # Additional tool cases
test_report_writer.py         # Writer regressions and live benchmark
test_integration.py           # Mocked component and pipeline checks
test_follow_up.py             # Offline and live Q&A checks
test_duplicates.py            # Individual grouping cases
test_duplicates_batch.py      # Repeated-message grouping batch
score.py                      # Tool scoring
check_results.py              # Saved batch checks against the answer key
FOLLOW_UP_QA.md                # Angie's module handover
docs/phase3-qa-interface.md    # Implemented qa command and data handoff
docs/assets/reliefdesk-demo-thumbnail.png # Original demo title-slide frame
follow_up_test_results.txt    # Published sample-test results
```

## Testing

### Offline and mocked checks

On the integration preview:

```sh
python3 -B -m unittest test_report_writer -v
python3 -B -m unittest test_integration -v
python3 -B test_follow_up.py --offline
```

For just the Q&A command handoff:

```sh
python3 -B -m unittest test_integration.FollowUpIntegrationTest -v
```

Independently verified results have different scopes:

- Yvette's latest individual branch passed **70 writer regressions and 12 existing integration tests** before Q&A integration.
- An earlier documentation review verified that the published Q&A source passed **15 offline checks and 3 mocked Q&A integration tests**, loaded in memory with the published sample fixture. This did not execute a live model or the full processing pipeline.

### Live checks

With Ollama running:

```sh
python3 -B test_report_writer.py --live
python3 -B test_follow_up.py --runs 3
```

The earlier writer benchmark passed 12/12 checks across two runs of six scenarios. Angie's published `follow_up_test_results.txt` reports 15 offline passes and 60 sample-conversation passes across three live runs. Jasmine reports that the integrated `qa` command passed live testing. Those reported Q&A live results were not independently rerun for this README update and are not a general reliability percentage.

### Tools, grouping, and full batches

`score.py` supports `sorter`, `privacy`, `language`, `details`, and `fact_check`; for example, `python3 score.py details given`. It has no report-writer scorer. Existing grouping scripts are `python3 test_duplicates.py` and `python3 test_duplicates_batch.py`. These checks can call Ollama; inspect their printed results.

In a disposable checkout prepared with an empty message log:

```sh
python3 main.py data/test_messages.json
python3 check_results.py
```

The 52-message test contains three repeated incidents with intended counts of 20, 15, and 10; four single incidents; two unusual messages; and one unbelievable message. The checker validates saved counts, grouping, headings, selected privacy strings, and review routing. It does not prove every report fact is correct.

`data/integration_cases.json` is a different 52-message scenario. It can be passed to `main.py` in a separate fresh test checkout, but `check_results.py` uses the answer key for `test_messages.json`. The completed demo displays 52 saved messages, seven reportable incident groups, and a 24/24 checker score. Its source commit is not established by the recording. Final end-to-end testing of the published combined branch after integrating Yuqing's latest fixes is still pending; the 52-message pipeline was not rerun for this documentation update.

## Known limitations

- Translation, redaction, classification, extraction, grouping, report verification, and Q&A can be wrong. Check outputs against the messages; local model use is not an accuracy guarantee.
- Yuqing's grouping fix (`d9522b9`), translation/extraction and review-note changes (`d31a3cc`), and privacy fix (`296c949`) are published on his branch but are absent from the inspected integration branch. Incorrect grouping or upstream processing affects reports and Q&A.
- Report verification can silently discard a valid copied clause or interrupt report generation on an error. The proposed safe handling from the separate combined experiment is not present in Jasmine's inspected caller.
- Q&A uses extracted fields as well as redacted text. Its numeric-membership check cannot prove that quantities belong to the correct resource or that every sentence is supported; citations are requested but not enforced by that check.
- Source selection may omit unusual wording or unsafe mixed clauses and retain paraphrased duplicates. Conflicting updates are not reconciled automatically.
- The saved log retains sender metadata and is not intended for public distribution. Privacy safeguards can miss or over-redact information.
- `FOLLOW_UP_QA.md` still suggests an `ask` command or `--ask` flag; the implemented entry point is `qa`, as documented in `docs/phase3-qa-interface.md`.
- Final combined end-to-end validation remains pending. The recording demonstrates the workflow but is not a guarantee of factual accuracy on other inputs.

## Data attribution

`data/cases.json` identifies examples from the [Disaster Response Messages dataset](https://github.com/rmunro/disaster_response_messages) as CC BY 4.0. Consult those records when reusing the examples; this is not a license declaration for the entire repository.
