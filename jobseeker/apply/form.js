/* Reads an application form the way a person does: what is on screen, what it
   is called, and whether it must be answered. Each control is tagged with a
   data-js-ref so the filler can find it again. Changes nothing else. */
() => {
  const NOISE = /^(attach|upload( a)?( file| resume\/cv| resume| cv)?|choose file|browse|enter manually|dropbox|google drive|or|or drag and drop.*|drop .* here.*|accepted file types.*|select( an option)?\.*|(pdf|docx?).*|file types?.*|max.*|no file chosen|attach resume\/cv|analyzing resume.*|success!?|couldn't auto-read resume\.?)$/i;
  const squash = (s) => (s || "").replace(/\s+/g, " ").trim();

  const textOf = (node) => {
    if (!node) return "";
    const copy = node.cloneNode(true);
    copy.querySelectorAll(
      "select,input,textarea,button,script,style,svg,ul,[role=listbox],[aria-live],.dropdown-container"
    ).forEach((n) => n.remove());
    return squash(copy.textContent);
  };
  const lines = (node) => (node.innerText || "").split("\n").map(squash).filter(Boolean);
  const shown = (el) => {
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return box.width > 0 && box.height > 0 && style.visibility !== "hidden" && style.display !== "none";
  };
  const byIds = (ids) => squash((ids || "").split(/\s+/).map((id) => textOf(document.getElementById(id))).join(" "));
  const ownLabel = (el) =>
    byIds(el.getAttribute("aria-labelledby")) ||
    squash([...(el.labels || [])].map(textOf).join(" ")) ||
    squash(el.getAttribute("aria-label"));

  /* The nearest text above a control that is not one of its own choices. */
  const questionAbove = (start, ignore, max = 7) => {
    // Choices drawn side by side read as one run of text, "YesNo".
    const skip = new Set([...ignore.map(squash), ignore.join(""), ignore.join(" ")]);
    let node = start;
    for (let i = 0; i < max && node && node !== document.body; i += 1, node = node.parentElement) {
      if (node.matches && node.matches("form,main")) break;
      const found = [];
      for (const line of lines(node)) {
        if (skip.has(line)) break;
        if (!NOISE.test(line)) found.push(line);
      }
      if (found.length) return found.join(" ").slice(0, 600);
    }
    return "";
  };
  /* A star or "required" style beside this question, and only this one: the
     search stops as soon as it would take in somebody else's control. */
  const marked = (label, el, group = [el]) => {
    if (/[*✱]/.test(label)) return true;
    for (let node = el; node && !node.matches("form,main,body"); node = node.parentElement) {
      const others = [...node.querySelectorAll("input:not([type=hidden]),textarea,select")]
        .some((x) => !group.includes(x) && !group.some((g) => g.contains(x)));
      if (others) return false;
      if (node.querySelector("label[class*=required], legend[class*=required], .required")) return true;
    }
    return false;
  };

  /* "I agree" and "the above is correct" say nothing without the statement they stand under. */
  const VAGUE = new Set(("please i we you yes no ok okay do have has am and or the to a an of all it this that these those above below " +
    "following read understood understand agree agreed accept accepted confirm confirmed certify consent acknowledge acknowledged " +
    "declare statement statements terms true checked on").split(" "));
  const vague = (s) => /\b(above|below|following)\b/i.test(s) || s.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).every((word) => VAGUE.has(word));

  let next = 0;
  const tag = (el) => {
    if (!el.dataset.jsRef) el.dataset.jsRef = `f${next}`;
    next += 1;
    return el.dataset.jsRef;
  };

  document.querySelectorAll("[data-js-ref]").forEach((el) => delete el.dataset.jsRef);
  const fields = [];
  const done = new Set();

  for (const el of document.querySelectorAll("input,textarea,select")) {
    if (done.has(el) || el.disabled) continue;
    const type = el.tagName === "INPUT" ? (el.type || "text") : el.tagName.toLowerCase();
    if (["hidden", "submit", "button", "reset", "image", "search", "password"].includes(type)) continue;
    if (/captcha/i.test(`${el.name} ${el.id}`)) continue;
    if (el.closest("[aria-hidden=true]")) continue;
    const required = el.required || el.getAttribute("aria-required") === "true";

    if (type === "file") {
      const group = el.closest("[role=group][aria-labelledby]");
      const label = (group && byIds(group.getAttribute("aria-labelledby"))) || questionAbove(el.parentElement, []);
      if (/autofill/i.test(label) && !required) continue;   // a shortcut, not a question
      fields.push({ ref: tag(el), kind: "file", label, required: required || marked(label, el),
        options: [], name: el.name || el.id || "", accept: el.accept || "" });
      continue;
    }

    if (type === "checkbox" && !shown(el)) {
      /* Yes and No drawn as buttons over a hidden checkbox. */
      const box = el.parentElement;
      const buttons = box ? [...box.querySelectorAll("button")].filter(shown) : [];
      if (buttons.length >= 2) {
        const options = buttons.map((b) => squash(b.innerText));
        const label = questionAbove(box.parentElement, options);
        fields.push({ ref: tag(box), kind: "buttons", label, options, name: el.name,
          required: required || marked(label, box), accept: "" });
        continue;
      }
    }

    if (type === "radio" || type === "checkbox") {
      const scope = el.form || document;
      const group = el.name
        ? [...scope.querySelectorAll(`input[type=${type}]`)].filter((x) => x.name === el.name)
        : [el];
      group.forEach((x) => done.add(x));
      const visible = group.filter((x) => shown(x) || [...(x.labels || [])].some(shown));
      if (!visible.length) continue;
      const options = visible.map((x) => ownLabel(x) || squash(x.value));
      let shared = visible[0].parentElement;
      while (shared && !visible.every((x) => shared.contains(x))) shared = shared.parentElement;
      const single = type === "checkbox" && visible.length === 1;
      let label = single ? options[0] : questionAbove(shared, options);
      if (single && (!label || vague(label))) label = squash(`${questionAbove(shared, options)} ${label}`);
      visible.forEach((x) => tag(x));
      fields.push({ ref: visible.map((x) => x.dataset.jsRef).join(","),
        kind: single ? "checkbox" : type === "radio" ? "radio" : "checkboxes",
        label, options, name: el.name || "", accept: "",
        required: visible.some((x) => x.required || x.getAttribute("aria-required") === "true") || marked(label, shared, group) });
      continue;
    }

    if (!shown(el)) continue;       // includes the traps set for robots that fill everything
    const label = ownLabel(el) || questionAbove(el.parentElement, el.tagName === "SELECT"
      ? [...el.options].map((o) => o.text) : []);
    const base = { ref: tag(el), label, name: el.name || el.id || "", accept: "",
      required: required || marked(label, el), options: [] };
    if (type === "select") {
      base.kind = "select";
      base.options = [...el.options].filter((o) => o.value !== "" && !o.disabled).map((o) => squash(o.text));
    } else if (el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete") === "list"
      || el.id === "location-input") {
      base.kind = "combobox";
    } else {
      base.kind = ["email", "tel", "url", "number", "date", "textarea"].includes(type) ? type : "text";
    }
    fields.push(base);
  }
  return fields;
}
