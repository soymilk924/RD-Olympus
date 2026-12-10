"""Run ReliefDesk interactively or process a JSON file of relief messages."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from llm.details import extract_details
from llm.duplicates import find_duplicate, normalize_text
from llm.fact_check import check_report, has_damage_evidence
from llm.language import process_post
from llm.privacy import redact
from llm.report_writer import write_incident
from llm.sorter import classify_post
from llm.utils import DATA_FOLDER, load_data, save_data, split_sentences

UNKNOWN_AREA = "Place not given"
REPORT_FILE = "report.txt"
REVIEW_FILE = "review_notes.txt"
CHECKPOINT_FILE = ".batch_checkpoint.json"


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


_REPORT_PLACEHOLDER = re.compile(r"\[(?:NAME|PHONE|EMAIL)\]", re.IGNORECASE)
_RESOURCE = re.compile(
    r"\b(?:need|send|bring|deliver|provide) (water|food|medicine|blankets|shelter|rescue)\b"
)


def source_need(text):
    normalized = normalize_text(text)
    matches = set(_RESOURCE.findall(normalized))
    return next(iter(matches)) if len(matches) == 1 else None


def verified_section(area, incident):
    evidence = [{"id": post["id"], "text": post["text"]} for post in incident]
    texts = list(dict.fromkeys(post["text"] for post in evidence))
    lines = {"Needs": [], "Damage": []}
    seen = set()
    covered_needs = set()

    def add_claim(text, *, source_ids=None):
        if _REPORT_PLACEHOLDER.search(text):
            return
        if has_damage_evidence(text):
            category = "Damage"
        else:
            # A shortage or request can be mislabeled in the draft.
            category = "Needs"
        key = text.casefold().rstrip(".!?: ")
        resource = source_need(text) if category == "Needs" else None
        if key in seen or (resource and resource in covered_needs):
            return
        if source_ids is None:
            checked = check_report(text, evidence)["claims"]
            if len(checked) != 1 or checked[0]["status"] != "supported":
                return
            source_ids = checked[0]["post_ids"]
        seen.add(key)
        if resource:
            covered_needs.add(resource)
        ids = ", ".join(f"#{post_id}" for post_id in source_ids)
        lines[category].append(f"{text} ({ids})")

    # Lead with a source sentence for an explicitly stated supply or rescue
    # request. Prefer a witness that gives the affected count.
    source_sentences = {}
    for post in evidence:
        for sentence in split_sentences(post["text"]):
            if not _REPORT_PLACEHOLDER.search(sentence):
                source_sentences.setdefault(sentence, []).append(post["id"])
    for sentence in sorted(
        source_sentences,
        key=lambda text: not any(word.isdigit() for word in normalize_text(text).split()),
    ):
        if source_need(sentence):
            add_claim(sentence, source_ids=source_sentences[sentence])

    if len(source_sentences) == 1 and covered_needs:
        return lines

    section = write_incident(area, texts)
    for sentences in section.values():
        for draft in sentences:
            for sentence in split_sentences(draft):
                # A fuller source sentence for this resource is already cited.
                draft_topics = set(normalize_text(sentence).split())
                if draft_topics & covered_needs and not has_damage_evidence(sentence):
                    continue
                add_claim(sentence)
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
                    print("  No verified needs or damage for this group.", flush=True)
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

    print("ReliefDesk. Type a post, demo, report, or quit. Nothing is sent to responders.")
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
        elif message:
            run(message)


if __name__ == "__main__":
    main()
