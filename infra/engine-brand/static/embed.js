/* Chat inside the Agora web app. Linked by the edge proxy into the chat engine's pages (edge/chat-engine.conf, part 6)
 * when AGORA_CHAT_EMBED=1; never part of the engine. It does nothing in a normal tab: only when the page runs in a frame
 * does it talk to the page around it, and only to the one origin the edge names in data-app (the browser checks that
 * origin on every message, both ways; frame-ancestors keeps every other site out).
 *   out: state (loading | signin | signin-needed | page | ready, with the member's own chat id), at (the open conversation's
 *        address), open (the member clicked a link to an Agora page)
 *   in:  hello (theme, tidy), theme, go (another conversation), switch (sign the other account out of chat)
 * No message text, name, key or cookie is ever sent. Counterpart: web/src/lib/chatFrame.ts. */
(function () {
  "use strict";
  var me = document.currentScript;
  var app = me && me.getAttribute("data-app");
  if (!app || window.self === window.top || window.parent !== window.top || window.__agoraEmbed) return;
  window.__agoraEmbed = true;
  var root = document.documentElement;
  var TRY = "agora.embed.signin"; // one automatic sign-in per minute, so a refusal can never loop
  var NEXT = "agora.embed.next"; // the conversation to come back to after a sign-in
  var PLACE = /^#(narrow\/[^\s"'<>\\]{1,900}|inbox|recent|feed)$/;
  var scheme = null;
  root.classList.add("agora-embedded");

  function say(msg) {
    msg.source = "agora-chat";
    window.parent.postMessage(msg, app);
  }
  function store(key, value) {
    try {
      if (value === undefined) return sessionStorage.getItem(key);
      if (value === null) sessionStorage.removeItem(key);
      else sessionStorage.setItem(key, value);
    } catch (e) { /* storage blocked */ }
    return null;
  }
  function place() {
    return PLACE.test(location.hash) ? location.hash : "";
  }

  // The engine marks its theme on <html> (dark-theme, color-scheme-automatic, or neither = light). Inside Agora the
  // page follows Agora's theme; the member's own chat setting is not changed and still applies in a full tab.
  function paint() {
    if (!scheme) return;
    if (root.classList.contains("color-scheme-automatic")) root.classList.remove("color-scheme-automatic");
    if (root.classList.contains("dark-theme") !== (scheme === "dark")) root.classList.toggle("dark-theme", scheme === "dark");
  }
  new MutationObserver(paint).observe(root, { attributes: true, attributeFilter: ["class"] });

  // Agora shows its own conversation list next to the frame, so the engine's side lists start folded. This is the
  // engine's own folded state: its buttons open them again, and nothing is saved until the member does that.
  var tidy = false;
  function fold() {
    if (tidy && ready) document.body.classList.add("hide-left-sidebar", "hide-right-sidebar");
  }

  var ready = false;
  window.addEventListener("message", function (e) {
    if (e.source !== window.parent || e.origin !== app || !e.data || e.data.source !== "agora") return;
    var d = e.data;
    if (d.type === "hello" || d.type === "theme") {
      if (d.scheme === "dark" || d.scheme === "light") scheme = d.scheme;
      paint();
      if (d.type === "hello") { tidy = d.tidy === true; fold(); }
    } else if (d.type === "go" && ready && typeof d.place === "string" && PLACE.test(d.place)) {
      if (d.place !== location.hash) location.replace(d.place);
    } else if (d.type === "switch") {
      var form = document.getElementById("logout_form");
      if (!form) return;
      store(TRY, null);
      store(NEXT, place());
      form.submit();
    }
  });
  say({ type: "state", state: "loading" });

  function signIn() {
    var form = document.querySelector("form.social_login_form");
    var last = Number(store(TRY)) || 0;
    if (!form || Date.now() - last < 60000) return say({ type: "state", state: "signin-needed" });
    store(TRY, String(Date.now()));
    var next = form.querySelector("input[name='next']");
    var back = place() || store(NEXT) || "";
    store(NEXT, null);
    if (next && PLACE.test(back)) next.value = "/" + back;
    say({ type: "state", state: "signin" });
    form.submit();
  }

  var told = null;
  function where() {
    var at = place();
    if (!at || at === told) return;
    told = at;
    say({ type: "at", place: at });
  }
  function appReady() {
    // Who is signed in to chat here? The page around the frame compares it with the Agora member.
    fetch("/json/users/me", { credentials: "same-origin" }).then(function (r) {
      return r.ok ? r.json() : null;
    }).catch(function () { return null; }).then(function (u) {
      ready = true;
      store(TRY, null);
      say({ type: "state", state: "ready", user: u && u.user_id ? String(u.user_id) : null });
      fold();
      where();
      // The engine moves between conversations with history.pushState, which fires no event.
      setInterval(where, 700);
    });
  }
  function start() {
    paint();
    if (document.querySelector("[data-page-id='login-page']")) return signIn();
    var boot = document.getElementById("app-loading");
    if (!boot) return say({ type: "state", state: "page" }); // terms on a first visit, an error page: the member reads it
    // The engine takes its loading screen away once the app is drawn.
    var t = setInterval(function () {
      if (boot.isConnected && !boot.classList.contains("loaded") && getComputedStyle(boot).display !== "none") return;
      clearInterval(t);
      appReady();
    }, 100);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();

  // A link to an Agora page opens in Agora itself, not in a new tab (a new tab would ask for sign-in again).
  document.addEventListener("click", function (e) {
    if (!e.isTrusted || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!a || a.origin !== app) return;
    e.preventDefault();
    e.stopPropagation();
    say({ type: "open", path: a.pathname + a.search + a.hash });
  }, true);
})();
