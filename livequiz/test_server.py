import copy
import json
import sys
import threading
import unittest
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from server import Handler, Quiz, QuizError, ROOT, load_questions, make_qr


class QuizTests(unittest.TestCase):
    def setUp(self):
        self.quiz = Quiz(copy.deepcopy(load_questions(ROOT / "quiz.html")))
        self.alex = self.quiz.join("Alex")
        self.sam = self.quiz.join("Sam")

    def test_question_slides_are_direct_children_in_order(self):
        class SlideParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.stack = []
                self.labels = []
                self.capture = False
                self.section_parent = None
                self.question_one_targets = 0
                self.return_links = 0

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag in ("main", "section", "div"):
                    if tag == "section":
                        self.section_parent = self.stack[:]
                    self.stack.append(tag)
                if attrs.get("id") == "vraag1":
                    self.question_one_targets += 1
                if tag == "a" and attrs.get("href") == "#vraag1":
                    self.return_links += 1
                if tag == "p" and "quiz-p" in attrs.get("class", "").split():
                    self.capture = True

            def handle_data(self, data):
                if self.capture and data.strip().startswith("Vraag "):
                    self.labels.append((data.strip(), self.section_parent))

            def handle_endtag(self, tag):
                if tag == "p":
                    self.capture = False
                elif tag in ("main", "section", "div"):
                    self.stack.pop()

        parser = SlideParser()
        parser.feed((ROOT / "quiz.html").read_text(encoding="utf-8"))
        self.assertEqual(
            parser.labels,
            [("Vraag {}".format(number), ["main"]) for number in range(1, 27)],
        )
        self.assertEqual(parser.question_one_targets, 1)
        self.assertEqual(parser.return_links, 2)

    def test_multiple_choice_closes_and_scores_without_leaking_answers(self):
        self.quiz.activate(1)
        self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.submit(self.sam, 1, "HEMA")
        self.assertNotIn("correct_answer", self.quiz.state(self.alex))
        self.assertNotIn("responses", self.quiz.state(self.alex))
        self.quiz.close()
        state = self.quiz.state(self.alex)
        self.assertEqual(state["correct_answer"], "KPN")
        self.assertTrue(state["answer"]["correct"])
        self.assertFalse(self.quiz.state(self.sam)["answer"]["correct"])
        self.assertEqual([score["score"] for score in state["scores"]], [1, 0])
        with self.assertRaises(QuizError):
            self.quiz.submit(self.sam, 1, "KPN")

    def test_open_answers_need_review_and_cannot_be_submitted_on_other_slide(self):
        self.quiz.activate(11)
        self.quiz.submit(self.alex, 11, "Twaalf")
        self.quiz.submit(self.sam, 11, "13")
        self.quiz.activate(None)
        with self.assertRaises(QuizError):
            self.quiz.submit(self.alex, 11, "14")
        self.quiz.activate(11)
        self.assertEqual(self.quiz.state(self.alex)["question"]["stage"], "review")
        self.quiz.grade(self.alex, True)
        with self.assertRaises(QuizError):
            self.quiz.reveal()
        self.quiz.grade(self.sam, False)
        self.quiz.reveal()
        self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
        self.assertFalse(self.quiz.state(self.sam)["answer"]["correct"])

    def test_duplicate_names_and_invalid_answers(self):
        with self.assertRaises(QuizError):
            self.quiz.join("  alex ")
        self.quiz.activate(1)
        with self.assertRaises(QuizError):
            self.quiz.submit(self.alex, 1, "Anders")
        self.quiz.submit(self.alex, 1, "HEMA")
        self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.close()
        self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])

    def test_questions_two_to_four_accept_choices_and_score_them(self):
        for number, correct, incorrect in (
            (2, "Enschede", "Almere"),
            (3, "Luchtvaart & ruimtevaarttechniek", "Hogere hotelschool"),
            (4, "Grave", "Geldrop"),
        ):
            with self.subTest(question=number):
                self.quiz.activate(number)
                self.quiz.submit(self.alex, number, incorrect)
                self.quiz.submit(self.alex, number, correct)
                self.quiz.submit(self.sam, number, incorrect)
                with self.assertRaises(QuizError):
                    self.quiz.submit(self.sam, number, "Geen optie")
                self.assertNotIn("correct_answer", self.quiz.state(self.alex))
                self.quiz.close()
                state = self.quiz.state(self.alex)
                self.assertEqual(state["question"]["stage"], "revealed")
                self.assertEqual(state["correct_answer"], correct)
                self.assertTrue(state["answer"]["correct"])
                self.assertFalse(self.quiz.state(self.sam)["answer"]["correct"])
        self.assertEqual([score["score"] for score in state["scores"]], [3, 0])

    def test_slide_colors_and_reopening_after_accidental_close(self):
        self.quiz.activate(1, "rode")
        self.quiz.submit(self.alex, 1, "HEMA")
        self.quiz.activate(None, "paarse")
        self.assertEqual(self.quiz.state(self.alex)["color"], "paarse")
        self.quiz.activate(1, "rode")
        self.assertEqual(self.quiz.state(self.alex)["question"]["stage"], "revealed")
        self.quiz.reopen()
        self.assertEqual(self.quiz.state(self.alex)["question"]["stage"], "open")
        self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.close()
        self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
        self.quiz.activate(11, "rode")
        self.quiz.submit(self.alex, 11, "42")
        self.quiz.close()
        self.quiz.grade(self.alex, True)
        self.quiz.reopen()
        self.quiz.close()
        with self.assertRaises(QuizError):
            self.quiz.reveal()
        with self.assertRaises(QuizError):
            self.quiz.activate(11, "onbekend")

    def test_all_new_multiple_choice_answers(self):
        for number, letter in (
            (6, "C"), (7, "C"), (9, "B"), (12, "C"), (13, "A"), (14, "A"),
            (16, "A"), (17, "B"), (18, "A"), (20, "C"), (21, "B"), (22, "C"), (24, "B"),
        ):
            with self.subTest(question=number):
                choices = self.quiz.questions[number]["choices"]
                correct = choices[ord(letter) - ord("A")]
                incorrect = next(choice for choice in choices if choice != correct)
                self.quiz.activate(number)
                self.quiz.submit(self.alex, number, correct)
                self.quiz.submit(self.sam, number, incorrect)
                self.quiz.close()
                self.assertEqual(self.quiz.state(self.alex)["correct_answer"], correct)
                self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
                self.assertFalse(self.quiz.state(self.sam)["answer"]["correct"])

    def test_sliders_and_month_validate_and_score(self):
        for number, correct, valid_wrong, invalid in (
            (5, "10", "20", ("0", "21", "1.5", "tien")),
            (10, "November", "Januari", ("november", "Anders")),
            (15, "2", "10", ("0", "11", "-1")),
        ):
            with self.subTest(question=number):
                self.quiz.activate(number)
                self.quiz.submit(self.alex, number, correct)
                self.quiz.submit(self.sam, number, valid_wrong)
                for value in invalid:
                    with self.assertRaises(QuizError):
                        self.quiz.submit(self.sam, number, value)
                self.assertNotIn("correct_answer", self.quiz.state(self.alex))
                self.quiz.close()
                self.assertEqual(self.quiz.state(self.alex)["correct_answer"], correct)
                self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
                self.assertFalse(self.quiz.state(self.sam)["answer"]["correct"])

    def test_order_questions_accept_both_ties_and_reject_invalid_sequences(self):
        for number, accepted in ((8, ("CEABD", "CEBAD")), (26, ("ABDEC",))):
            with self.subTest(question=number):
                self.quiz.activate(number)
                self.quiz.submit(self.alex, number, accepted[0])
                self.quiz.submit(self.sam, number, accepted[-1])
                for value in ("ABCDEA", "AABCD", "ABCD", "abcde"):
                    with self.assertRaises(QuizError):
                        self.quiz.submit(self.sam, number, value)
                self.quiz.close()
                self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
                self.assertTrue(self.quiz.state(self.sam)["answer"]["correct"])
                self.quiz.reopen()
                self.quiz.submit(self.alex, number, "EDCBA")
                self.quiz.close()
                self.assertFalse(self.quiz.state(self.alex)["answer"]["correct"])

    def test_order_points_per_position_and_reopen(self):
        self.quiz.activate(1)
        self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.close()
        self.quiz.activate(8)
        self.quiz.submit(self.alex, 8, "CEADB")
        self.quiz.submit(self.sam, 8, "CEBAD")
        self.assertNotIn("points", self.quiz.state(self.alex)["answer"])
        self.quiz.close()
        state = self.quiz.state(self.alex)
        self.assertEqual(state["answer"]["points"], 3)
        self.assertEqual(self.quiz.state(self.sam)["answer"]["points"], 7)
        self.assertEqual(self.quiz.state(self.sam)["answer"]["positions_correct"], 5)
        self.assertEqual([score["score"] for score in state["scores"]], [4, 7])
        self.assertEqual(self.quiz.state(host=True)["responses"][0]["points"], 3)
        self.quiz.reopen()
        self.assertNotIn("points", self.quiz.state(self.alex)["answer"])
        self.quiz.submit(self.alex, 8, "CEABD")
        self.quiz.close()
        self.assertEqual([score["score"] for score in self.quiz.state(self.alex)["scores"]], [8, 7])
        self.quiz.activate(26)
        self.quiz.submit(self.alex, 26, "ABCED")
        self.quiz.submit(self.sam, 26, "EDCBA")
        self.quiz.close()
        self.assertEqual(self.quiz.state(self.alex)["answer"]["points"], 3)
        self.assertEqual(self.quiz.state(self.sam)["answer"]["points"], 0)
        self.assertEqual([score["score"] for score in self.quiz.state(self.alex)["scores"]], [11, 7])

    def test_question_with_additional_prompt_is_displayed_in_full(self):
        self.assertIn("Politie in Zeeland", self.quiz.questions[25]["title"])

    def test_final_scores_and_pending_reviews_follow_navigation(self):
        self.quiz.activate(1)
        self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.submit(self.sam, 1, "KPN")
        self.quiz.close()
        self.quiz.activate(11)
        self.quiz.submit(self.alex, 11, "Antwoord")
        self.quiz.activate(26)
        self.quiz.submit(self.alex, 26, "ABDEC")
        self.quiz.submit(self.sam, 26, "ABDEC")
        self.quiz.activate(None, "rode", final=True)
        state = self.quiz.state(self.alex)
        self.assertTrue(state["final"])
        self.assertEqual(state["pending_reviews"], [11])
        self.assertEqual([score["score"] for score in state["scores"]], [9, 8])
        self.assertFalse(self.quiz.state(host=True)["question"])
        self.quiz.activate(11)
        self.assertFalse(self.quiz.state(self.alex)["final"])
        self.quiz.grade(self.alex, True)
        self.quiz.reveal()
        self.quiz.activate(None, final=True)
        state = self.quiz.state(self.alex)
        self.assertEqual(state["pending_reviews"], [])
        self.assertEqual([score["score"] for score in state["scores"]], [10, 8])
        self.quiz.activate(None)
        self.assertFalse(self.quiz.state(self.alex)["final"])
        with self.assertRaises(QuizError):
            self.quiz.activate(26, final=True)

    def test_final_without_players(self):
        quiz = Quiz(copy.deepcopy(load_questions(ROOT / "quiz.html")))
        quiz.activate(None, final=True)
        self.assertEqual(quiz.state(host=True)["scores"], [])

    def test_closing_accepts_last_answer_until_confirmed_and_reports_missing(self):
        self.quiz.activate(5)
        self.quiz.submit(self.alex, 5, "1")
        self.quiz.begin_close()
        closing = self.quiz.state(self.alex)["closing"]
        self.quiz.submit(self.alex, 5, "10")
        self.quiz.acknowledge(self.alex, closing["number"], closing["id"])
        with self.assertRaises(QuizError):
            self.quiz.submit(self.alex, 5, "1")
        self.assertEqual(self.quiz.state(host=True)["closing_waiting"], 1)
        self.quiz.close()
        self.assertEqual(self.quiz.state(host=True)["question"]["unconfirmed"], ["Sam"])
        self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
        with self.assertRaises(QuizError):
            self.quiz.acknowledge(self.sam, closing["number"], closing["id"])

    def test_time_points_follow_last_change_and_ties(self):
        third = self.quiz.join("Kim")
        fourth = self.quiz.join("Noor")
        self.quiz.activate(1)
        with patch("server.time.monotonic_ns", side_effect=[10, 20, 20, 30, 40]):
            self.quiz.submit(self.alex, 1, "HEMA")
            self.quiz.submit(self.sam, 1, "KPN")
            self.quiz.submit(third, 1, "KPN")
            self.quiz.submit(fourth, 1, "HEMA")
            self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.submit(self.sam, 1, "KPN")
        self.quiz.close()
        self.assertEqual([self.quiz.state(t)["answer"]["points"] for t in (self.alex, self.sam, third, fourth)],
                         [1, 2, 2, 0])
        self.quiz.reopen()
        with patch("server.time.monotonic_ns", return_value=50):
            self.quiz.submit(self.sam, 1, "HEMA")
        self.quiz.close()
        self.assertEqual([self.quiz.state(t)["answer"]["points"] for t in (self.alex, self.sam, third, fourth)],
                         [1, 0, 2, 0])

    def test_open_question_speed_points_after_review_and_empty_answer(self):
        self.quiz.activate(11)
        with patch("server.time.monotonic_ns", side_effect=[10, 20, 30]):
            self.quiz.submit(self.alex, 11, "eerste")
            self.quiz.submit(self.sam, 11, "tweede")
            self.quiz.submit(self.alex, 11, "")
            self.quiz.submit(self.alex, 11, "laatste")
        self.quiz.close()
        self.quiz.grade(self.alex, True)
        self.quiz.grade(self.sam, True)
        self.quiz.reveal()
        self.assertEqual(self.quiz.state(self.sam)["answer"]["points"], 2)
        self.assertEqual(self.quiz.state(self.alex)["answer"]["points"], 1)

    def test_previous_question_waits_until_explicitly_reopened(self):
        self.quiz.activate(1)
        self.quiz.submit(self.alex, 1, "KPN")
        self.quiz.close()
        self.quiz.activate(2)
        self.quiz.state(self.alex)
        self.quiz.activate(1)
        self.assertIsNone(self.quiz.state(self.alex)["question"])
        self.assertEqual(self.quiz.state(self.alex)["waiting_for"], 2)
        self.quiz.reopen()
        self.assertEqual(self.quiz.state(self.alex)["answer"]["value"], "KPN")
        self.quiz.submit(self.alex, 1, "HEMA")
        self.quiz.close()
        self.quiz.activate(2)
        self.quiz.activate(1)
        self.assertIsNone(self.quiz.state(self.alex)["question"])

    def test_every_open_question_is_reviewed_and_numeric_input_validated(self):
        for number in (11, 19, 23, 25):
            with self.subTest(question=number):
                self.quiz.activate(number)
                if number == 23:
                    for value in ("1.000", "-1", "abc"):
                        with self.assertRaises(QuizError):
                            self.quiz.submit(self.alex, number, value)
                self.quiz.submit(self.alex, number, "1234")
                self.quiz.submit(self.sam, number, "5678")
                self.quiz.close()
                self.assertEqual(self.quiz.state(self.alex)["question"]["stage"], "review")
                self.quiz.grade(self.alex, True)
                self.quiz.grade(self.sam, False)
                self.quiz.reveal()
                self.assertTrue(self.quiz.state(self.alex)["answer"]["correct"])
                self.assertFalse(self.quiz.state(self.sam)["answer"]["correct"])


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.quiz = Quiz(load_questions(ROOT / "quiz.html"))
        cls.server.host_token = "test-host-token"
        cls.server.join_url = None
        cls.server.qr_png = None
        cls.thread = threading.Thread(target=cls.server.serve_forever)
        cls.thread.start()
        cls.base = "http://127.0.0.1:{}".format(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def test_host_authorization_and_origin(self):
        request = Request(self.base + "/api/host/activate", b'{"number":1}', {
            "Origin": self.base, "Content-Type": "application/json",
        })
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 403)
        request.add_header("X-Host-Token", "test-host-token")
        request.add_header("Origin", "http://example.invalid")
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 403)
        request.add_header("Origin", self.base)
        with urlopen(request) as response:
            self.assertEqual(json.load(response), {"ok": True})

    def test_private_files_are_unavailable_and_media_ranges_work(self):
        for path in ("/livequiz/server.py", "/.git/config"):
            with self.assertRaises(HTTPError) as error:
                urlopen(self.base + path)
            self.assertEqual(error.exception.code, 404)
        request = Request(self.base + "/quiz.html", headers={"Range": "bytes=0-9"})
        with urlopen(request) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(len(response.read()), 10)
            self.assertTrue(response.headers["Content-Range"].startswith("bytes 0-9/"))

    @unittest.skipUnless(sys.platform == "darwin", "QR-codegeneratie gebruikt macOS Core Image.")
    def test_qr_is_served_and_can_be_generated_locally(self):
        if not (ROOT / "livequiz" / "make-qr.js").is_file():
            self.fail("De QR-generator ontbreekt.")
        png = make_qr("http://192.168.1.1:8765/")
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.server.qr_png = png
        try:
            with urlopen(self.base + "/api/qr") as response:
                self.assertEqual(response.headers.get_content_type(), "image/png")
                self.assertEqual(response.read(), png)
        finally:
            self.server.qr_png = None

    def test_host_can_stop_own_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.quiz = Quiz(load_questions(ROOT / "quiz.html"))
        server.host_token = "test-stop-token"
        server.join_url = None
        server.qr_png = None
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            base = "http://127.0.0.1:{}".format(server.server_port)
            request = Request(base + "/api/host/stop", b"{}", {
                "Origin": base, "Content-Type": "application/json",
                "X-Host-Token": "test-stop-token",
            })
            with urlopen(request) as response:
                self.assertEqual(json.load(response), {"ok": True})
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive(), "De server is niet gestopt.")
        finally:
            if thread.is_alive():
                server.shutdown()
                thread.join()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
