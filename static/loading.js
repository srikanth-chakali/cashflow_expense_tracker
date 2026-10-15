(() => {
    "use strict";

    const root = document.documentElement;
    const loader = document.getElementById("cashflow-loader");
    const particles = document.getElementById("atmosphere-particles");
    const reducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    ).matches;
    const navigationMarkerKey = "cashflow-in-app-navigation";
    let inAppNavigation = false;

    try {
        const navigationMarker = Number(sessionStorage.getItem(navigationMarkerKey));
        inAppNavigation =
            Number.isFinite(navigationMarker) &&
            navigationMarker > 0 &&
            Date.now() >= navigationMarker &&
            Date.now() - navigationMarker < 10000;
        sessionStorage.removeItem(navigationMarkerKey);
    } catch (error) {
        console.error("Unable to read the CASHFLOW navigation state.", error);
    }

    root.classList.add("loader-js-ready");

    if (particles && !reducedMotion) {
        const particleTypes = [
            "rupee", "coin", "glow", "rupee", "glow", "coin",
            "rupee", "glow", "coin", "rupee", "glow", "coin"
        ];
        particleTypes.forEach((type, index) => {
            const particle = document.createElement("span");
            particle.className = `atmosphere-particle atmosphere-particle-${type}`;
            particle.setAttribute("aria-hidden", "true");
            particle.style.setProperty("--particle-x", `${6 + ((index * 37) % 89)}%`);
            particle.style.setProperty("--particle-delay", `${-((index * 3) % 24)}s`);
            particle.style.setProperty("--particle-duration", `${22 + ((index * 7) % 18)}s`);
            particle.style.setProperty("--particle-drift", `${(index % 2 ? -1 : 1) * (18 + (index % 4) * 9)}px`);
            particle.textContent = type === "rupee" ? "₹" : type === "coin" ? "₹" : "";
            particles.appendChild(particle);
        });
    }

    let contentAnimationsStarted = false;
    const revealPage = () => {
        if (loader) {
            loader.classList.add("is-hidden");
            loader.setAttribute("aria-hidden", "true");
        }
        root.classList.add("page-ready");
        if (!contentAnimationsStarted) {
            contentAnimationsStarted = true;
            animateProgressBars();
            animateFinancialValues();
        }
    };

    let initialRevealScheduled = false;
    const hideLoader = () => {
        if (!inAppNavigation && !reducedMotion) {
            if (!initialRevealScheduled) {
                initialRevealScheduled = true;
                window.setTimeout(revealPage, 2000);
            }
            return;
        }
        revealPage();
    };

    const animateProgressBars = () => {
        if (reducedMotion) return;
        document.querySelectorAll(".budget-track > div").forEach((bar) => {
            const targetWidth = bar.style.width;
            if (!targetWidth || targetWidth === "0%") return;
            bar.style.width = "0%";
            window.requestAnimationFrame(() => {
                bar.style.width = targetWidth;
            });
        });
    };

    const animateFinancialValues = () => {
        if (reducedMotion) return;
        document.querySelectorAll("[data-count-up]").forEach((element) => {
            const finalText = element.textContent.trim();
            const match = finalText.match(/^([^\d-]*)(-?[\d,]+)(\.\d+)?(.*)$/);
            if (!match) return;

            const prefix = match[1];
            const numericText = `${match[2]}${match[3] || ""}`.replace(/,/g, "");
            const target = Number(numericText);
            if (!Number.isFinite(target) || target === 0) return;

            const suffix = match[4];
            const decimals = match[3] ? match[3].length - 1 : 0;
            const startedAt = performance.now();
            const duration = 620;
            const draw = (now) => {
                const progress = Math.min((now - startedAt) / duration, 1);
                const eased = 1 - (1 - progress) ** 3;
                const value = progress === 1 ? numericText : (target * eased).toFixed(decimals);
                element.textContent = `${prefix}${value}${suffix}`;
                if (progress < 1) window.requestAnimationFrame(draw);
                else element.textContent = finalText;
            };
            element.textContent = `${prefix}${(0).toFixed(decimals)}${suffix}`;
            window.requestAnimationFrame(draw);
        });
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", hideLoader, { once: true });
    } else {
        window.requestAnimationFrame(hideLoader);
    }
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            revealPage();
            return;
        }
        hideLoader();
    });

    document.addEventListener("visibilitychange", () => {
        document.body.classList.toggle("page-is-hidden", document.hidden);
    });

    const showLoader = () => {
        if (!loader || reducedMotion) return;
        loader.classList.remove("is-hidden");
        loader.setAttribute("aria-hidden", "false");
    };

    const markInAppNavigation = () => {
        try {
            sessionStorage.setItem(navigationMarkerKey, String(Date.now()));
        } catch (error) {
            console.error("Unable to save the CASHFLOW navigation state.", error);
        }
    };

    document.addEventListener("click", (event) => {
        const link = event.target.closest("a[href]");
        if (
            !link ||
            event.defaultPrevented ||
            event.button !== 0 ||
            event.metaKey ||
            event.ctrlKey ||
            event.shiftKey ||
            event.altKey ||
            link.target ||
            link.hasAttribute("download")
        ) return;

        const destination = new URL(link.href, window.location.href);
        if (
            destination.origin !== window.location.origin ||
            /\.(csv|xlsx|pdf)$/i.test(destination.pathname) ||
            destination.pathname === "/download-csv" ||
            destination.pathname === "/reports/pdf" ||
            (destination.pathname === window.location.pathname &&
                destination.search === window.location.search &&
                destination.hash === window.location.hash)
        ) return;
        markInAppNavigation();
        showLoader();
    });

    document.addEventListener("submit", (event) => {
        const form = event.target;
        if (
            event.defaultPrevented ||
            !(form instanceof HTMLFormElement) ||
            form.target ||
            form.dataset.noLoader === "true"
        ) return;

        if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
            event.preventDefault();
            return;
        }

        if (form.dataset.submitOnce !== undefined) {
            if (form.dataset.submitted === "true") {
                event.preventDefault();
                return;
            }
            form.dataset.submitted = "true";
            const submitter = event.submitter;
            if (submitter instanceof HTMLButtonElement) submitter.disabled = true;
        }
        markInAppNavigation();
        showLoader();
    });
})();
