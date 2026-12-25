"use strict";
(function () {
  const data = JSON.parse(document.getElementById("data").textContent);
  const $ = (id) => document.getElementById(id);
  const storeKey = "ratingtest:" + data.kit_id + ":" + data.rater;
  const items = data.items;
  let state = { agreed: null, pos: 0, answers: {} };

  let canSave = true;
  try {
    const old = window.localStorage.getItem(storeKey);
    if (old) state = Object.assign(state, JSON.parse(old));
    window.localStorage.setItem(storeKey, JSON.stringify(state));
  } catch (e) {
    canSave = false;
  }
  function save() {
    if (!canSave) return;
    try {
      window.localStorage.setItem(storeKey, JSON.stringify(state));
    } catch (e) {
      canSave = false;
      $("nosave").hidden = false;
    }
  }

  function answer(id) {
    if (!state.answers[id]) state.answers[id] = { rating: null, known: false, reason: "" };
    return state.answers[id];
  }
  const answered = () => items.filter((i) => (state.answers[i.id] || {}).rating != null).length;

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  function list(parent, title, values, cls) {
    if (!values || !values.length) return;
    parent.appendChild(el("h3", title));
    const ul = el("ul", "", cls);
    for (const v of values) ul.appendChild(el("li", v));
    parent.appendChild(ul);
  }
  function drawCard(p) {
    const card = $("card");
    card.textContent = "";
    const name = el("h2", p.name);
    name.id = "name";
    name.tabIndex = -1;
    name.dir = "auto";
    card.appendChild(name);
    const sub = [p.career_stage, p.affiliation].filter(Boolean).join(", ");
    if (sub) card.appendChild(el("p", sub, "sub"));
    if (p.bio) {
      const bio = el("p", p.bio);
      bio.dir = "auto";
      card.appendChild(bio);
    }
    list(card, "Fields", p.fields, "tags");
    list(card, "Topics", p.topics, "tags");
    list(card, "Methods", p.methods, "tags");
    list(card, "Open questions", p.open_questions);
    list(card, "Recent work", (p.works || []).map((w) => (w.year ? w.title + " (" + w.year + ")" : w.title)));
  }

  function screen(name) {
    for (const id of ["intro", "rate", "done"]) $(id).hidden = id !== name;
  }
  function show(moveFocus) {
    const item = items[state.pos];
    const a = state.answers[item.id] || { rating: null, known: false, reason: "" };
    screen("rate");
    drawCard(item.person);
    for (const r of document.querySelectorAll("input[name=rating]")) r.checked = a.rating === Number(r.value);
    $("known").checked = a.known;
    $("reason").value = a.reason;
    $("back").disabled = state.pos === 0;
    $("next").textContent = state.pos === items.length - 1 ? "Finish" : "Next";
    progress();
    if (moveFocus) {
      window.scrollTo(0, 0);
      $("name").focus({ preventScroll: true });
    }
  }
  function progress() {
    $("count").textContent = "Person " + (state.pos + 1) + " of " + items.length + " \u00b7 " + answered() + " answered";
    $("bar").value = answered() / items.length;
  }
  function go(pos) {
    state.pos = Math.max(0, Math.min(items.length - 1, pos));
    save();
    show(true);
  }

  function results() {
    return {
      schema: 1,
      kit_id: data.kit_id,
      rater: data.rater,
      consent: { agreed: true, on: state.agreed, version: data.consent_version },
      exported_on: new Date().toISOString().slice(0, 10),
      complete: answered() === items.length,
      ratings: items.map((i, n) => Object.assign({ item_id: i.id, position: n + 1 }, state.answers[i.id] || { rating: null, known: false, reason: "" })),
    };
  }
  function done() {
    screen("done");
    const left = items.length - answered();
    $("summary").textContent = left === 0 ? "All " + items.length + " answered. Thank you." : answered() + " of " + items.length + " answered. You can go back and finish the rest.";
    $("raw").value = JSON.stringify(results());
    window.scrollTo(0, 0);
    $("donetitle").focus({ preventScroll: true });
  }
  function next() {
    if (state.pos === items.length - 1) done();
    else go(state.pos + 1);
  }
  function setRating(value) {
    answer(items[state.pos].id).rating = value;
    for (const r of document.querySelectorAll("input[name=rating]")) r.checked = value === Number(r.value);
    save();
    progress();
  }

  $("agree").addEventListener("change", (e) => { $("start").disabled = !e.target.checked; });
  $("start").addEventListener("click", () => {
    state.agreed = new Date().toISOString().slice(0, 10);
    save();
    go(0);
  });
  $("scale").addEventListener("change", (e) => setRating(Number(e.target.value)));
  $("known").addEventListener("change", (e) => { answer(items[state.pos].id).known = e.target.checked; save(); });
  $("reason").addEventListener("input", (e) => { answer(items[state.pos].id).reason = e.target.value; save(); });
  $("next").addEventListener("click", next);
  $("back").addEventListener("click", () => go(state.pos - 1));
  $("finish").addEventListener("click", done);
  $("resume").addEventListener("click", () => show(true));
  $("download").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(results(), null, 1)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "rating-" + data.rater + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  $("copy").addEventListener("click", () => {
    const raw = $("raw");
    const byHand = () => {
      raw.focus();
      raw.select();
      $("copied").textContent = document.execCommand("copy") ? "Copied." : "Selected. Copy it with your device's copy command.";
    };
    if (navigator.clipboard) navigator.clipboard.writeText(raw.value).then(() => { $("copied").textContent = "Copied."; }, byHand);
    else byHand();
  });

  document.addEventListener("keydown", (e) => {
    if ($("rate").hidden || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t.tagName === "TEXTAREA") return;
    if (/^[0-5]$/.test(e.key)) {
      setRating(Number(e.key));
    } else if (e.key === "k" || e.key === "K") {
      $("known").checked = !$("known").checked;
      answer(items[state.pos].id).known = $("known").checked;
      save();
    } else if (e.key === "b" || e.key === "B") {
      go(state.pos - 1);
    } else if (e.key === "Enter" && t.tagName !== "BUTTON") {
      next();
    } else {
      return;
    }
    e.preventDefault();
  });

  $("blocked").hidden = true;
  $("nosave").hidden = canSave;
  if (state.agreed) show(false);
  else screen("intro");
})();
