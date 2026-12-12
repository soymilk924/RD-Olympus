# Follow-up Q&A: handover notes for integration

Owner: Angie. Branch: `p3-follow-up-qa`.

## New files (nothing existing was changed)
| File | What it is |
|---|---|
| `llm/follow_up.py` | The follow-up Q&A module |
| `test_follow_up.py` | Offline checks plus live checks with llama3.2 |
| `data/follow_up_sample_posts.json` | 15 sample processed posts, used only by the tests |
| `FOLLOW_UP_QA.md` | These notes |

No new dependencies: it uses `ollama` (already in requirements.txt) and `llm/utils.py`.

## How main.py calls it
```python
from llm.follow_up import run_follow_up

run_follow_up()          # reads data/posts.json
run_follow_up(posts)     # or pass the posts list main.py already has in memory
```
It runs a terminal chat ("Your question:") and returns when the user types `exit`.
`reset` starts a new conversation. It never raises on bad input or when Ollama is down.

Input: the same list of post dicts main.py saves in `data/posts.json`. Fields it reads:
`id, text, route, duplicate_of, kind, places, needs, amounts, times, need_type, urgency`.
`sender` is read only to make sure it never appears in an answer. It is never sent to the LLM.

How it's started: type `qa` at the ReliefDesk prompt (`python3 main.py`). The `qa` command in
`main.py` loads the saved posts and calls `run_follow_up(posts)`. No report has to be generated first.
See `docs/phase3-qa-interface.md` for the data `main.py` passes in.

## How it works
- Python groups posts into incidents (a post plus its `duplicate_of` posts, the same rule as
  `group_by_area` in main.py) and works out every count. These go into a fact sheet.
- The fact sheet and the conversation history go to `ollama.chat()` (llama3.2, temperature 0).
- Questions asking for names, phone numbers or contact details are answered by code, and so are
  questions about an unverified message (the reply always says it is unverified).
- Each answer is checked: every number must appear in the fact sheet or the question, and no
  phone number, email or sender may appear, and an item that was only offered may not be called
  a request. A failed answer is retried once, then replaced with
  "I couldn't give a reliable answer". Failed answers are never kept in the history.
- History keeps the last 6 question/answer pairs and is cleared by `reset`.

## Running the tests
```
python3 test_follow_up.py --offline     # no Ollama needed
python3 test_follow_up.py --runs 3      # offline checks + 20 live conversations, 3 times
python3 test_follow_up.py --save        # also writes follow_up_test_results.txt
```

## Known limitations
- Answers are only as good as the processed data. If grouping splits one incident in two, the
  counts in answers will follow that split.
- The number check catches made-up digits, not made-up words ("dozens").
- The live checks look for key facts in the answer, so a correct answer worded unusually can fail.
