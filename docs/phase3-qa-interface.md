# Follow-up Q&A integration

The proposed Python entry point is `llm.follow_up.run_session(incidents)`. The
`qa` command in `main.py` loads the current processed message log, prepares
incident data, calls `run_session`, and resumes its prompt when the function
returns. The Q&A module owns questions, conversation history, reset, exit, and
direct model calls through `ollama.chat()`. The callable name and module path
can be adjusted in `main.run_qa()` when Angie's implementation is available.

## Sample input

`incidents` is a list of dictionaries. The JSON below shows the corresponding
values for a request and an offer linked to the same incident.

```json
[
  {
    "incident_id": 1,
    "area": "CENTRAL HOSPITAL",
    "messages": [
      {
        "id": 1,
        "text": "Central Hospital needs 10 liters of drinking water.",
        "kind": "request",
        "need_type": "food_water",
        "places": ["Central Hospital"],
        "needs": ["drinking water"],
        "amounts": ["10 liters"],
        "times": []
      },
      {
        "id": 2,
        "text": "Volunteers can offer 5 liters of drinking water at Central Hospital.",
        "kind": "offer",
        "need_type": "food_water",
        "places": ["Central Hospital"],
        "needs": ["drinking water"],
        "amounts": ["5 liters"],
        "times": []
      }
    ]
  }
]
```

The incident ID is the root post ID. Use message IDs as source references and
keep separate incidents in the same area distinct. Treat `kind` as the message
type. In these examples, the same resource appears in `needs` for both the
request and the offer. Missing extracted lists are empty. Older posts may have
a missing `kind` or `need_type`, represented as `None` in Python.

The handoff contains reportable posts only. It uses the existing redacted text
and details extracted from that text. It excludes raw incoming messages, sender
identifiers, phone-network locations, and posts routed to the review side note.
A Q&A session reads the saved posts directly and does not rebuild the report.

## Integration check

```sh
python3 -B -m unittest test_integration.FollowUpIntegrationTest -v
```

These tests substitute a Q&A callable and verify the data passed to it and
the return to the main prompt. After the real module is integrated, enter `qa`
after processing test messages, ask about the amount requested, follow up
about the amount offered, and exit back to the main prompt.
