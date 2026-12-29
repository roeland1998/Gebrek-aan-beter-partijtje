if (document.body.classList.contains("quiz")) {
    const main = document.querySelector("main");
    const slides = Array.from(main.querySelectorAll(":scope > section"));

    document.addEventListener("keydown", (event) => {
        const vooruit = event.key === "ArrowDown" || event.key === "ArrowRight";
        const achteruit = event.key === "ArrowUp" || event.key === "ArrowLeft";

        if (!vooruit && !achteruit) return;
        if (event.target instanceof Element &&
            event.target.closest("input, textarea, select, [contenteditable]")) return;

        event.preventDefault();
        if (event.repeat || slides.length === 0) return;

        let top = main.getBoundingClientRect().top + window.scrollY;
        const posities = slides.map((slide) => {
            const positie = top;
            top += slide.offsetHeight;
            return positie;
        });

        const huidige = posities.reduce((beste, positie, index) =>
            Math.abs(positie - window.scrollY) < Math.abs(posities[beste] - window.scrollY)
                ? index
                : beste
        , 0);

        const volgende = Math.max(
            0,
            Math.min(slides.length - 1, huidige + (vooruit ? 1 : -1))
        );

        const minderBeweging = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        window.scrollTo({
            top: posities[volgende],
            behavior: minderBeweging ? "instant" : "smooth"
        });
    });
}