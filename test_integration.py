"""Exercise batch wiring and fact-check safeguards without a running Ollama."""

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import main
from llm import details, fact_check, privacy, report_writer, utils


class FollowUpIntegrationTest(unittest.TestCase):
    def test_qa_hands_off_redacted_posts_and_returns_to_prompt(self):
        fields = {
            "route": "report",
            "places": ["Central Hospital"],
            "need_type": "food_water",
            "needs": ["drinking water"],
            "times": [],
        }
        posts = [
            {**fields, "id": 1, "duplicate_of": None,
             "kind": "request", "amounts": ["10 liters"],
             "text": "[NAME] requested 10 liters of drinking water at Central Hospital.",
             "sender": "555-0142", "location": {"latitude": 47.61}, "time": "2027-01-12 08:40",
             "message": "Unredacted incoming message"},
            {**fields, "id": 2, "duplicate_of": 1,
             "kind": "offer", "amounts": ["5 liters"],
             "text": "Volunteers can offer 5 liters of drinking water at Central Hospital."},
            {**fields, "id": 3, "duplicate_of": None,
             "kind": "report", "text": "A stairwell collapsed at Central Hospital."},
            {"id": 4, "route": "review", "text": "An unverified story.",
             "sender": "555-0144"},
            {"id": 5, "route": "unusual", "text": "Unrelated question.",
             "sender": "555-0145"},
        ]
        original = json.loads(json.dumps(posts))
        sessions = []

        def run_follow_up(posts):
            sessions.append(posts)
            self.assertEqual(input("Q&A> "), "exit")

        provider = SimpleNamespace(run_follow_up=run_follow_up)
        with (
            patch.dict("sys.modules", {"llm.follow_up": provider}),
            patch("builtins.input", side_effect=["QA", "exit", "report", "quit"]),
            patch.object(main, "load_data", return_value=posts) as load,
            patch.object(main, "write_reports", return_value="Draft report") as report,
            redirect_stdout(StringIO()),
        ):
            main.main([])

        self.assertEqual(load.call_args_list, [
            unittest.mock.call("posts.json"), unittest.mock.call("posts.json")
        ])
        report.assert_called_once_with(posts)
        self.assertEqual(posts, original)
        self.assertEqual(len(sessions), 1)
        sent = sessions[0]
        self.assertEqual(sent[:2], [
            {"id": 1, "text": posts[0]["text"], "kind": "request", "need_type": "food_water",
             "route": "report", "duplicate_of": None, "urgency": None,
             "places": ["Central Hospital"], "needs": ["drinking water"],
             "amounts": ["10 liters"], "times": []},
            {"id": 2, "text": posts[1]["text"], "kind": "offer", "need_type": "food_water",
             "route": "report", "duplicate_of": 1, "urgency": None,
             "places": ["Central Hospital"], "needs": ["drinking water"],
             "amounts": ["5 liters"], "times": []},
        ])
        self.assertEqual(sent[2]["id"], 3)
        self.assertIsNone(sent[2]["duplicate_of"])
        self.assertEqual(sent[3:], [
            {"id": 4, "route": "review", "text": "An unverified story."},
            {"id": 5, "route": "unusual", "text": "Unrelated question."},
        ])

    def test_qa_uses_source_text_for_requests_instead_of_extracted_context(self):
        from llm import follow_up

        posts = [
            {"id": 21, "kind": "request", "places": ["Northgate Mall"],
             "text": "Please send a boat for 60 people.", "needs": ["boat", "60 people"]},
            {"id": 22, "kind": "request", "duplicate_of": 21,
             "text": "Please rescue the people. Water is rising.", "needs": ["rescue", "water"]},
            {"id": 46, "kind": "report", "duplicate_of": 21,
             "text": "Still 60 people on the roof.", "needs": ["people"]},
        ]
        answer = "People asked for a boat (#21) and rescue (#22)."
        run_follow_up = follow_up.run_follow_up
        with (
            patch.object(follow_up, "run_follow_up",
                         side_effect=lambda posts: run_follow_up(posts, input_fn=input)),
            patch.object(main, "load_data", return_value=posts),
            patch.object(follow_up.ollama, "chat", return_value={"message": {"content": answer}}) as model,
            patch("builtins.input", side_effect=["qa", "How many messages?", "What help did they ask for?",
                                                 "exit", "quit"]),
            redirect_stdout(StringIO()) as output,
        ):
            main.main([])

        messages = model.call_args.kwargs["messages"]
        prompt = messages[0]["content"]
        self.assertIn("3 message(s) (#21, #22, #46)", prompt)
        self.assertIn("Please send a boat for 60 people.", prompt)
        self.assertIn("Water is rising.", prompt)
        self.assertNotIn("Requested:", prompt)
        self.assertNotIn("boat, 60 people", prompt)
        self.assertEqual(messages[1]["content"], "How many messages?")
        self.assertIn(answer, output.getvalue())

    def test_qa_handles_missing_empty_and_invalid_logs(self):
        for saved_log, expected in [
            (None, "No processed messages yet"),
            ("[]", "No processed messages yet"),
            ('[{"route": "review"}]', "Could not read saved incidents"),
            ("{invalid json", "Could not read saved incidents"),
            ("{}", "Could not read saved incidents"),
        ]:
            with self.subTest(saved_log=saved_log), TemporaryDirectory() as scratch:
                root = Path(scratch)
                if saved_log is not None:
                    (root / "posts.json").write_text(saved_log, encoding="utf-8")
                output = StringIO()
                with patch.object(utils, "DATA_FOLDER", root), redirect_stdout(output):
                    main.run_qa()
                self.assertIn(expected, output.getvalue())

    def test_qa_returns_to_prompt_when_provider_is_unavailable(self):
        post = {"id": 1, "text": "A bridge collapsed.", "duplicate_of": None, "places": []}
        output = StringIO()
        with (
            patch.dict("sys.modules", {"llm.follow_up": None}),
            patch("builtins.input", side_effect=["qa", "quit"]) as prompt,
            patch.object(main, "load_data", return_value=[post]),
            redirect_stdout(output),
        ):
            main.main([])
        self.assertEqual(prompt.call_count, 2)
        self.assertIn("Follow-up Q&A module is unavailable.", output.getvalue())


class IntegrationTest(unittest.TestCase):
    def test_batch_writes_report_notes_and_log(self):
        messages = [
            "Central Hospital needs water.",
            "Central Hospital needs water. Its stairwell collapsed.",
            "Lincoln School needs food.",
            "Is the airport open for tourists?",
            "A mountain-sized wave hit town. Maya Chen 555-0146",
        ]
        senders = ["555-0142", "555-0143", "555-0144", "555-0145", "555-0146"]
        draft = [
            {"needs": ["Central Hospital needs water. A clinic opened there."],
             "damage": ["Its stairwell collapsed."]},
            {"needs": ["Lincoln School needs food."], "damage": []},
        ]

        def classify(text):
            route = "report"
            if "airport" in text:
                route = "unusual"
            if "mountain-sized" in text:
                route = "review"
            return {"route": route, "need_type": "food_water", "urgency": "high"}

        def details(text):
            place = "Lincoln School" if "Lincoln" in text else "Central Hospital"
            return {"places": [place], "kind": "request"}

        def check(claims, posts):
            if "clinic" not in claims:
                return fact_check.check_report(claims, posts)
            return {"claims": [
                {"status": "not_found", "claim": "A clinic opened there.", "post_ids": []},
            ]}

        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            source = root / "messages.json"
            records = [
                {"time": "2027-01-12 08:40", "sender": sender, "location": None, "message": message}
                for sender, message in zip(senders, messages)
            ]
            source.write_text(json.dumps(records), encoding="utf-8")
            log = root / "posts.json"
            log.write_text("[]", encoding="utf-8")

            with (
                patch.object(main, "DATA_FOLDER", root),
                patch.object(utils, "DATA_FOLDER", root),
                patch.object(main, "process_post", side_effect=lambda text: {
                    "language": "English", "english": text
                }),
                patch.object(main, "redact", side_effect=lambda text: {
                    "redacted_text": text.replace("Maya Chen", "[NAME]")
                }),
                patch.object(main, "classify_post", side_effect=classify),
                patch.object(main, "extract_details", side_effect=details),
                patch.object(main, "find_duplicate", side_effect=[
                    {"duplicate_of": None}, {"duplicate_of": 1}, {"duplicate_of": None}
                ]),
                patch.object(main, "write_incident", side_effect=draft) as writer,
                patch.object(main, "check_report", side_effect=check),
                patch.object(fact_check.ollama, "generate") as model,
                patch("builtins.print"),
            ):
                main.main([str(source)])
                model.assert_not_called()

            posts = json.loads(log.read_text(encoding="utf-8"))
            report = (root / main.REPORT_FILE).read_text(encoding="utf-8")
            notes = (root / main.REVIEW_FILE).read_text(encoding="utf-8")
            self.assertEqual([post["sender"] for post in posts], senders)
            self.assertEqual(posts[1]["duplicate_of"], 1)
            self.assertEqual(writer.call_args_list[0].args, ("CENTRAL HOSPITAL", messages[:2]))
            writer_options = writer.call_args_list[0].kwargs
            self.assertTrue(writer_options["include_resources"])
            self.assertEqual([post["id"] for post in writer_options["posts"]], [1, 2])
            self.assertTrue(all("sender" not in post for post in writer_options["posts"]))
            self.assertIn("2 messages: #1, #2", report)
            self.assertIn("1 message: #3", report)
            self.assertIn("Damage: Its stairwell collapsed. (#2)", report)
            self.assertNotIn("clinic", report)
            self.assertNotIn("airport", report)
            self.assertNotIn("mountain-sized", report)
            self.assertIn("#5: A mountain-sized wave hit town.", notes)
            self.assertNotIn("Maya Chen", notes)
            self.assertNotIn(senders[-1], notes)


    def test_report_keeps_cited_offers_deliveries_and_distinct_requests(self):
        posts = [
            {"id": 1, "kind": "request", "text": "We need 20 blankets at Oak Center."},
            {"id": 2, "kind": "offer", "text": "We can offer 15 blankets at Oak Center."},
            {"id": 3, "kind": "report", "text": "We delivered 5 blankets to Oak Center."},
            {"id": 4, "kind": "request", "text": "We still need 10 blankets at Oak Center."},
        ]
        with patch.object(report_writer.ollama, "generate", return_value=SimpleNamespace(response="{}")):
            section = main.verified_section("OAK CENTER", posts)
        self.assertEqual(section, {
            "Needs": ["We need 20 blankets at Oak Center. (#1)",
                      "We still need 10 blankets at Oak Center. (#4)"],
            "Damage": [],
            "Offers": ["We can offer 15 blankets at Oak Center. (#2)"],
            "Deliveries": ["We delivered 5 blankets to Oak Center. (#3)"],
        })

    def test_report_failure_leaves_saved_posts_for_a_report_only_retry(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / "posts.json").write_text("[]", encoding="utf-8")
            post = {"id": 1, "route": "unusual"}
            with (
                patch.object(main, "DATA_FOLDER", root),
                patch.object(utils, "DATA_FOLDER", root),
                patch.object(main, "load_messages", return_value=[{"message": "Hello"}]),
                patch.object(main, "process_message", return_value=post),
                patch.object(main, "write_reports", side_effect=ValueError("writer failed")),
                patch("builtins.print"),
            ):
                with self.assertRaisesRegex(ValueError, "writer failed"):
                    main.run_batch(root / "messages.json")

            with (
                patch.object(utils, "DATA_FOLDER", root),
                patch.object(main, "write_reports") as writer,
                patch.object(main, "process_message") as process,
                patch("builtins.print"),
            ):
                main.main(["--report-only"])
            writer.assert_called_once_with([post], progress=True)
            process.assert_not_called()


class FactCheckTest(unittest.TestCase):
    def test_model_quote_must_be_verbatim_and_belong_to_the_cited_post(self):
        posts = [
            {"id": 1, "text": "Central Hospital has no water."},
            {"id": 2, "text": "A bridge collapsed near Pine School."},
        ]
        matches = [
            {"id": 1, "quote": "Central Hospital has no water."},
            {"id": 2, "quote": "Central Hospital has no water."},
            {"id": 2, "quote": "Pine School needs drinking water."},
            {"id": 99, "quote": "Central Hospital has no water."},
        ]
        response = SimpleNamespace(response=json.dumps({"matches": matches}))
        with patch.object(fact_check.ollama, "generate", return_value=response):
            checked = fact_check.check_report("Central Hospital needs water.", posts)
        self.assertEqual(checked["claims"][0]["post_ids"], [1])


class DetailsTest(unittest.TestCase):
    def test_retry_requests_schema_and_can_recover_a_numeric_amount(self):
        post = "8 rescue personnel in the Central Hospital parking lot are thirsty."
        malformed = {
            "kind": "request",
            "places": ["Central Hospital parking lot"],
            "needs": ["drinking water"],
            "amounts": [8],
            "times": [],
        }
        corrected = {**malformed, "amounts": ["8 rescue personnel"]}
        results = [SimpleNamespace(response=json.dumps(answer)) for answer in (malformed, corrected)]
        with patch.object(details.ollama, "generate", side_effect=results) as model:
            self.assertEqual(details.extract_details(post), corrected)

        first, retry = model.call_args_list
        schema = retry.kwargs["format"]
        self.assertEqual(schema["required"], ["kind", "places", "needs", "amounts", "times"])
        self.assertEqual(schema["properties"]["amounts"]["items"]["type"], "string")
        self.assertNotEqual(first.kwargs["prompt"], retry.kwargs["prompt"])


class ReportWriterTest(unittest.TestCase):
    def test_structured_report_keeps_valid_claim_when_another_claim_is_invalid(self):
        answer = {
            "needs": ["Central Hospital needs water.", "[NAME] needs water."],
            "damage": ["300 bridges collapsed."],
        }
        response = SimpleNamespace(response=json.dumps(answer))
        with patch.object(report_writer.ollama, "generate", return_value=response) as model:
            claims = report_writer.write_incident("Central Hospital", ["Central Hospital needs water."])
        self.assertEqual(claims, {"needs": ["Central Hospital needs water."], "damage": []})
        self.assertEqual(model.call_args.kwargs["format"]["required"], ["needs", "damage"])


class BatchResumeTest(unittest.TestCase):
    def test_retry_resumes_with_first_unsaved_message(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            (root / "posts.json").write_text("[]", encoding="utf-8")
            first = {"message": "Water needed."}
            second = {"message": "Road blocked."}
            saved = {"id": 1}
            with (
                patch.object(main, "DATA_FOLDER", root),
                patch.object(utils, "DATA_FOLDER", root),
                patch.object(main, "load_messages", return_value=[first, second]),
                patch.object(main, "process_message", side_effect=[saved, ValueError("privacy failed")]) as process,
                patch.object(main, "generate_reports") as report,
                patch("builtins.print"),
            ):
                with self.assertRaisesRegex(ValueError, "Message 2"):
                    main.run_batch(root / "messages.json")
                process.reset_mock(side_effect=True)
                process.return_value = {"id": 2}
                main.run_batch(root / "messages.json")

            self.assertEqual(process.call_count, 1)
            self.assertEqual(process.call_args.args[0], second)
            report.assert_called_once_with([saved, {"id": 2}])
            self.assertFalse((root / main.CHECKPOINT_FILE).exists())


class PrivacyRetryTest(unittest.TestCase):
    def test_fallback_redacts_contact_and_preserves_hospital(self):
        answers = [{}, {}, {"names": ["Maya Chen"]}, {"phones": []},
                   {"emails": []}, {"places": ["Central Hospital"]}]
        responses = [SimpleNamespace(response=json.dumps(answer)) for answer in answers]
        with patch.object(privacy.ollama, "generate", side_effect=responses):
            result = privacy.redact("About 30 patients at Central Hospital are thirsty. Contact: Maya Chen.")
        self.assertIn("Central Hospital", result["redacted_text"])
        self.assertNotIn("Maya Chen", result["redacted_text"])


class SavedRunRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.messages = utils.load_data("integration_cases.json")

    def response(self, answer):
        return SimpleNamespace(response=json.dumps(answer))

    def test_11_retries_when_translation_spells_out_a_digit_number(self):
        from llm import language

        post = self.messages[10]["message"]
        english = "There are 30 patients trapped at Central Hospital and they have no water."
        responses = [
            {"language": "Spanish"},
            {"english": english.replace("30", "thirty")},
            {"english": english},
            {"english": english},
        ]
        with patch.object(language.ollama, "generate", side_effect=map(self.response, responses)) as generate:
            result = language.process_post(post)

        self.assertEqual(result, {"language": "Spanish", "english": english, "translated": True})
        self.assertEqual(generate.call_count, 4)
        retry = generate.call_args_list[2].kwargs
        self.assertIn('required digit sequences are ["30"]', retry["prompt"])
        self.assertEqual(retry["format"], language.TRANSLATION_SCHEMA)
        self.assertIn("translation reviewer", generate.call_args.kwargs["prompt"])

    def test_52_rejects_the_fabricated_translation_and_routes_original(self):
        from llm import language

        post = self.messages[51]["message"]
        responses = [
            {"language": "Haitian Creole"},
            *[{"english": "We need water in Delmas 60, we are 200 families."}] * 3,
            {"language": "English"},
            {"names": [], "phones": [], "emails": [], "places": []},
        ]
        with patch.object(language.ollama, "generate", side_effect=map(self.response, responses)):
            result = main.process_message(self.messages[51], [])
        self.assertEqual(result["language"], "English")
        self.assertEqual(result["route"], "review")
        self.assertEqual(result["text"], post.replace("Maya Chen", "[NAME]").replace(
            "maya@example.com", "[EMAIL]"
        ))

    def test_9_does_not_support_damage_even_if_model_can_quote_it(self):
        claim = "Physical damage to the hospital parking lot"
        post = self.messages[8]["message"]
        # Even if a damage message exists, the model must cite supporting evidence.
        evidence = [{"id": 9, "text": post}, {"id": 36, "text": self.messages[35]["message"]}]
        response = self.response({"matches": [{"id": 9, "quote": post}]})
        with patch.object(fact_check.ollama, "generate", return_value=response):
            checked = fact_check.check_report(claim, evidence)
        self.assertEqual(checked["claims"], [
            {"claim": claim, "status": "not_found", "post_ids": []}
        ])

    def test_16_preserves_quantity_and_writes_riverside_park(self):
        post = self.messages[15]["message"]
        response = self.response({
            "names": ["Six families"], "phones": [], "emails": [], "places": ["Riverside Park"],
        })
        with patch.object(privacy.ollama, "generate", return_value=response):
            redacted = privacy.redact(post)["redacted_text"]
        self.assertEqual(redacted, post)
        with patch.object(report_writer.ollama, "generate", return_value=SimpleNamespace(response="{}")):
            section = main.verified_section("RIVERSIDE PARK", [{"id": 16, "text": redacted}])
        self.assertEqual(section, {
            "Needs": [f"{post} (#16)"], "Damage": [], "Offers": [], "Deliveries": []
        })

    def test_water_requests_stay_with_the_groups_they_name(self):
        from llm import duplicates, sorter

        for index, original_index, label, places in [
            (8, 1, "medical", ["Central Hospital"]),
            (9, 2, "rescue", ["hospital parking lot"]),
            (21, 1, "medical", ["Central Hospital"]),
            (31, 1, "medical", ["Central Hospital"]),
            (47, 1, "medical", ["Central Hospital"]),
        ]:
            with self.subTest(message=index), patch.object(duplicates.ollama, "generate") as model:
                post = self.messages[index - 1]["message"]
                need = sorter.grounded_need_type(post, label)
                original = {
                    "id": original_index, "text": self.messages[original_index - 1]["message"],
                    "places": ["Central Hospital"], "need_type": "food_water",
                    "kind": "request", "duplicate_of": None,
                }
                self.assertEqual(need, "food_water")
                self.assertEqual(duplicates.find_duplicate(post, need, "request", places, [original]),
                                 {"duplicate_of": original_index})
                model.assert_not_called()

    def test_legacy_parking_lot_group_requires_the_same_site_and_recipients(self):
        from llm import duplicates

        patients, workers, follow_up = (self.messages[index - 1]["message"] for index in (1, 2, 9))
        fields = {"kind": "request", "need_type": "food_water", "duplicate_of": None}
        hospital = {**fields, "id": 1, "places": ["Central Hospital"], "text": patients}
        lot = {**fields, "id": 2, "places": ["Central Hospital"], "text": workers}
        other = {**fields, "id": 3, "places": ["Mercy Hospital"],
                 "text": workers.replace("Central Hospital", "Mercy Hospital")}
        with patch.object(duplicates.ollama, "generate") as model:
            for places, posts, expected in [
                (["hospital parking lot"], [hospital, lot], 2),
                (["hospital parking lot"], [hospital], None),
                (["Central Hospital parking lot"], [hospital, other], None),
                (["hospital parking lot"], [hospital, lot, other], None),
            ]:
                with self.subTest(places=places, ids=[post["id"] for post in posts]):
                    self.assertEqual(
                        duplicates.find_duplicate(follow_up, "food_water", "request", places, posts),
                        {"duplicate_of": expected},
                    )
            model.assert_not_called()
