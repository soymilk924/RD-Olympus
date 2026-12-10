"""Checks a full ReliefDesk run against the answer key.

How to use it:
  1. Start with an empty data/posts.json (it should contain just [])
  2. Run main.py on data/test_messages.json, so it writes data/posts.json and data/report.txt
  3. Run:  python3 check_results.py

The test key (data/test_answer_key.json) was written up from how the test file was designed, not by
running the program, so it says what SHOULD happen. Post ids are the position of each message in the test file.
"""
import json
from pathlib import Path

DATA = Path(__file__).parent / "data"
SIDE_NOTE = DATA / "review_notes.txt"   # change this if the team saves the side note somewhere else
REPEATED = {"A": 20, "B": 15, "C": 10}
SINGLES = ["D", "E", "F", "G"]
UNUSUAL = ["U1", "U2"]

passed = 0
failed = 0


def check(ok, what):
    """Prints PASS or FAIL for one check and counts it."""
    global passed, failed
    if ok:
        passed += 1
        print("PASS  " + what)
    else:
        failed += 1
        print("FAIL  " + what)


def read_text(path):
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


key = json.loads((DATA / "test_answer_key.json").read_text(encoding="utf-8"))
posts = json.loads((DATA / "posts.json").read_text(encoding="utf-8"))
report = read_text(DATA / "report.txt")
side_note = read_text(SIDE_NOTE)

# Which group each post id belongs to, e.g. {1: "A", 2: "B", ...}
group_of = {}
for item in key["posts"]:
    group_of[item["id"]] = item["group"]

# The "root" of a post is the first post of its incident: itself, or the post it duplicates.
root_of = {}
for post in posts:
    if post.get("duplicate_of"):
        root_of[post["id"]] = post["duplicate_of"]
    else:
        root_of[post["id"]] = post["id"]

# Which groups ended up under each root, e.g. {1: ["A", "A", "A"], 7: ["B"]}
groups_under_root = {}
for post_id in root_of:
    root = root_of[post_id]
    if root not in groups_under_root:
        groups_under_root[root] = []
    groups_under_root[root].append(group_of.get(post_id, "?"))

print("=== Saving every message ===")
check(len(posts) == len(key["posts"]),
      "all " + str(len(key["posts"])) + " messages were saved in posts.json (found " + str(len(posts)) + ")")
check(all("sender" in post for post in posts),
      "every saved post keeps its sender, so a human can contact them later")

print("\n=== Repeated incidents: each should be ONE incident ===")
for group in REPEATED:
    roots = set()
    for post_id in group_of:
        if group_of[post_id] == group and post_id in root_of:
            roots.add(root_of[post_id])
    mixed = False
    for root in roots:
        for other in groups_under_root[root]:
            if other != group:
                mixed = True
    check(len(roots) == 1, group + " (" + str(REPEATED[group]) + " messages) became 1 incident (found "
          + str(len(roots)) + ")")
    check(not mixed, group + " was not joined with a different incident")

print("\n=== Single incidents and unusual messages: each should stay on its own ===")
for group in SINGLES + UNUSUAL:
    for post_id in group_of:
        if group_of[post_id] == group and post_id in root_of:
            alone = groups_under_root[root_of[post_id]] == [group]
            check(alone, group + " (post #" + str(post_id) + ") was not merged into another incident")

print("\n=== The report ===")
check(report.startswith("DRAFT"), "report.txt exists and starts with the DRAFT line")
for word in ["NORTHGATE", "RAINIER", "ROOSEVELT"]:
    check(word in report.upper(), "the report has a section for " + word)

print("\n=== Unbelievable message ===")
check("octopus" not in report.lower(), "the octopus message is NOT in the report")
check("octopus" in side_note.lower(), "the octopus message IS in the side note (" + SIDE_NOTE.name + ")")

print("\n=== Privacy ===")
for detail in key["private_details"]:
    check(detail not in report and detail not in side_note,
          "'" + detail + "' does not appear in the report or side note")

print("\nScore: " + str(passed) + "/" + str(passed + failed))
print("Also read report.txt yourself: every fact must come from the messages, and each repeated")
print("incident should say how many messages reported it.")

