"""Run ReliefDesk interactively or process a JSON file of relief messages."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from llm.details import extract_details
from llm.duplicates import find_duplicate
from llm.fact_check import check_report
from llm.language import process_post
from llm.privacy import redact
from llm.report_writer import write_incident
from llm.sorter import classify_post
from llm.utils import DATA_FOLDER, load_data, save_data, split_sentences

UNKNOWN_AREA = "Place not given"
REPORT_FILE = "report.txt"
REVIEW_FILE = "review_notes.txt"
CHECKPOINT_FILE = ".batch_checkpoint.json"
REPORT_CATEGORIES = {"needs": "Needs", "damage": "Damage", "offers": "Offers", "deliveries": "Deliveries"}


def area_name(post):
    """Use the first named place from the redacted message."""
    return post["places"][0] if post["places"] else UNKNOWN_AREA


def process_message(record, posts):
    language = process_post(record["message"])
    text = redact(language["english"])["redacted_text"]
    sender = record.get("sender")
    if sender:
        # Guard against a short or unusual sender number the redactor may miss.
        text = re.sub(r"(?<!\w)" + re.escape(sender) + r"(?!\w)", "[PHONE]", text)

    classification = classify_post(text)
    post = {
        "id": max((post["id"] for post in posts), default=0) + 1,
        "text": text,
        "sender": sender,
        "time": record.get("time"),
        "location": record.get("location"),
        "language": language["language"],
        **classification,
        "duplicate_of": None,
    }
    if classification["route"] == "report":
        details = extract_details(text)
        post.update(details)
        eligible = [previous for previous in posts if previous.get("route", "report") == "report"]
        duplicate = find_duplicate(
            text, post["need_type"], post["kind"], post["places"], eligible
        )
        post["duplicate_of"] = duplicate["duplicate_of"]
    return post


def handle_post(message):
    posts = load_data("posts.json")
    post = process_message({"message": message}, posts)
    posts.append(post)
    save_data("posts.json", posts)
    if post["duplicate_of"] is not None:
        return f"logged #{post['id']}: same as #{post['duplicate_of']}"
    if post["route"] != "report":
        return f"logged #{post['id']}: {post['route']}"
    summary = ", ".join([post["need_type"], post["urgency"], post["kind"], area_name(post)])
    return f"logged #{post['id']}: {summary}"


def group_by_area(posts):
    incidents = {}
    for post in posts:
        if post.get("route", "report") != "report":
            continue
        root_id = post["duplicate_of"] or post["id"]
        incidents.setdefault(root_id, []).append(post)

    areas = {}
    for incident in incidents.values():
        original = incident[0]
        # Group by capitalization consistently while keeping separate incidents.
        area = " ".join(area_name(original).upper().split())
        areas.setdefault(area, []).append(incident)
    return areas


def incident_message(post):
    """Copy the redacted fields used by the report writer and Q&A."""
    return {
        "id": post["id"],
        "text": post["text"],
        "kind": post.get("kind"),
        "need_type": post.get("need_type"),
        "places": list(post.get("places", [])),
        "needs": list(post.get("needs", [])),
        "amounts": list(post.get("amounts", [])),
        "times": list(post.get("times", [])),
    }


def qa_posts(posts):
    """Copy redacted posts and routing information for run_follow_up."""
    if not isinstance(posts, list) or any(not isinstance(post, dict) for post in posts):
        raise ValueError("Expected a list of saved messages.")

    safe_posts = []
    for post in posts:
        route = post.get("route", "report")
        safe_post = {"id": post["id"], "text": post["text"], "route": route}
        if route == "report":
            safe_post.update(incident_message(post))
            safe_post.update(
                duplicate_of=post.get("duplicate_of"),
                kind=post.get("kind") or "report",
                need_type=post.get("need_type") or "other",
                urgency=post.get("urgency"),
            )
        safe_posts.append(safe_post)
    return safe_posts


def run_qa():
    """Start a Q&A session using the current log and return to the main prompt."""
    try:
        posts = qa_posts(load_data("posts.json"))
    except FileNotFoundError:
        posts = []
    except (OSError, ValueError, KeyError, TypeError):
        print("Could not read saved incidents for Q&A. Check data/posts.json.")
        return

    if not posts:
        print("No processed messages yet. Process messages before starting Q&A.")
        return

    try:
        from llm.follow_up import run_follow_up
    except ImportError:
        print("Follow-up Q&A module is unavailable.")
        return

    try:
        run_follow_up(posts)
    except (EOFError, KeyboardInterrupt):
        print()
    except (ValueError, ConnectionError):
        print("The Q&A session could not continue. Try starting it again.")


_REPORT_PLACEHOLDER = re.compile(r"\[(?:NAME|PERSON|PHONE|EMAIL)\]", re.IGNORECASE)


def verified_section(area, incident):
    posts = [incident_message(post) for post in incident]
    evidence = [{"id": post["id"], "text": post["text"]} for post in posts]
    texts = list(dict.fromkeys(post["text"] for post in evidence))
    section = write_incident(area, texts, posts=posts, include_resources=True)
    lines = {label: [] for label in REPORT_CATEGORIES.values()}
    for category, label in REPORT_CATEGORIES.items():
        for draft in section.get(category, []):
            for sentence in split_sentences(draft):
                if _REPORT_PLACEHOLDER.search(sentence):
                    continue
                checked = check_report(sentence, evidence)["claims"]
                if len(checked) != 1 or checked[0]["status"] != "supported":
                    continue
                ids = ", ".join(f"#{post_id}" for post_id in checked[0]["post_ids"])
                lines[label].append(f"{sentence} ({ids})")
    return lines


def build_report(posts=None, *, progress=False):
    """Write one entry per incident, with a separate count and sources per claim."""
    if posts is None:
        posts = load_data("posts.json")
    lines = ["DRAFT situation report, for coordinator review. Not sent to anyone."]
    areas = group_by_area(posts)
    total_incidents = sum(len(incidents) for incidents in areas.values())
    incident_number = 0
    for area, incidents in areas.items():
        area_lines = []
        for incident in incidents:
            incident_number += 1
            count = len(incident)
            ids = ", ".join(f"#{post['id']}" for post in incident)
            incident_label = f"{area}, {count} message(s), {ids}"
            if progress:
                print(
                    f"Checking incident {incident_number}/{total_incidents} ({incident_label})...",
                    flush=True,
                )
            try:
                section = verified_section(area, incident)
            except ValueError as error:
                raise ValueError(f"Incident {incident_number} ({incident_label}): {error}") from error
            if not any(section.values()):
                if progress:
                    print("  No verified claims for this group.", flush=True)
                continue
            label = "message" if count == 1 else "messages"
            area_lines.append(f"{count} {label}: {ids}")
            for category, claims in section.items():
                if claims:
                    area_lines.append(f"{category}: " + " ".join(claims))
        if area_lines:
            lines.extend(["", area, *area_lines])
    return "\n".join(lines) + "\n"


def write_reports(posts, *, progress=False):
    report = build_report(posts, progress=progress)
    notes = ["DRAFT side note for authorities. These reports need verification."]
    for post in posts:
        if post.get("route") in ("review", "unusual"):
            notes.append(f"#{post['id']}: {post['text']}")
    (DATA_FOLDER / REPORT_FILE).write_text(report, encoding="utf-8")
    (DATA_FOLDER / REVIEW_FILE).write_text("\n".join(notes) + "\n", encoding="utf-8")
    return report


def load_messages(path):
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("The input JSON must contain a list of message objects.")
    for index, record in enumerate(records, 1):
        if not isinstance(record, dict):
            raise ValueError(f"Message {index} must be a JSON object.")
        if not isinstance(record.get("message"), str) or not record["message"].strip():
            raise ValueError(f"Message {index} must have a nonempty message field.")
        if not isinstance(record.get("sender"), str):
            raise ValueError(f"Message {index} must have a sender string.")
    return records


def save_checkpoint(path, source_hash, posts):
    temp_path = None

    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False
        ) as temp:
            temp_path = Path(temp.name)
            json.dump(
                {"source": source_hash, "posts": posts},
                temp,
                ensure_ascii=False
            )
            temp.flush()

        temp_path.replace(path)

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def run_batch(path):
    records = load_messages(path)
    if load_data("posts.json"):
        raise ValueError("There are saved posts. Use --report-only, or start a new batch in an empty test copy.")

    checkpoint = DATA_FOLDER / CHECKPOINT_FILE
    source_hash = hashlib.sha256(json.dumps(records, sort_keys=True).encode("utf-8")).hexdigest()
    posts = []
    if checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if saved["source"] != source_hash:
            raise ValueError("The saved batch belongs to a different input. Resume with that input or use a new test copy.")
        posts = saved["posts"]

    print(f"Loaded {len(records)} messages from {path.name}.", flush=True)
    if posts:
        print(f"Resuming after {len(posts)} saved messages.", flush=True)
    for index in range(len(posts), len(records)):
        print(f"Processing message {index + 1}/{len(records)}...", flush=True)
        try:
            posts.append(process_message(records[index], posts))
        except (ValueError, ConnectionError, NotImplementedError) as error:
            raise ValueError(f"Message {index + 1} could not be processed. {error}") from error
        save_checkpoint(checkpoint, source_hash, posts)

    save_data("posts.json", posts)
    checkpoint.unlink(missing_ok=True)
    print(f"Saved {len(posts)} messages to data/posts.json.", flush=True)
    generate_reports(posts)


def generate_reports(posts):
    print("Writing and fact-checking the situation report...", flush=True)
    write_reports(posts, progress=True)
    print(f"See data/{REPORT_FILE} and data/{REVIEW_FILE}.")


def run(command):
    try:
        if command.lower() == "report":
            print(write_reports(load_data("posts.json")), end="")
        else:
            print(handle_post(command))
    except (ValueError, ConnectionError, NotImplementedError) as error:
        print("Sorry, we couldn't process this.", error)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, help="JSON file containing relief messages")
    parser.add_argument("--report-only", action="store_true", help="generate reports from the saved message log")
    args = parser.parse_args(argv)
    if args.input is not None and args.report_only:
        parser.error("--report-only uses saved posts and cannot be combined with an input file")
    if args.input is not None or args.report_only:
        try:
            if args.report_only:
                generate_reports(load_data("posts.json"))
            else:
                run_batch(args.input)
        except (OSError, ValueError, ConnectionError) as error:
            parser.exit(1, f"{parser.prog}: {error}\n")
        return

    print("ReliefDesk. Type a post, demo, report, qa, or quit. Nothing is sent to responders.")
    while True:
        try:
            message = input("\n> ").strip()
        except EOFError:
            break
        if message.lower() in ("quit", "exit"):
            break
        if message.lower() == "demo":
            for case in load_data("cases.json")["cases"]:
                run(case["post"])
        elif message.lower() == "qa":
            run_qa()
        elif message:
            run(message)


if __name__ == "__main__":
    main()
