const frame = document.querySelector("#presentation");
const resultSlide = document.querySelector("#result-slide");
const joinCard = document.querySelector("#join-card");
const qrImage = document.querySelector("#join-qr");
const qrFrame = document.querySelector("#qr-frame");
const qrStatus = document.querySelector("#qr-status");
const statusBar = document.querySelector("#host-status");
const hostContent = document.querySelector("#host-content");
const slideHint = document.querySelector("#slide-hint");
const errorMessage = document.querySelector("#host-error");
const hostToken = decodeURIComponent(location.pathname.slice("/host/".length));
const colors = ["rode", "paarse", "witte"];
let lastSlideKey;
let slideTimer;
let activation = Promise.resolve();
let currentState;
let renderedState = "";
let refreshVersion = 0;
let polling = false;
let connectionError = false;
let busy = false;
let replayingKey = false;
let stopped = false;
let qrUrl;
let showingFinal = false;
let initialRefresh;
let closingPromise;
let saveWarning = "";

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

function setError(message) {
    errorMessage.textContent = message || saveWarning;
    errorMessage.hidden = !errorMessage.textContent;
}

function setTheme(node, color) {
    colors.forEach((name) => node.classList.toggle(`theme-${name}`, name === color));
}

async function request(path, data) {
    const response = await fetch(path, {
        method: data ? "POST" : "GET",
        headers: {
            "X-Host-Token": hostToken,
            ...(data ? { "Content-Type": "application/json" } : {})
        },
        ...(data ? { body: JSON.stringify(data) } : {})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Aanvraag mislukt.");
    return result;
}

async function action(path, data = {}) {
    if (busy) return false;
    busy = true;
    try {
        await request(path, data);
        setError("");
        await refresh();
        return true;
    } catch (error) {
        setError(error.message);
        return false;
    } finally {
        busy = false;
    }
}

function closeQuestion() {
    if (closingPromise) return closingPromise;
    closingPromise = (async () => {
        busy = true;
        try {
            if (currentState.question.stage === "open") await request("/api/host/begin-close", {});
            const deadline = Date.now() + 4000;
            let state;
            do {
                state = await request("/api/host/state");
                statusBar.textContent = `Antwoorden opslaan · ${state.closing_waiting} deelnemer(s) wachten`;
                if (!state.closing_waiting) break;
                await new Promise((resolve) => setTimeout(resolve, 200));
            } while (Date.now() < deadline);
            await request("/api/host/close", {});
            ++refreshVersion;
            const closedState = await request("/api/host/state");
            currentState = closedState;
            render(closedState);
            const missed = closedState.question.unconfirmed || [];
            saveWarning = missed.length ? `Niet bevestigd door ${missed.join(", ")}. Laatst opgeslagen antwoorden zijn gebruikt, indien beschikbaar.` : "";
            setError("");
            return true;
        } catch (error) {
            setError(`Afsluiten mislukt: ${error.message}`);
            return false;
        } finally {
            busy = false;
        }
    })().finally(() => { closingPromise = undefined; });
    return closingPromise;
}

function showResult(visible) {
    resultSlide.hidden = !visible;
    document.querySelector("#host-menu").open = false;
    if (visible) resultSlide.focus({ preventScroll: true });
}

function addReopenButton(parent) {
    const reopen = element("button", "Vraag opnieuw openen", "slide-button");
    reopen.type = "button";
    reopen.addEventListener("click", async () => {
        if (await action("/api/host/reopen")) showResult(false);
    });
    parent.append(reopen);
}

function render(state) {
    document.querySelector("#join-url").textContent = state.join_url || "Geen lokaal IP-adres gevonden. Controleer je wifi.";
    if (!state.join_url) {
        qrFrame.hidden = true;
        qrStatus.hidden = false;
        qrStatus.textContent = "Geen lokaal IP-adres gevonden. Controleer je wifi en start opnieuw.";
    } else if (!state.qr_available) {
        qrFrame.hidden = true;
        qrStatus.hidden = false;
        qrStatus.textContent = "QR-code niet beschikbaar. Gebruik de link in het LIVE-menu.";
    } else if (qrUrl !== state.join_url) {
        qrUrl = state.join_url;
        qrStatus.hidden = true;
        qrImage.src = "/api/qr";
    }
    const question = state.question;
    const label = state.final ? (state.pending_reviews.length ? "Voorlopige eindstand" : "Eindstand") :
        question ? `Vraag ${question.number}` : "Wachten";
    statusBar.textContent = `${label} · ${state.player_count} deelnemer(s)${state.final ? "" : ` · ${state.submitted} antwoord(en)`}`;
    setTheme(resultSlide, state.color);

    if (state.final && !showingFinal) {
        showingFinal = true;
        showResult(true);
    } else if (!state.final && showingFinal) {
        showingFinal = false;
        showResult(false);
    }

    const key = JSON.stringify([state.final, state.pending_reviews, question, state.responses, state.scores, state.correct_answer]);
    if (key === renderedState) return;
    renderedState = key;
    hostContent.replaceChildren();
    slideHint.textContent = "";
    if (state.final) {
        const scores = [...state.scores].sort((a, b) => b.score - a.score);
        const pending = state.pending_reviews.length > 0;
        hostContent.append(element("p", "DE EINDEJAARSQUIZ", "result-kicker"));
        hostContent.append(element("h1", pending ? "Voorlopige eindstand" : "Eindstand", "result-title"));
        if (pending) {
            hostContent.append(element("p", `Beoordeel eerst de antwoorden van vraag ${state.pending_reviews.join(", ")} voor de definitieve uitslag.`, "result-subtitle"));
        }
        if (!scores.length) {
            hostContent.append(element("p", "Er doen nog geen deelnemers mee.", "result-subtitle"));
        } else {
            const winners = scores.filter((score) => score.score === scores[0].score);
            const winnerLabel = pending ? "Voorlopig aan kop" : winners.length === 1 ? "Winnaar" : "Winnaars";
            hostContent.append(element("p", `${winnerLabel}: ${winners.map((winner) => winner.name).join(" & ")}`, "final-winner"));
            const list = element("ol", undefined, "result-list");
            scores.forEach((score, index) => {
                const rank = scores.findIndex((entry) => entry.score === score.score) + 1;
                const row = element("li", undefined, `result-row final-row${index < winners.length ? " winner" : ""}`);
                row.append(element("span", `${rank}. ${score.name}`),
                    element("span", `${score.score} ${score.score === 1 ? "punt" : "punten"}`));
                list.append(row);
            });
            hostContent.append(list);
        }
        slideHint.textContent = "← Vorige slide";
        return;
    }
    if (!question) return;

    hostContent.append(element("p", `VRAAG ${question.number}`, "result-kicker"));

    if (question.stage === "review") {
        hostContent.append(element("h1", "Antwoorden beoordelen", "result-title"));
        hostContent.append(element("p", "Welke antwoorden keur je goed?", "result-subtitle"));
        const list = element("div", undefined, "review-list");
        if (!state.responses.length) list.append(element("p", "Er zijn geen antwoorden ingestuurd."));
        state.responses.forEach((response) => {
            const row = element("div", undefined, "review-item");
            const text = element("div");
            text.append(element("strong", response.name), element("p", response.value));
            const actions = element("div", undefined, `review-actions${response.correct !== null ? " has-selection" : ""}`);
            const correct = element("button", "Goed", `slide-button${response.correct === true ? " selected" : ""}`);
            const incorrect = element("button", "Fout", `slide-button${response.correct === false ? " selected" : ""}`);
            correct.type = incorrect.type = "button";
            correct.setAttribute("aria-pressed", String(response.correct === true));
            incorrect.setAttribute("aria-pressed", String(response.correct === false));
            correct.addEventListener("click", () => action("/api/host/grade", { token: response.token, correct: true }));
            incorrect.addEventListener("click", () => action("/api/host/grade", { token: response.token, correct: false }));
            actions.append(correct, incorrect);
            row.append(text, actions);
            list.append(row);
        });
        hostContent.append(list);
        const reveal = element("button", "Toon tussenstand →", "slide-button");
        reveal.type = "button";
        reveal.addEventListener("click", () => action("/api/host/reveal"));
        hostContent.append(reveal);
        addReopenButton(hostContent);
        slideHint.textContent = "← Vraag   ·   → Tussenstand";
        return;
    }

    if (question.stage === "revealed") {
        hostContent.append(element("h1", "Tussenstand", "result-title"));
        hostContent.append(element("p", question.title, "result-question"));
        if (state.correct_answer) {
            const index = question.type === "choice" ? question.choices.indexOf(state.correct_answer) : -1;
            const letter = index >= 0 ? `${String.fromCharCode(65 + index)} · ` : "";
            hostContent.append(element("p", `Het juiste antwoord: ${letter}${state.correct_answer}`, "result-subtitle"));
        }
        const list = element("ul", undefined, "result-list");
        const scores = [...state.scores].sort((a, b) => b.score - a.score);
        if (!scores.length) hostContent.append(element("p", "Er doen nog geen deelnemers mee.", "result-subtitle"));
        scores.forEach((score) => {
            const response = state.responses.find((item) => item.name === score.name);
            const row = element("li", undefined, "result-row");
            const name = element("span", score.name);
            const outcome = response ? (question.type === "order" ? ` · ${response.positions_correct}/5 goed · ${response.points} punten` :
                response.correct ? ` · goed · +${response.speed_points} ${response.speed_points === 1 ? "tijdpunt" : "tijdpunten"}` : " · fout") : " · geen antwoord";
            name.append(element("span", outcome, "result-answer"));
            row.append(name, element("span", `${score.score} ${score.score === 1 ? "punt" : "punten"}`));
            list.append(row);
        });
        hostContent.append(list);
        addReopenButton(hostContent);
        slideHint.textContent = "← Vraag   ·   → Volgende slide";
    }
}

async function refresh() {
    if (stopped) return;
    const version = ++refreshVersion;
    try {
        const state = await request("/api/host/state");
        if (version !== refreshVersion) return;
        currentState = state;
        if (connectionError) {
            setError("");
            connectionError = false;
        }
        render(state);
    } catch (error) {
        if (version !== refreshVersion) return;
        connectionError = true;
        statusBar.textContent = "Verbinding verloren";
        setError(`Verbinding met de server verloren: ${error.message}`);
    }
}

function slideInfo() {
    const doc = frame.contentDocument;
    const main = doc && doc.querySelector("main");
    if (!main) return null;
    const slides = Array.from(main.querySelectorAll(":scope > section"));
    if (!slides.length) return null;
    const scrollY = frame.contentWindow.scrollY;
    let top = main.getBoundingClientRect().top + scrollY;
    const positions = slides.map((slide) => {
        const position = top;
        top += slide.offsetHeight;
        return position;
    });
    const index = positions.reduce((best, position, i) =>
        Math.abs(position - scrollY) < Math.abs(positions[best] - scrollY) ? i : best, 0);
    const slide = slides[index];
    const label = slide.querySelector(".quiz-p");
    const match = label && label.textContent.trim().match(/^Vraag\s+(\d+)$/i);
    const number = match ? Number(match[1]) : null;
    return {
        number: number >= 1 && number <= 26 ? number : null,
        color: colors.find((color) => slide.classList.contains(color)) || "rode",
        final: index === slides.length - 1,
        index
    };
}

function syncSlide() {
    if (stopped) return;
    const slide = slideInfo();
    if (!slide) return;
    joinCard.hidden = slide.index !== 0;
    const key = JSON.stringify(slide);
    if (lastSlideKey === key) return;
    lastSlideKey = key;
    activation = activation.then(async () => {
        try {
            await refresh();
            if (currentState && currentState.question && currentState.question.number !== slide.number &&
                ["open", "closing"].includes(currentState.question.stage)) {
                if (!(await closeQuestion())) {
                    if (lastSlideKey === key) lastSlideKey = undefined;
                    return;
                }
            }
            await request("/api/host/activate", slide);
            setError("");
            await refresh();
        } catch (error) {
            if (lastSlideKey === key) lastSlideKey = undefined;
            setError(`Synchroniseren mislukt: ${error.message}`);
        }
    });
}

function navigate(key) {
    document.querySelector("#host-menu").open = false;
    replayingKey = true;
    frame.contentDocument.dispatchEvent(new KeyboardEvent("keydown", {
        key, bubbles: true, cancelable: true
    }));
    replayingKey = false;
}

function handleKey(event) {
    if (replayingKey || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return false;
    if (stopped) {
        event.preventDefault();
        return true;
    }
    if (event.target && typeof event.target.closest === "function" &&
        event.target.closest("input, textarea, select, [contenteditable]")) return false;
    const forward = event.key === "ArrowRight" || event.key === "ArrowDown";

    if (!resultSlide.hidden) {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.repeat || busy) return true;
        if (currentState && currentState.final) {
            if (!forward) {
                showResult(false);
                navigate(event.key);
            }
        } else if (!forward) {
            showResult(false);
        } else if (currentState && currentState.question && currentState.question.stage === "review") {
            action("/api/host/reveal");
        } else if (currentState && currentState.question && currentState.question.stage === "revealed") {
            showResult(false);
            navigate(event.key);
        }
        return true;
    }

    const slide = slideInfo();
    if (!forward || !slide || slide.number === null) return false;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.repeat || busy) return true;
    syncSlide();
    activation.then(async () => {
        await refresh();
        if (!currentState || !currentState.question || currentState.question.number !== slide.number) {
            setError("De vraag kon niet worden gesynchroniseerd. Probeer het opnieuw.");
            return;
        }
        if (["open", "closing"].includes(currentState.question.stage) && !(await closeQuestion())) return;
        showResult(true);
    });
    return true;
}

frame.addEventListener("load", async () => {
    await initialRefresh;
    frame.contentDocument.addEventListener("keydown", handleKey, true);
    frame.contentWindow.addEventListener("scroll", () => {
        clearTimeout(slideTimer);
        slideTimer = setTimeout(() => {
            slideTimer = undefined;
            syncSlide();
        }, 200);
    }, { passive: true });
    if (currentState && currentState.final) {
        const main = frame.contentDocument.querySelector("main");
        const slides = Array.from(main.querySelectorAll(":scope > section"));
        const top = slides.slice(0, -1).reduce((sum, slide) => sum + slide.offsetHeight,
            main.getBoundingClientRect().top + frame.contentWindow.scrollY);
        frame.contentWindow.scrollTo({ top, behavior: "instant" });
    }
    syncSlide();
});

qrImage.addEventListener("load", () => {
    qrFrame.hidden = false;
    qrStatus.hidden = true;
});
qrImage.addEventListener("error", () => {
    qrFrame.hidden = true;
    qrStatus.hidden = false;
    qrStatus.textContent = "QR-code laden mislukt. Gebruik de link in het LIVE-menu.";
});

document.querySelector("#stop-quiz").addEventListener("click", async () => {
    if (!window.confirm("Quiz stoppen? Alle antwoorden en scores worden gewist.")) return;
    try {
        await request("/api/host/stop", {});
        stopped = true;
        clearInterval(heartbeat);
        clearTimeout(slideTimer);
        setError("");
        joinCard.hidden = true;
        statusBar.textContent = "Quiz gestopt";
        hostContent.replaceChildren(
            element("p", "LIVEQUIZ", "result-kicker"),
            element("h1", "Tot de volgende keer!", "result-title"),
            element("p", "De quiz is gestopt. Je kunt dit venster sluiten.", "result-subtitle")
        );
        slideHint.textContent = "";
        showResult(true);
    } catch (error) {
        setError(`Stoppen mislukt: ${error.message}`);
    }
});

document.addEventListener("keydown", (event) => {
    if (handleKey(event)) return;
    if (!resultSlide.hidden || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    if (event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable]")) return;
    event.preventDefault();
    navigate(event.key);
});

initialRefresh = refresh();
frame.src = "/quiz.html";
const heartbeat = setInterval(() => {
    if (!polling) {
        polling = true;
        refresh().finally(() => { polling = false; });
    }
    if (!slideTimer) syncSlide();
}, 1000);
