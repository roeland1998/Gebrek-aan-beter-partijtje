const content = document.querySelector("#player-content");
const errorMessage = document.querySelector("#player-error");
const connection = document.querySelector("#connection");
const colors = ["rode", "paarse", "witte"];
let token = localStorage.getItem("livequiz-player-token");
let viewKey = "";
let refreshVersion = 0;
let polling = false;
let connectionError = false;
let draft;
let acknowledgement;
let acknowledgedId;
let saveError = false;

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

async function request(path, data) {
    const response = await fetch(path, {
        method: data ? "POST" : "GET",
        headers: {
            ...(data ? { "Content-Type": "application/json" } : {}),
            ...(token ? { "X-Player-Token": token } : {})
        },
        ...(data ? { body: JSON.stringify(data) } : {})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Aanvraag mislukt.");
    return result;
}

function pump(current) {
    if (current.inflight) return current.inflight;
    current.inflight = (async () => {
        while (current.pending) {
            const update = current.pending;
            current.pending = null;
            try {
                await request("/api/answer", { number: current.number, value: update.value });
            } catch (error) {
                if (!current.pending) current.pending = update;
                throw error;
            }
        }
        if (current.status.isConnected) current.status.textContent = "Opgeslagen · Je kunt nog wijzigen.";
        if (saveError && !connectionError) errorMessage.textContent = "";
        saveError = false;
    })().finally(() => { current.inflight = null; });
    return current.inflight;
}

function save(current, value) {
    if (current.frozen) return;
    current.pending = { value };
    current.status.textContent = "Opslaan…";
    pump(current).catch((error) => {
        saveError = true;
        errorMessage.textContent = `Antwoord nog niet opgeslagen: ${error.message}`;
    });
}

function acknowledgeClosing(state) {
    const closing = state.closing;
    if (!closing || closing.id === acknowledgedId || acknowledgement) return;
    const current = draft && draft.number === closing.number ? draft : null;
    if (current) current.frozen = true;
    acknowledgement = (async () => {
        if (current) {
            await pump(current);
        } else if (!state.waiting_for && state.question &&
                   ["slider", "order"].includes(state.question.type) && !state.answer) {
            throw new Error("De vraag is niet op je telefoon geopend.");
        }
        await request("/api/ack", closing);
        acknowledgedId = closing.id;
    })().catch((error) => {
        saveError = true;
        errorMessage.textContent = `Antwoord niet bevestigd: ${error.message}`;
    }).finally(() => { acknowledgement = null; });
}

function renderOrder(question, state) {
    const form = element("form", undefined, "order-form");
    const hint = element("p", "Sleep de letters in de juiste volgorde, of gebruik de pijltjes.", "player-copy");
    const list = element("div", undefined, "order-list");
    const status = element("p", "", "player-status");
    const order = state.answer ? state.answer.value.split("") : ["A", "B", "C", "D", "E"];
    const current = draft = { number: question.number, status, pending: null, inflight: null, frozen: false };
    const rows = [];

    function update() {
        rows.forEach(({ handle, up, down }, index) => {
            handle.textContent = `⠿  ${order[index]}`;
            handle.setAttribute("aria-label", `Sleep antwoord ${order[index]}`);
            up.setAttribute("aria-label", `Verplaats ${order[index]} omhoog`);
            down.setAttribute("aria-label", `Verplaats ${order[index]} omlaag`);
            up.disabled = index === 0;
            down.disabled = index === order.length - 1;
        });
    }

    function move(from, to) {
        if (current.frozen || from === to || to < 0 || to >= order.length) return;
        order.splice(to, 0, order.splice(from, 1)[0]);
        update();
        save(current, order.join(""));
    }

    order.forEach((_, index) => {
        const row = element("div", undefined, "order-row");
        row.dataset.index = index;
        const handle = element("div", undefined, "order-handle");
        const up = element("button", "↑", "order-move");
        const down = element("button", "↓", "order-move");
        up.type = down.type = "button";
        up.addEventListener("click", () => move(index, index - 1));
        down.addEventListener("click", () => move(index, index + 1));
        handle.addEventListener("pointerdown", (event) => {
            if (current.frozen || event.button !== 0) return;
            event.preventDefault();
            let current = index;
            handle.setPointerCapture(event.pointerId);
            handle.classList.add("dragging");
            function onMove(moveEvent) {
                const target = document.elementFromPoint(moveEvent.clientX, moveEvent.clientY);
                const targetRow = target && target.closest(".order-row");
                if (!targetRow || !list.contains(targetRow)) return;
                const next = Number(targetRow.dataset.index);
                rows[current].handle.classList.remove("dragging");
                move(current, next);
                current = next;
                rows[current].handle.classList.add("dragging");
            }
            function onEnd() {
                rows[current].handle.classList.remove("dragging");
                handle.removeEventListener("pointermove", onMove);
                handle.removeEventListener("pointerup", onEnd);
                handle.removeEventListener("pointercancel", onEnd);
            }
            handle.addEventListener("pointermove", onMove);
            handle.addEventListener("pointerup", onEnd);
            handle.addEventListener("pointercancel", onEnd);
        });
        row.append(element("span", String(index + 1), "order-position"), handle, up, down);
        list.append(row);
        rows.push({ handle, up, down });
    });
    update();
    form.append(hint, list, status);
    form.addEventListener("submit", (event) => event.preventDefault());
    content.append(form);
    if (state.answer) status.textContent = "Opgeslagen · Je kunt nog wijzigen.";
    else save(current, order.join(""));
}

function render(state) {
    colors.forEach((color) => document.body.classList.toggle(`theme-${color}`, color === state.color));
    const open = state.question && state.question.stage === "open";
    const key = JSON.stringify([state.player, state.final, state.pending_reviews, state.scores, state.question,
        open ? null : state.answer, state.correct_answer, state.waiting_for]);
    if (key === viewKey) return;
    viewKey = key;
    content.replaceChildren();

    if (!state.player) {
        const container = element("div", undefined, "player-center");
        container.append(element("p", "DE EINDEJAARSQUIZ", "player-kicker"));
        container.append(element("h1", "Doe je mee?", "player-title"));
        const form = element("form");
        const label = element("label", "Hoe heet je?", "player-label");
        label.htmlFor = "name";
        const input = element("input", undefined, "player-input");
        input.id = "name";
        input.type = "text";
        input.maxLength = 30;
        input.required = true;
        input.autocomplete = "nickname";
        input.placeholder = "Je naam";
        const button = element("button", "Meedoen →", "player-action");
        button.type = "submit";
        form.append(label, input, button);
        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            button.disabled = true;
            try {
                const result = await request("/api/join", { name: input.value });
                token = result.token;
                localStorage.setItem("livequiz-player-token", token);
                errorMessage.textContent = "";
                await refresh();
            } catch (error) {
                errorMessage.textContent = error.message;
            } finally {
                button.disabled = false;
            }
        });
        container.append(form);
        content.append(container);
        return;
    }

    if (state.final) {
        const container = element("div", undefined, "player-center");
        const pending = state.pending_reviews.length > 0;
        const score = state.scores.find((item) => item.name === state.player);
        const rank = 1 + state.scores.filter((item) => item.score > score.score).length;
        const tied = state.scores.filter((item) => item.score === score.score).length > 1;
        container.append(element("p", pending ? "VOORLOPIGE EINDSTAND" : "EINDSTAND", "player-kicker"));
        container.append(element("h1", rank === 1 ? (pending ? "Voorlopig aan kop!" : tied ? "Gedeelde winst!" : "Gewonnen!") :
            `${tied ? "Gedeeld op" : "Op"} plek ${rank}!`, "player-title"));
        container.append(element("p", `Je hebt ${score.score} ${score.score === 1 ? "punt" : "punten"}.`, "player-copy"));
        if (pending) container.append(element("p", "Niet alle antwoorden zijn al beoordeeld.", "player-copy"));
        container.append(element("p", "Bekijk de ranglijst op het grote scherm.", "player-copy"));
        content.append(container);
        return;
    }

    const question = state.question;
    if (!question) {
        const container = element("div", undefined, "player-center");
        container.append(element("p", `HI ${state.player.toUpperCase()}!`, "player-kicker"));
        container.append(element("h1", "Kijk naar het scherm.", "player-title"));
        container.append(element("p", state.waiting_for ? "Wacht tot de quiz weer verdergaat." :
            "Je ziet de antwoordopties zodra de vraag is geopend.", "player-copy"));
        content.append(container);
        return;
    }

    content.append(element("p", `VRAAG ${question.number}`, "player-kicker"));
    if (question.stage === "open" && question.type === "choice") {
        const list = element("div", undefined, `choice-list${state.answer ? " has-selection" : ""}`);
        list.setAttribute("role", "group");
        list.setAttribute("aria-label", "Kies je antwoord");
        const buttons = [];
        const status = element("p", state.answer ? "Opgeslagen · Je kunt nog wijzigen." : "Tik op je antwoord.", "player-status");
        const current = draft = { number: question.number, status, pending: null, inflight: null, frozen: false };
        question.choices.forEach((choice, index) => {
            const letter = String.fromCharCode(65 + index);
            const selected = Boolean(state.answer && state.answer.value === choice);
            const button = element("button", undefined, `choice${selected ? " selected" : ""}`);
            button.type = "button";
            button.setAttribute("aria-label", `Antwoord ${letter}`);
            button.setAttribute("aria-pressed", String(selected));
            button.append(element("span", letter));
            if (selected) {
                const check = element("span", undefined, "choice-check");
                check.setAttribute("aria-hidden", "true");
                button.append(check);
            }
            button.addEventListener("click", () => {
                if (current.frozen) return;
                list.classList.add("has-selection");
                buttons.forEach((item) => {
                    const selectedItem = item === button;
                    item.classList.toggle("selected", selectedItem);
                    item.setAttribute("aria-pressed", String(selectedItem));
                    const oldCheck = item.querySelector(".choice-check");
                    if (oldCheck) oldCheck.remove();
                    if (selectedItem) {
                        const check = element("span", undefined, "choice-check");
                        check.setAttribute("aria-hidden", "true");
                        item.append(check);
                    }
                });
                save(current, choice);
            });
            buttons.push(button);
            list.append(button);
        });
        content.append(list);
        content.append(status);
        return;
    }

    if (question.stage === "open" && question.type === "order") {
        renderOrder(question, state);
        return;
    }

    if (question.stage === "open") {
        const container = element("div", undefined, "player-center");
        container.append(element("h1", "Jouw antwoord.", "player-title"));
        const form = element("form");
        const label = element("label", question.type === "month" ? "Kies een maand" :
            question.type === "slider" ? "Kies een getal" : "Typ je antwoord", "player-label");
        label.htmlFor = "answer";
        const input = element(question.type === "month" ? "select" :
            question.type === "open" ? "textarea" : "input", undefined,
            question.type === "slider" ? "player-range" : "player-input");
        input.id = "answer";
        input.name = "answer";
        input.required = true;
        if (question.type === "month") {
            const placeholder = element("option", "Kies een maand");
            placeholder.value = "";
            input.append(placeholder);
            question.choices.forEach((month) => input.append(element("option", month)));
        } else if (question.type === "slider") {
            input.type = "range";
            input.min = question.min;
            input.max = question.max;
            input.step = 1;
        } else if (question.type === "number") {
            input.type = "number";
            input.min = "0";
            input.step = "1";
            input.inputMode = "numeric";
        } else {
            input.maxLength = 300;
        }
        input.value = state.answer ? state.answer.value : question.type === "slider" ? String(question.min) : "";
        form.append(label);
        if (question.type === "slider") {
            const output = element("output", input.value, "range-value");
            output.setAttribute("for", "answer");
            input.addEventListener("input", () => { output.textContent = input.value; });
            form.append(output, input);
            const limits = element("div", undefined, "range-limits");
            limits.append(element("span", String(question.min)), element("span", String(question.max)));
            form.append(limits);
        } else {
            form.append(input);
            if (question.type === "number") {
                form.append(element("p", "Vul een heel getal in, zonder punten of komma's.", "player-copy"));
            }
        }
        const status = element("p", state.answer ? "Opgeslagen · Je kunt nog wijzigen." : "", "player-status");
        const current = draft = { number: question.number, status, pending: null, inflight: null, frozen: false };
        input.addEventListener("input", () => save(current, input.value));
        form.append(status);
        form.addEventListener("submit", (event) => event.preventDefault());
        container.append(form);
        content.append(container);
        if (question.type === "slider" && !state.answer) save(current, input.value);
        return;
    }

    const container = element("div", undefined, "player-center");
    if (question.stage === "closing") {
        container.append(element("h1", "Even wachten.", "player-title"));
        container.append(element("p", "Je antwoord wordt opgeslagen.", "player-copy"));
    } else if (question.stage === "review") {
        container.append(element("h1", "Even wachten.", "player-title"));
        container.append(element("p", "De antwoorden worden nagekeken.", "player-copy"));
    } else if (question.stage === "revealed") {
        const title = state.answer ? (question.type === "order" ?
            `${state.answer.positions_correct} van de 5 goed!` : state.answer.correct ? "Goed!" : "Helaas!") : "Geen antwoord.";
        container.append(element("h1", title, "player-title"));
        if (state.answer) {
            const extra = question.type === "order" ? "" : `, waarvan ${state.answer.speed_points} ${state.answer.speed_points === 1 ? "tijdpunt" : "tijdpunten"}`;
            container.append(element("p", `${state.answer.points} ${state.answer.points === 1 ? "punt" : "punten"}${extra}.`, "player-copy"));
        }
        if (state.correct_answer) {
            const index = question.type === "choice" ? question.choices.indexOf(state.correct_answer) : -1;
            const answer = index >= 0 ? String.fromCharCode(65 + index) : state.correct_answer;
            container.append(element("p", `Het juiste antwoord is ${answer}.`, "player-copy"));
        } else if (state.answer) {
            container.append(element("p", state.answer.correct ? "Je antwoord is goedgekeurd." : "Je antwoord is niet goedgekeurd.", "player-copy"));
        }
        container.append(element("p", "Kijk op het grote scherm voor de tussenstand.", "player-copy"));
    }
    content.append(container);
}

async function refresh() {
    const version = ++refreshVersion;
    try {
        const state = await request("/api/state");
        if (version !== refreshVersion) return;
        if (token && !state.player) {
            token = null;
            localStorage.removeItem("livequiz-player-token");
            errorMessage.textContent = "Je sessie is verlopen. Meld je opnieuw aan.";
        } else if (connectionError) {
            errorMessage.textContent = "";
        }
        connectionError = false;
        connection.textContent = "● LIVE";
        acknowledgeClosing(state);
        render(state);
        if (draft && draft.pending && !draft.frozen) {
            pump(draft).catch((error) => {
                saveError = true;
                errorMessage.textContent = `Antwoord nog niet opgeslagen: ${error.message}`;
            });
        }
    } catch (error) {
        if (version !== refreshVersion) return;
        connectionError = true;
        connection.textContent = "Verbinding kwijt";
        errorMessage.textContent = `Opnieuw verbinden… ${error.message}`;
    }
}

refresh();
setInterval(() => {
    if (polling) return;
    polling = true;
    refresh().finally(() => { polling = false; });
}, 1000);
