(() => {
  "use strict";

  const form = document.getElementById("subscribe-form");
  if (!form) return;
  const input = form.elements.email;
  const button = document.getElementById("subscribe-btn");
  const msg = document.getElementById("subscribe-msg");
  // Same rule as the browser's type="email" check; the server does the real validation.
  const looksLikeEmail = (s) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(s);

  function say(text, kind) {
    msg.textContent = text;
    msg.className = `subscribe-msg ${kind || ""}`;
  }

  // Brevo sends people back here after they click the confirmation link.
  const params = new URLSearchParams(location.search);
  if (params.get("subscribed") === "1") {
    say("You're in. Subscription confirmed, see you at the next explainer.", "ok");
    params.delete("subscribed");
    const q = params.toString();
    history.replaceState(history.state, "", location.pathname + (q ? `?${q}` : "") + location.hash);
  }

  input.addEventListener("input", () => form.classList.remove("invalid"));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = input.value.trim();
    if (!looksLikeEmail(email)) {
      form.classList.add("invalid");
      say("Please enter a valid email address.", "error");
      input.focus();
      return;
    }

    button.disabled = true;
    button.textContent = "Sending…";
    say("");
    try {
      const res = await fetch("/api/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, website: form.elements.website.value }),
      });
      const body = await res.json().catch(() => ({}));
      if (res.ok) {
        say(body.message || "Check your inbox to confirm.", "ok");
        if (body.status === "confirm") form.reset();
      } else {
        if (body.status === "invalid") form.classList.add("invalid");
        say(body.message || "Something went wrong, try again later.", "error");
      }
    } catch {
      say("Something went wrong, try again later.", "error");
    } finally {
      button.disabled = false;
      button.textContent = "Subscribe";
    }
  });
})();
