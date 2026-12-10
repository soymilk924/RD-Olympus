# Follow-up Q&A integration

Type `qa` at the ReliefDesk prompt after processing messages. The command in
`main.py` loads the saved posts and calls `llm.follow_up.run_follow_up(posts)`.
The module handles the conversation through `ollama.chat()`. Type `reset` to
clear the conversation or `exit` to return to the ReliefDesk prompt. A session
reads the saved posts directly and does not rebuild the report.

## Data passed to Q&A

The input is a list of redacted post dictionaries. Here is a request and an
offer linked to the same incident.

```json
[
  {
    "id": 1,
    "text": "Central Hospital needs 10 liters of drinking water.",
    "route": "report",
    "duplicate_of": null,
    "kind": "request",
    "need_type": "food_water",
    "urgency": "high",
    "places": ["Central Hospital"],
    "needs": ["drinking water"],
    "amounts": ["10 liters"],
    "times": []
  },
  {
    "id": 2,
    "text": "Volunteers can offer 5 liters of drinking water at Central Hospital.",
    "route": "report",
    "duplicate_of": 1,
    "kind": "offer",
    "need_type": "food_water",
    "urgency": "normal",
    "places": ["Central Hospital"],
    "needs": ["drinking water"],
    "amounts": ["5 liters"],
    "times": []
  }
]
```

The Q&A module groups reportable posts by `duplicate_of` or the original
post ID. It uses `kind` to distinguish requests from offers. Review and unusual
messages carry only their ID, route, and redacted text so the module can count
them and distinguish them from confirmed incidents.

The handoff excludes raw incoming messages, sender identifiers, and
phone-network locations. See [Angie's module handover](../FOLLOW_UP_QA.md) for
conversation behavior and limitations.

## Integration checks

```sh
python3 -B -m unittest test_integration.FollowUpIntegrationTest -v
python3 -B test_follow_up.py --offline
```

To try the integrated terminal with sample data, use an isolated checkout with
`data/follow_up_sample_posts.json` copied to `data/posts.json`. Run
`python3 main.py`, type `qa`, ask what happened at Roosevelt Community Center,
then ask how many families need food there. Type `reset` or `exit` to verify
the session controls. Keep the sample posts in the test checkout.
