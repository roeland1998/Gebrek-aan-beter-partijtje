#!/usr/bin/env python3
"""Local, temporary quiz session for the existing presentation."""

import argparse
import base64
import binascii
import ipaddress
import json
import mimetypes
import re
import secrets
import socket
import subprocess
import threading
import time
import webbrowser
from html.parser import HTMLParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parent.parent
LIVE = Path(__file__).resolve().parent
KNOWN_ANSWERS = {
    1: "KPN",
    2: "Enschede",
    3: "Luchtvaart & ruimtevaarttechniek",
    4: "Grave",
}
CHOICE_ANSWERS = {
    1: "E", 2: "B", 3: "A", 4: "C", 6: "C", 7: "C", 9: "B",
    12: "C", 13: "A", 14: "A", 16: "A", 17: "B", 18: "A",
    20: "C", 21: "B", 22: "C", 24: "B",
}
SLIDERS = {5: (1, 20, "10"), 15: (1, 10, "2")}
ORDER_ANSWERS = {8: ("CEABD", "CEBAD"), 26: ("ABDEC",)}
MONTHS = (
    "Januari", "Februari", "Maart", "April", "Mei", "Juni",
    "Juli", "Augustus", "September", "Oktober", "November", "December",
)
OPEN_QUESTIONS = (11, 19, 23, 25)
QUESTION_IDS = tuple(range(1, 27))
SLIDE_COLORS = ("rode", "paarse", "witte")
MAX_BODY = 8192


class QuizParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.questions = {}
        self.slide = None
        self.capture = None
        self.in_list = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section":
            self.slide = {"label": "", "title": "", "detail": "", "choices": []}
        elif self.slide is not None:
            if tag == "p" and "quiz-p" in attrs.get("class", "").split() and not self.slide["label"]:
                self.capture = "label"
            elif tag == "p" and "quiz-p" in attrs.get("class", "").split() and "italic" in attrs.get("class", "").split():
                self.capture = "detail"
            elif tag == "h2" and not self.slide["title"]:
                self.capture = "title"
            elif tag == "ol":
                self.in_list = True
            elif tag == "li" and self.in_list:
                self.slide["choices"].append("")
                self.capture = "choice"
            elif tag == "br" and self.capture:
                self.handle_data(" ")

    def handle_data(self, data):
        if self.capture == "choice":
            self.slide["choices"][-1] += data
        elif self.capture:
            self.slide[self.capture] += data

    def handle_endtag(self, tag):
        if self.slide is None:
            return
        if (tag == "p" and self.capture in ("label", "detail")) or (tag == "h2" and self.capture == "title"):
            self.capture = None
        elif tag == "li" and self.capture == "choice":
            self.capture = None
        elif tag == "ol":
            self.in_list = False
        elif tag == "section":
            label = " ".join(self.slide["label"].split())
            for number in QUESTION_IDS:
                if label == "Vraag {}".format(number):
                    if number in self.questions:
                        raise ValueError("Vraag {} staat meer dan één keer in quiz.html.".format(number))
                    self.questions[number] = {
                        "number": number,
                        "title": " ".join((self.slide["title"] + " " + self.slide["detail"]).split()),
                        "choices": [" ".join(choice.split()) for choice in self.slide["choices"]],
                        "stage": "waiting",
                    }
            self.slide = None
            self.capture = None


def load_questions(path):
    parser = QuizParser()
    parser.feed(path.read_text(encoding="utf-8"))
    questions = parser.questions
    if set(questions) != set(QUESTION_IDS):
        raise ValueError("Vraag 1 tot en met 26 moeten allemaal in quiz.html staan.")
    for number, question in questions.items():
        if not question["title"]:
            raise ValueError("Vraag {} moet een titel hebben.".format(number))
        choices = question["choices"]
        if number in CHOICE_ANSWERS:
            index = ord(CHOICE_ANSWERS[number]) - ord("A")
            if len(choices) <= index or len(choices) != len(set(choices)) or any(not choice for choice in choices):
                raise ValueError("Vraag {} heeft ongeldige antwoordopties.".format(number))
            if number in KNOWN_ANSWERS and choices[index] != KNOWN_ANSWERS[number]:
                raise ValueError("Het juiste antwoord van vraag {} komt niet overeen met quiz.html.".format(number))
            question["type"] = "choice"
        elif number in ORDER_ANSWERS:
            if len(choices) != 5 or any(not choice for choice in choices):
                raise ValueError("Vraag {} moet vijf antwoordopties hebben.".format(number))
            question["type"] = "order"
        else:
            if choices:
                raise ValueError("Vraag {} mag geen antwoordopties in quiz.html hebben.".format(number))
            if number in SLIDERS:
                minimum, maximum, _ = SLIDERS[number]
                question.update({"type": "slider", "min": minimum, "max": maximum})
            elif number == 10:
                question.update({"type": "month", "choices": list(MONTHS)})
            elif number in OPEN_QUESTIONS:
                question["type"] = "number" if number == 23 else "open"
            else:
                raise ValueError("Geen antwoordtype ingesteld voor vraag {}.".format(number))
    return questions


def correct_answer(number, question):
    if number in CHOICE_ANSWERS:
        return question["choices"][ord(CHOICE_ANSWERS[number]) - ord("A")]
    if number in SLIDERS:
        return SLIDERS[number][2]
    if number == 10:
        return "November"
    if number == 8:
        return "1C · 2E · 3A/B · 4A/B · 5D"
    if number == 26:
        return "1A · 2B · 3D · 4E · 5C"
    return None


class QuizError(Exception):
    pass


class Quiz:
    def __init__(self, questions):
        self.questions = questions
        self.players = {}
        self.active = None
        self.color = "rode"
        self.final = False
        self.closing_id = 0
        self.awaiting = set()
        self.lock = threading.RLock()

    def join(self, name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 30:
            raise QuizError("Gebruik een naam van 1 tot 30 tekens.")
        name = " ".join(name.split())
        if any(player["name"].casefold() == name.casefold() for player in self.players.values()):
            raise QuizError("Deze naam is al in gebruik. Kies een andere naam.")
        if len(self.players) >= 100:
            raise QuizError("De quiz is vol.")
        token = secrets.token_urlsafe(24)
        self.players[token] = {"name": name, "answers": {}, "furthest_seen": 0}
        return token

    def activate(self, number, color="rode", final=False):
        if number is not None and (type(number) is not int or number not in self.questions):
            raise QuizError("Onbekende vraag.")
        if color not in SLIDE_COLORS:
            raise QuizError("Onbekende slidekleur.")
        if type(final) is not bool or (final and number is not None):
            raise QuizError("Ongeldige eindstand.")
        self.color = color
        self.final = final
        if self.active == number:
            return
        if self.active is not None:
            if self.questions[self.active]["stage"] in ("open", "closing"):
                self.close()
            self.questions[self.active]["reopened"] = False
        self.active = number
        if number is not None and self.questions[number]["stage"] == "waiting":
            self.questions[number]["stage"] = "open"

    def reopen(self):
        question = self.questions.get(self.active)
        if question is None or question["stage"] not in ("review", "revealed"):
            raise QuizError("Deze vraag kan niet opnieuw worden geopend.")
        for player in self.players.values():
            answer = player["answers"].get(self.active)
            if answer is not None:
                answer["correct"] = None
                answer["points"] = None
        question["stage"] = "open"
        question["reopened"] = True

    def submit(self, token, number, value):
        player = self.players.get(token)
        if player is None:
            raise QuizError("Je sessie is verlopen. Meld je opnieuw aan.")
        if type(number) is not int or number != self.active:
            raise QuizError("Deze vraag is niet meer actief.")
        question = self.questions[number]
        if number < player["furthest_seen"] and not question.get("reopened", False):
            raise QuizError("Wacht tot de quiz weer verdergaat.")
        if question["stage"] not in ("open", "closing") or (
            question["stage"] == "closing" and token not in self.awaiting
        ):
            raise QuizError("Deze vraag is gesloten.")
        if not isinstance(value, str) or len(value) > 300:
            raise QuizError("Vul een antwoord van maximaal 300 tekens in.")
        value = value.strip()
        if not value:
            player["answers"].pop(number, None)
            return
        if question["type"] in ("choice", "month") and value not in question["choices"]:
            raise QuizError("Kies een van de antwoordopties.")
        if question["type"] == "slider" and (
            not re.fullmatch(r"[0-9]+", value) or not question["min"] <= int(value) <= question["max"]
        ):
            raise QuizError("Kies een getal binnen de aangegeven grenzen.")
        if question["type"] == "order" and (
            len(value) != 5 or set(value) != set("ABCDE")
        ):
            raise QuizError("Gebruik elke letter A tot en met E precies één keer.")
        if question["type"] == "number" and not re.fullmatch(r"[0-9]+", value):
            raise QuizError("Vul een heel getal in met alleen cijfers.")
        previous = player["answers"].get(number)
        if previous is not None and previous["value"] == value:
            return
        player["answers"][number] = {
            "value": value, "correct": None, "points": None,
            "changed_at": time.monotonic_ns(), "speed_points": 0,
        }
        player["furthest_seen"] = max(player["furthest_seen"], number)

    def begin_close(self):
        if self.active is None or self.questions[self.active]["stage"] != "open":
            raise QuizError("Er staat geen vraag open.")
        self.closing_id += 1
        self.awaiting = set(self.players)
        self.questions[self.active]["stage"] = "closing"

    def acknowledge(self, token, number, closing_id):
        if token not in self.players:
            raise QuizError("Je sessie is verlopen. Meld je opnieuw aan.")
        if (self.active is None or number != self.active or closing_id != self.closing_id or
                self.questions[self.active]["stage"] != "closing"):
            raise QuizError("Deze vraag wordt niet meer afgesloten.")
        self.awaiting.discard(token)

    def award_speed(self, number):
        answers = [p["answers"][number] for p in self.players.values() if number in p["answers"]]
        if number in ORDER_ANSWERS:
            return
        correct = [answer for answer in answers if answer["correct"] is True]
        for answer in answers:
            answer["speed_points"] = sum(other["changed_at"] > answer["changed_at"] for other in correct) if answer["correct"] else 0
            answer["points"] = int(bool(answer["correct"])) + answer["speed_points"]

    def close(self):
        if self.active is None or self.questions[self.active]["stage"] not in ("open", "closing"):
            raise QuizError("Er staat geen vraag open.")
        question = self.questions[self.active]
        question["unconfirmed"] = [self.players[token]["name"] for token in self.awaiting] if question["stage"] == "closing" else []
        self.awaiting.clear()
        expected = correct_answer(self.active, question)
        if expected is not None:
            for player in self.players.values():
                answer = player["answers"].get(self.active)
                if answer is not None:
                    if self.active in ORDER_ANSWERS:
                        answer["positions_correct"] = sum(
                            any(order[index] == letter for order in ORDER_ANSWERS[self.active])
                            for index, letter in enumerate(answer["value"])
                        )
                        answer["correct"] = answer["positions_correct"] == 5
                        answer["points"] = answer["positions_correct"] + (2 if answer["correct"] else 0)
                    elif question["type"] == "slider":
                        answer["correct"] = int(answer["value"]) == int(expected)
                    else:
                        answer["correct"] = answer["value"] == expected
                    if self.active not in ORDER_ANSWERS:
                        answer["points"] = int(answer["correct"])
            self.award_speed(self.active)
            question["stage"] = "revealed"
        else:
            question["stage"] = "review"

    def grade(self, token, correct):
        if self.active not in OPEN_QUESTIONS or self.questions[self.active]["stage"] != "review":
            raise QuizError("Deze vraag kan nu niet worden beoordeeld.")
        if type(correct) is not bool:
            raise QuizError("Kies goed of fout.")
        player = self.players.get(token)
        answer = player["answers"].get(self.active) if player else None
        if answer is None:
            raise QuizError("Antwoord niet gevonden.")
        answer["correct"] = correct
        answer["points"] = int(correct)

    def reveal(self):
        if self.active not in OPEN_QUESTIONS or self.questions[self.active]["stage"] != "review":
            raise QuizError("Er is geen uitslag om te tonen.")
        for player in self.players.values():
            answer = player["answers"].get(self.active)
            if answer is not None and answer["correct"] is None:
                raise QuizError("Beoordeel eerst alle ingestuurde antwoorden.")
        self.award_speed(self.active)
        self.questions[self.active]["stage"] = "revealed"

    def state(self, token=None, host=False):
        player = self.players.get(token)
        question = self.questions.get(self.active)
        waiting_back = bool(player and question and self.active < player["furthest_seen"]
                            and not question.get("reopened", False))
        if player and question and question["stage"] == "open" and not waiting_back:
            player["furthest_seen"] = max(player["furthest_seen"], self.active)
        visible = dict(question) if question and not waiting_back else None
        result = {
            "question": visible,
            "color": self.color,
            "player": player["name"] if player else None,
            "submitted": len([p for p in self.players.values() if self.active in p["answers"]]),
            "player_count": len(self.players),
            "final": self.final,
        }
        if waiting_back:
            result["waiting_for"] = player["furthest_seen"]
        if player and question and question["stage"] == "closing" and token in self.awaiting:
            result["closing"] = {"number": self.active, "id": self.closing_id}
        if player and question and not waiting_back:
            answer = player["answers"].get(self.active)
            if answer:
                result["answer"] = {"value": answer["value"]}
                if question["stage"] == "revealed":
                    result["answer"]["correct"] = answer["correct"]
                    result["answer"]["points"] = answer["points"]
                    result["answer"]["speed_points"] = answer["speed_points"]
                    if question["type"] == "order":
                        result["answer"]["positions_correct"] = answer["positions_correct"]
        if question and question["stage"] == "revealed":
            expected = correct_answer(self.active, question)
            if expected is not None:
                result["correct_answer"] = expected
        if self.final or (question and question["stage"] == "revealed"):
            result["scores"] = [
                {"name": p["name"], "score": sum(
                    answer["points"] for number, answer in p["answers"].items()
                    if self.questions[number]["stage"] == "revealed"
                )}
                for p in self.players.values()
            ]
        if self.final:
            result["pending_reviews"] = [
                number for number in OPEN_QUESTIONS
                if self.questions[number]["stage"] == "review"
                and any(number in p["answers"] for p in self.players.values())
            ]
        if host:
            if question and question["stage"] == "closing":
                result["closing_waiting"] = len(self.awaiting)
            result["responses"] = [
                {"token": player_token, "name": p["name"], **p["answers"][self.active]}
                for player_token, p in self.players.items()
                if self.active in p["answers"] and question["stage"] != "open"
            ] if question else []
        return result


def local_address():
    try:
        ports = subprocess.run(
            ["/usr/sbin/networksetup", "-listallhardwareports"],
            capture_output=True, text=True, timeout=3, check=True,
        ).stdout
        is_wifi = False
        for line in ports.splitlines():
            if line.startswith("Hardware Port:"):
                is_wifi = line.split(":", 1)[1].strip() in ("Wi-Fi", "AirPort")
            elif is_wifi and line.startswith("Device:"):
                device = line.split(":", 1)[1].strip()
                address = subprocess.run(
                    ["/usr/sbin/ipconfig", "getifaddr", device],
                    capture_output=True, text=True, timeout=3, check=True,
                ).stdout.strip()
                return str(ipaddress.IPv4Address(address))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            return sock.getsockname()[0]
    except OSError:
        return None


def make_qr(url):
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-l", "JavaScript", str(LIVE / "make-qr.js"), url],
            capture_output=True, text=True, timeout=15, check=True,
        )
        png = base64.b64decode(result.stdout.strip(), validate=True)
    except (OSError, subprocess.SubprocessError, binascii.Error) as error:
        raise ValueError("QR-code kon niet worden gemaakt: {}".format(error)) from error
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("QR-codegenerator gaf geen PNG-afbeelding terug.")
    return png


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalQuiz"

    def log_message(self, format, *args):
        # Do not log the presenter's secret URL.
        return

    def send_data(self, status, data, content_type="application/json; charset=utf-8"):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def error(self, status, message):
        self.send_data(status, {"error": message})

    def is_host(self):
        token = self.headers.get("X-Host-Token", "")
        return ipaddress.ip_address(self.client_address[0]).is_loopback and secrets.compare_digest(
            token.encode("utf-8"), self.server.host_token.encode("utf-8")
        )

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise QuizError("Ongeldige aanvraag.")
        if not 0 < length <= MAX_BODY:
            raise QuizError("Ongeldige aanvraaggrootte.")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise QuizError("Ongeldige JSON.")
        if not isinstance(data, dict):
            raise QuizError("Ongeldige aanvraag.")
        return data

    def serve_file(self, path):
        try:
            file = path.open("rb")
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            self.error(HTTPStatus.NOT_FOUND, "Bestand niet gevonden.")
            return
        with file:
            file.seek(0, 2)
            size = file.tell()
            start, end = 0, size - 1
            range_header = self.headers.get("Range")
            if range_header:
                try:
                    unit, value = range_header.split("=", 1)
                    first, last = value.split("-", 1)
                    if unit != "bytes" or "," in value or size == 0:
                        raise ValueError
                    if first:
                        start = int(first)
                        end = min(int(last), end) if last else end
                    else:
                        suffix = int(last)
                        if suffix <= 0:
                            raise ValueError
                        start = max(0, size - suffix)
                    if start < 0 or start >= size or end < start:
                        raise ValueError
                except ValueError:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", "bytes */{}".format(size))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type == "application/javascript":
                content_type += "; charset=utf-8"
            self.send_response(HTTPStatus.PARTIAL_CONTENT if range_header else HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(max(0, end - start + 1)))
            self.send_header("Accept-Ranges", "bytes")
            if range_header:
                self.send_header("Content-Range", "bytes {}-{}/{}".format(start, end, size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            file.seek(start)
            remaining = max(0, end - start + 1)
            while remaining:
                chunk = file.read(min(65536, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    print("Een browser stopte met laden; de quiz blijft actief.", flush=True)
                    break
                remaining -= len(chunk)

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/api/state":
            with self.server.quiz.lock:
                self.send_data(HTTPStatus.OK, self.server.quiz.state(self.headers.get("X-Player-Token")))
        elif path == "/api/host/state":
            if not self.is_host():
                self.error(HTTPStatus.FORBIDDEN, "Geen toegang tot presentatorbediening.")
                return
            with self.server.quiz.lock:
                state = self.server.quiz.state(host=True)
                state["join_url"] = self.server.join_url
                state["qr_available"] = self.server.qr_png is not None
                self.send_data(HTTPStatus.OK, state)
        elif path == "/api/qr":
            if self.server.qr_png is None:
                self.error(HTTPStatus.SERVICE_UNAVAILABLE, "De QR-code is niet beschikbaar.")
                return
            self.send_data(HTTPStatus.OK, self.server.qr_png, "image/png")
        elif path.startswith("/host/"):
            token = path[len("/host/"):]
            if not ipaddress.ip_address(self.client_address[0]).is_loopback or not secrets.compare_digest(
                token.encode("utf-8"), self.server.host_token.encode("utf-8")
            ):
                self.error(HTTPStatus.FORBIDDEN, "Geen toegang tot presentatorbediening.")
                return
            self.serve_file(LIVE / "host.html")
        elif path == "/":
            self.serve_file(LIVE / "player.html")
        elif path in ("/livequiz/host.js", "/livequiz/player.js", "/livequiz/live.css"):
            self.serve_file(ROOT / path.lstrip("/"))
        else:
            relative = Path(path.lstrip("/"))
            allowed = relative.name in {"quiz.html", "quiz.css", "styles.css", "script.js"}
            allowed = allowed and len(relative.parts) == 1
            allowed = allowed or (
                len(relative.parts) in (1, 2)
                and (len(relative.parts) == 1 or relative.parts[0] == "img")
                and relative.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp3"}
            )
            target = (ROOT / relative).resolve()
            if not allowed or ROOT not in target.parents or any(part.startswith(".") for part in relative.parts):
                self.error(HTTPStatus.NOT_FOUND, "Bestand niet gevonden.")
                return
            self.serve_file(target)

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not origin or urlsplit(origin).netloc != self.headers.get("Host"):
            self.error(HTTPStatus.FORBIDDEN, "Ongeldige herkomst.")
            return
        path = urlsplit(self.path).path
        if path.startswith("/api/host/") and not self.is_host():
            self.error(HTTPStatus.FORBIDDEN, "Geen toegang tot presentatorbediening.")
            return
        try:
            data = self.read_json()
            quiz = self.server.quiz
            with quiz.lock:
                if path == "/api/join":
                    result = {"token": quiz.join(data.get("name"))}
                elif path == "/api/answer":
                    quiz.submit(self.headers.get("X-Player-Token"), data.get("number"), data.get("value"))
                    result = {"ok": True}
                elif path == "/api/ack":
                    quiz.acknowledge(self.headers.get("X-Player-Token"), data.get("number"), data.get("id"))
                    result = {"ok": True}
                elif path == "/api/host/activate":
                    quiz.activate(data.get("number"), data.get("color", "rode"), data.get("final", False))
                    result = {"ok": True}
                elif path == "/api/host/close":
                    quiz.close()
                    result = {"ok": True}
                elif path == "/api/host/begin-close":
                    quiz.begin_close()
                    result = {"ok": True}
                elif path == "/api/host/reopen":
                    quiz.reopen()
                    result = {"ok": True}
                elif path == "/api/host/grade":
                    quiz.grade(data.get("token"), data.get("correct"))
                    result = {"ok": True}
                elif path == "/api/host/reveal":
                    quiz.reveal()
                    result = {"ok": True}
                elif path == "/api/host/stop":
                    result = {"ok": True}
                else:
                    self.error(HTTPStatus.NOT_FOUND, "Onbekende actie.")
                    return
            self.send_data(HTTPStatus.OK, result)
            if path == "/api/host/stop":
                threading.Thread(target=self.server.shutdown, daemon=True).start()
        except QuizError as error:
            self.error(HTTPStatus.BAD_REQUEST, str(error))


def main():
    parser = argparse.ArgumentParser(description="Start de lokale livequiz.")
    parser.add_argument("--port", type=int, default=8765, help="poortnummer (standaard: 8765)")
    parser.add_argument("--address", help="lokaal IPv4-adres voor de deelnemerslink")
    parser.add_argument("--open", action="store_true", help="open de presentatie automatisch")
    args = parser.parse_args()
    try:
        if args.address:
            ipaddress.IPv4Address(args.address)
        questions = load_questions(ROOT / "quiz.html")
        server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    except (OSError, ValueError) as error:
        parser.exit(1, "Kan de livequiz niet starten: {}\n".format(error))
    server.quiz = Quiz(questions)
    server.host_token = secrets.token_urlsafe(32)
    address = args.address or local_address()
    server.join_url = "http://{}:{}/".format(address, server.server_port) if address else None
    server.qr_png = None
    if server.join_url:
        try:
            server.qr_png = make_qr(server.join_url)
        except ValueError as error:
            print("{} Gebruik de deelnemerslink zonder QR-code.".format(error), flush=True)
    host_url = "http://127.0.0.1:{}/host/{}".format(server.server_port, server.host_token)
    print("Presentator (alleen op deze computer):")
    print(host_url)
    print("Deelnemers: {}".format(server.join_url or "controleer het lokale IP-adres van deze computer"))
    print("Stop met Ctrl+C. Antwoorden en scores worden dan gewist.", flush=True)
    if args.open:
        try:
            opened = webbrowser.open(host_url)
        except (OSError, webbrowser.Error) as error:
            opened = False
            print("Browser openen mislukt: {}".format(error), flush=True)
        if not opened:
            print("Open de presentatorlink hierboven om de quiz te starten.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("\nLivequiz gestopt.")


if __name__ == "__main__":
    main()
