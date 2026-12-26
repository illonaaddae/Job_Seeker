"""The login screen.

Served by the API itself for any unauthenticated page request, so there is no
route in the dashboard that can be reached without signing in. It is a single
self contained document with no build step and no external requests, and it
follows the same palette as the dashboard in both light and dark.
"""

from __future__ import annotations

LOGIN_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="color-scheme" content="light dark" />
<meta name="robots" content="noindex, nofollow" />
<title>Sign in · JobSeeker</title>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 36 36'><rect width='36' height='36' rx='11' fill='%234a2140'/><path d='M10 23.5 15 18.5l3.500 2.5 5-7M19.5 13.5h5v5' stroke='%23f6b196' stroke-width='2.4' fill='none' stroke-linecap='round' stroke-linejoin='round'/></svg>" />
<style>
  /* The dashboard's own face and tokens, so signing in and using the app feel
     like one product. See DESIGN.md. */
  @font-face {
    font-family: "Figtree"; src: url("/fonts/Figtree.woff2") format("woff2");
    font-weight: 300 900; font-display: swap;
  }
  :root {
    color-scheme: light;
    --bg: #f6f4f5; --card: #ffffff; --tint: #f5eef2; --line: #e6e1e4; --field: #8b8087;
    --ink: #1b1518; --soft: #645a60; --brand: #4a2140; --brand-2: #623055; --on: #ffffff;
    --deep: #4a2140; --spark: #f6b196; --bad: #b42318;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      color-scheme: dark;
      --bg: #141113; --card: #1f1a1d; --tint: #2c2429; --line: #373034;
      --ink: #f5eff2; --soft: #b8abb2; --brand: #f4b196; --brand-2: #ffc6b0; --on: #24131f;
      --deep: #3a1c33; --bad: #ff9a8f;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100dvh; display: grid; place-items: center; padding: 16px;
    background: var(--bg); color: var(--ink);
    font: 16px/1.5 "Figtree", system-ui, sans-serif;
  }
  main {
    width: 100%; max-width: 420px; padding: 28px;
    background: var(--card); border: 1px solid var(--line); border-radius: 20px;
  }
  .brand { display: flex; align-items: center; gap: 10px; margin: 0 0 28px; font-weight: 700; font-size: 18px; }
  svg.logo { flex: none; }
  h1 { font-size: 28px; font-weight: 700; line-height: 1.15; letter-spacing: -0.02em; margin: 0 0 8px; }
  .lede { margin: 0 0 24px; color: var(--soft); }
  label { display: block; font-weight: 600; margin-bottom: 6px; }
  .field { position: relative; }
  .reveal {
    position: absolute; right: 2px; top: 2px; width: 44px; height: 44px; padding: 0;
    display: grid; place-items: center; background: none; border: 0; border-radius: 10px;
    color: var(--soft); cursor: pointer;
  }
  .reveal:hover { color: var(--ink); background: var(--tint); }
  input {
    width: 100%; height: 48px; padding: 0 50px 0 14px; font: inherit; color: var(--ink);
    background: var(--card); border: 1px solid var(--field); border-radius: 12px;
  }
  :focus-visible { outline: 3px solid var(--brand); outline-offset: 2px; }
  input:focus-visible { border-color: var(--brand); outline: 2px solid var(--brand); outline-offset: -2px; }
  input:autofill { -webkit-text-fill-color: var(--ink); box-shadow: inset 0 0 0 100px var(--tint); }
  button[type="submit"] {
    width: 100%; min-height: 48px; margin-top: 16px; border: 0; border-radius: 12px;
    background: var(--brand); color: var(--on); font: 600 16px/1 "Figtree", system-ui, sans-serif;
    cursor: pointer; transition: background-color .15s;
  }
  button[type="submit"]:hover:not(:disabled) { background: var(--brand-2); }
  button[type="submit"]:disabled { background: var(--tint); color: var(--soft); cursor: not-allowed; }
  .error { display: none; margin-top: 16px; color: var(--bad); font-weight: 600; }
  .error.show { display: block; }
  .foot { margin: 24px 0 0; padding-top: 18px; border-top: 1px solid var(--line);
          font-size: 14px; color: var(--soft); }
  @media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>
</head>
<body>
<main>
  <p class="brand">
    <svg class="logo" width="36" height="36" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <rect width="36" height="36" rx="11" fill="var(--deep)" />
      <path d="M10 23.5 15 18.5l3.500 2.5 5-7M19.5 13.5h5v5" stroke="var(--spark)" stroke-width="1.8"
            stroke-linecap="round" stroke-linejoin="round" />
    </svg>
    JobSeeker
  </p>

  <h1>Sign in</h1>
  <p class="lede">
    JobSeeker applies for jobs and sends email as you, so it is locked.
  </p>

  <form id="form" autocomplete="on">
    <label for="password">Password</label>
    <div class="field">
      <input id="password" name="password" type="password" autocomplete="current-password"
             autofocus required />
      <button type="button" class="reveal" id="reveal" aria-label="Show password"
              aria-pressed="false">
        <svg id="eye" width="17" height="17" viewBox="0 0 24 24" fill="none"
             stroke="currentColor" stroke-width="1.6" stroke-linecap="round"
             stroke-linejoin="round" aria-hidden="true">
          <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
          <circle cx="12" cy="12" r="3.2" />
        </svg>
      </button>
    </div>
    <button id="submit" type="submit">Sign in</button>
  </form>

  <div class="error" id="error" role="alert"></div>

  <p class="foot">
    Forgotten it? Reset it from the machine with <code>./run set-password</code>.
    There is no reset by email, by design. Once you are in, you can change it
    under Settings.
  </p>
</main>

<script>
  const reveal = document.getElementById("reveal");
  const eye = document.getElementById("eye");
  const EYE_OPEN =
    '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />' +
    '<circle cx="12" cy="12" r="3.2" />';
  const EYE_OFF =
    '<path d="M9.9 5.8A9.5 9.5 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-3.2 3.9M6.3 7.9A17 17 0 0 0 2.5 12S6 18.5 12 18.5c1 0 1.9-.2 2.7-.5" />' +
    '<path d="M10 10a3.2 3.2 0 0 0 4.2 4.4M3.5 3.5l17 17" />';

  const form = document.getElementById("form");
  const input = document.getElementById("password");
  const button = document.getElementById("submit");
  const error = document.getElementById("error");

  function fail(message) {
    error.textContent = message;
    error.classList.add("show");
    button.disabled = false;
    button.textContent = "Sign in";
    input.select();
  }

  let revealTimer = null;
  reveal.addEventListener("click", () => {
    const showing = input.type === "text";
    input.type = showing ? "password" : "text";
    eye.innerHTML = showing ? EYE_OPEN : EYE_OFF;
    reveal.setAttribute("aria-pressed", String(!showing));
    reveal.setAttribute("aria-label", showing ? "Show password" : "Hide password");
    // Never leave a password on screen indefinitely.
    window.clearTimeout(revealTimer);
    if (!showing) {
      revealTimer = window.setTimeout(() => {
        input.type = "password";
        eye.innerHTML = EYE_OPEN;
        reveal.setAttribute("aria-pressed", "false");
        reveal.setAttribute("aria-label", "Show password");
      }, 15000);
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.classList.remove("show");
    button.disabled = true;
    button.textContent = "Checking";

    try {
      const response = await fetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: input.value }),
      });
      const payload = await response.json().catch(() => ({}));
      if (response.ok) {
        window.location.replace("/");
        return;
      }
      fail(payload.error || "That did not work.");
    } catch (problem) {
      fail("Could not reach the server. Is it still running?");
    }
  });
</script>
</body>
</html>
"""
