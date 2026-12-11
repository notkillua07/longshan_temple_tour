// Temple guide page: LiveTour iframe + chat with the agent API (POST /ask).
(() => {
  "use strict";

  const API = (window.TOUR_CONFIG && window.TOUR_CONFIG.apiBase || "http://localhost:8000").replace(/\/$/, "");
  // panobar=false: LiveTour's strip of thumbnails starts folded, or the robot button would cover it
  const LIVETOUR_PARAMS = "ui=true&hideLTName=true&hideComment=true&panobar=false";
  const MODES = ["cag", "rag", "graphrag"];
  const HOPS_SHOWN = 4;
  const START_SCENE = window.TOUR_CONFIG && window.TOUR_CONFIG.startScene || "";

  const $ = (id) => document.getElementById(id);
  const els = {
    frame: $("tour-frame"), empty: $("tour-empty"), moving: $("tour-moving"), guide: $("guide"),
    scene: $("scene-select"), llm: $("llm-select"), compare: $("compare-toggle"),
    messages: $("messages"), form: $("ask-form"), question: $("question"), send: $("send"),
    suggestions: $("suggestions"), hints: $("hints"), hintRow: $("hint-row"), hintsBack: $("hints-back"), hintsNext: $("hints-next"),
    welcome: $("welcome"), close: $("close-guide"),
    fab: $("fab"), dot: $("fab-dot"), teaser: $("teaser"), settings: $("settings"), settingsBtn: $("settings-btn"),
  };

  let scenes = [];
  let tourUrl = ""; // empty while there is no tour to show
  let panoramas = {}; // scene id -> LiveTour panorama id
  let labels = { nodes: {}, relations: {}, reversed: {} }; // readable names for knowledge-graph paths
  let models = { local: "", gemini: null };
  let defaultLlm = "local";
  let busy = false;
  let hints = { general: [], scenes: {} }; // example questions (hints.json)
  const askedQuestions = new Set();
  const sessionId = (() => {
    const key = "longshan-session";
    let id = sessionStorage.getItem(key);
    if (!id) {
      id = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
      sessionStorage.setItem(key, id);
    }
    return id;
  })();

  // ---------------------------------------------------------------- start-up
  async function init() {
    wireEvents();
    getJSON("/labels").then((l) => { labels = l; }).catch(() => {}); // without it paths show raw ids
    await Promise.all([loadConfig(), loadScenes(), loadHints()]);
    const fromUrl = new URLSearchParams(location.search).get("scene");
    if (fromUrl) {
      setScene(fromUrl);
      openGuide(); // opened from an "Ask the guide" tag inside a panorama
    } else {
      selectScene(START_SCENE); // not in the address: reloading the page shouldn't open the guide
    }
    if (tourUrl) showInTour(els.scene.value);
    else openGuide(); // nothing to look at yet, so start with the guide
    els.teaser.hidden = isOpen();
  }

  async function loadConfig() {
    let cfg;
    try {
      cfg = await getJSON("/config");
    } catch {
      showNoTour(null, `Could not reach the guide API at ${API}. Is the backend running?`);
      return;
    }
    models = cfg.models || models;
    defaultLlm = cfg.default_llm === "gemini" && models.gemini ? "gemini" : "local";
    fillModelMenu();
    await prepareTour(cfg.livetour_url);
  }

  // Only the models this backend really has, by name, with the one in use selected.
  function fillModelMenu() {
    els.llm.replaceChildren();
    for (const key of ["gemini", "local"]) {
      if (!models[key]) continue;
      const opt = el("option", "", key === "local" ? `${modelName(key)} (on this computer)` : modelName(key));
      opt.value = key;
      opt.selected = key === defaultLlm;
      els.llm.append(opt);
    }
  }

  // "Qwen/Qwen2.5-1.5B-Instruct" -> "Qwen2.5 1.5B"; "gemini-3.5-flash-lite" -> "Gemini 3.5 Flash Lite"
  function modelName(key) {
    const name = (models[key] || key).split("/").pop().replace(/-Instruct$/i, "").replace(/-/g, " ");
    return name.replace(/(^|\s)[a-z]/g, (c) => c.toUpperCase());
  }

  async function prepareTour(url) {
    if (new URLSearchParams(location.search).get("tour") === "off") {
      // ?tour=off: skip the 360° tour (tests, screenshots, slow machines)
      showNoTour("Virtual tour turned off (?tour=off).", "Remove ?tour=off from the address to show it.");
      return;
    }
    if (!url) {
      showNoTour();
      return;
    }
    tourUrl = url + (url.includes("?") ? "&" : "?") + LIVETOUR_PARAMS;
    try {
      // which panorama shows which scene (python -m agent.tour_map); only valid for that tour
      const map = await (await fetch("tour_map.json")).json();
      if (url.includes(map.tour)) panoramas = map.panoramas;
    } catch { /* the tour still works, it just can't be moved from here */ }
  }

  function showNoTour(title, text) {
    els.frame.hidden = true;
    els.empty.hidden = false;
    if (title) els.empty.querySelector(".tour-empty-title").textContent = title;
    if (text) els.empty.querySelector(".muted").textContent = text;
  }

  const canMoveTour = (id) => Boolean(tourUrl && panoramas[id]);

  // Open the tour at a scene. LiveTour has no way to switch scenes from outside, so this reloads it.
  function showInTour(id) {
    const url = canMoveTour(id) ? `${tourUrl}&panorama=${encodeURIComponent(panoramas[id].id)}` : tourUrl;
    if (id && canMoveTour(id)) {
      els.moving.textContent = `Opening ${sceneLabel(id)}…`;
      els.moving.hidden = false;
      els.frame.addEventListener("load", () => { els.moving.hidden = true; }, { once: true });
    }
    // replace() instead of .src, so the browser's Back button still leaves the page
    els.frame.contentWindow.location.replace(url);
  }

  async function loadScenes() {
    try {
      scenes = await getJSON("/scenes");
    } catch {
      scenes = [];
      addError(`Could not load the scene list from ${API}/scenes.`);
    }
    if (scenes.length) els.scene.replaceChildren(); // the visitor is always somewhere: no "(choose a scene)"
    for (const s of scenes) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = s.label;
      els.scene.append(opt);
    }
  }

  const knownScene = (id) => scenes.some((s) => s.id === id);

  function selectScene(id) {
    if (!knownScene(id)) id = knownScene(START_SCENE) ? START_SCENE : "";
    if (id) els.scene.value = id; // otherwise the menu keeps its first entry
    renderHints();
  }

  function setScene(id) {
    selectScene(id);
    const url = new URL(location.href);
    if (knownScene(id)) url.searchParams.set("scene", id); else url.searchParams.delete("scene");
    history.replaceState(null, "", url);
  }

  function goTo(id) {
    setScene(id);
    if (canMoveTour(id)) {
      showInTour(id);
      if (isPhone()) closeGuide(); // there the guide covers the tour
    }
  }

  function sceneLabel(id) {
    const s = scenes.find((x) => x.id === id);
    return s ? s.label : id;
  }

  // ---------------------------------------------------------------- events
  function wireEvents() {
    els.form.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = els.question.value.trim();
      if (q) ask(q);
    });
    els.scene.addEventListener("change", () => {
      setScene(els.scene.value);
      if (canMoveTour(els.scene.value)) showInTour(els.scene.value);
    });
    els.compare.addEventListener("change", () => els.guide.classList.toggle("wide", els.compare.checked));
    els.fab.addEventListener("click", () => (isOpen() ? closeGuide() : openGuide(true)));
    els.close.addEventListener("click", closeGuide);
    $("teaser-open").addEventListener("click", () => openGuide(true));
    $("teaser-close").addEventListener("click", () => { els.teaser.hidden = true; });
    els.hintsBack.addEventListener("click", () => scrollHints(-1));
    els.hintsNext.addEventListener("click", () => scrollHints(1));
    els.hintRow.addEventListener("scroll", updateHintArrows, { passive: true });
    scrollWithMouse(els.hintRow);
    new ResizeObserver(updateHintArrows).observe(els.hintRow);
    els.settingsBtn.addEventListener("click", () => {
      els.settings.hidden = !els.settings.hidden;
      els.settingsBtn.setAttribute("aria-expanded", String(!els.settings.hidden));
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && isOpen()) closeGuide();
    });
  }

  // ---------------------------------------------------------------- opening and closing the guide
  const isOpen = () => els.guide.classList.contains("open");
  const isPhone = () => matchMedia("(max-width: 700px)").matches;

  function openGuide(byVisitor = false) {
    setOpen(true);
    els.teaser.hidden = true;
    els.dot.hidden = true;
    // not on a phone: focusing the box would pop up the keyboard over the guide
    if (byVisitor && !isPhone()) els.question.focus({ preventScroll: true });
  }

  function closeGuide() {
    const focusInside = els.guide.contains(document.activeElement);
    setOpen(false);
    if (focusInside) els.fab.focus();
  }

  function setOpen(open) {
    els.guide.classList.toggle("open", open);
    els.fab.setAttribute("aria-expanded", String(open));
    els.fab.setAttribute("aria-label", open ? "Close the AI guide" : "Open the AI guide");
  }

  // ---------------------------------------------------------------- example questions
  async function loadHints() {
    try {
      hints = await (await fetch("hints.json")).json();
    } catch { /* the guide works without them */ }
  }

  // Questions about the place the visitor is at come first, the ones already asked come last.
  function currentHints() {
    const all = [...new Set([...(hints.scenes[els.scene.value] || []), ...hints.general])];
    return [...all.filter((q) => !askedQuestions.has(q)), ...all.filter((q) => askedQuestions.has(q))];
  }

  // Shown as a list in the welcome text, and from the first question on as a row above the input.
  function renderHints() {
    const button = (q) => {
      const b = el("button", "", q);
      b.type = "button";
      b.disabled = busy;
      b.addEventListener("click", () => ask(q));
      return b;
    };
    const questions = currentHints();
    els.suggestions.replaceChildren(...questions.map(button));
    els.hintRow.replaceChildren(...questions.map(button));
    els.hintRow.scrollLeft = 0;
    els.hints.hidden = !els.welcome.hidden || !questions.length;
    updateHintArrows();
  }

  function scrollHints(direction) {
    const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    els.hintRow.scrollBy({ left: direction * els.hintRow.clientWidth * .75, behavior: smooth ? "smooth" : "auto" });
  }

  // Touch screens scroll a row by themselves; with a mouse, let the wheel and dragging do it.
  function scrollWithMouse(row) {
    row.addEventListener("wheel", (e) => {
      if (e.ctrlKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return; // zooming, or already sideways
      row.scrollLeft += e.deltaY * (e.deltaMode === 1 ? 30 : 1); // Firefox may count in lines
      e.preventDefault();
    }, { passive: false });

    let from = null; // where the drag began
    let dragged = false;
    row.addEventListener("pointerdown", (e) => {
      dragged = false;
      const onScrollbar = e.offsetY > row.clientHeight && e.target === row;
      if (e.pointerType === "mouse" && e.button === 0 && !onScrollbar) from = { x: e.clientX, left: row.scrollLeft };
    });
    addEventListener("pointermove", (e) => {
      if (!from) return;
      if (!dragged && Math.abs(e.clientX - from.x) < 6) return; // a click with a slightly moving hand
      dragged = true;
      row.classList.add("dragging");
      row.scrollLeft = from.left - (e.clientX - from.x);
    });
    for (const end of ["pointerup", "pointercancel"]) {
      addEventListener(end, () => {
        from = null;
        row.classList.remove("dragging");
        setTimeout(() => { dragged = false; }); // after the click that follows
      });
    }
    row.addEventListener("click", (e) => { // letting go after a drag must not ask the question
      if (dragged) e.stopPropagation();
    }, { capture: true });
  }

  function updateHintArrows() {
    const { scrollLeft, clientWidth, scrollWidth } = els.hintRow;
    els.hintsBack.hidden = scrollLeft < 4;
    els.hintsNext.hidden = scrollLeft + clientWidth > scrollWidth - 4;
  }

  // ---------------------------------------------------------------- asking
  async function ask(question) {
    if (busy) return;
    els.question.value = "";
    els.welcome.hidden = true;
    askedQuestions.add(question);
    const asked = addUser(question);
    const scene = els.scene.value || null;
    const llm = els.llm.value || null;
    setBusy(true);
    if (els.compare.checked) {
      const grid = el("div", "compare");
      push(grid);
      await Promise.all(MODES.map((mode) => askInto(grid, { question, scene, mode, llm }, mode)));
    } else {
      await askInto(els.messages, { question, scene, mode: "auto", session_id: sessionId, llm });
    }
    setBusy(false);
    asked.scrollIntoView({ block: "start" }); // start reading at the question, not at the end of the path
    if (!isOpen()) els.dot.hidden = false; // an answer is waiting behind the robot button
    else if (!isPhone()) els.question.focus({ preventScroll: true });
  }

  // Put a waiting card into `parent` and replace it with the answer (or error) when it arrives.
  async function askInto(parent, body, title) {
    const waiting = waitingCard(body.llm || defaultLlm, title);
    parent.append(waiting.card);
    els.messages.scrollTop = els.messages.scrollHeight;
    let card;
    try {
      card = answerCard(await postAsk(body), title ? "msg" : "msg bot");
    } catch (err) {
      card = el("div", "msg bot error");
      card.append(el("p", "", err.message));
    }
    waiting.stop();
    if (title) card.prepend(el("h3", "", title));
    waiting.card.replaceWith(card);
  }

  // Say what is going on when an answer takes long: after a while, why that usually is.
  function waitingCard(llm, title) {
    const card = el("div", "msg bot pending");
    if (title) card.append(el("h3", "", title));
    const clock = el("span", "clock");
    clock.setAttribute("aria-hidden", "true"); // don't have every second read out
    const first = el("p");
    const dots = el("span", "dots");
    dots.setAttribute("aria-hidden", "true");
    dots.append(el("i"), el("i"), el("i"));
    first.append(dots, "Looking that up… ", clock);
    const why = el("p", "why");
    card.append(first, why);
    const reasons = llm === "gemini"
      ? [[6, "Gemini is taking longer than usual."],
         [15, "Gemini's free plan allows about 5 questions a minute, so this one is probably waiting its turn. The answer comes by itself, usually within a minute."]]
      : [[6, "The model runs on this computer, which takes a little longer."],
         [15, "If this is the first question, the model is still being loaded. That can take a minute."]];
    const t0 = Date.now();
    const timer = setInterval(() => {
      const s = Math.round((Date.now() - t0) / 1000);
      if (s >= 3) clock.textContent = `${s} s`;
      const reason = reasons.filter(([after]) => s >= after).pop();
      if (reason && why.textContent !== reason[1]) {
        why.textContent = reason[1];
        card.scrollIntoView({ block: "nearest" });
      }
    }, 500);
    return { card, stop: () => clearInterval(timer) };
  }

  async function postAsk(body) {
    let res;
    try {
      res = await fetch(API + "/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch { // the browser only says "Failed to fetch"
      throw new Error("The guide can't be reached right now. Please try again in a moment.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = typeof data.detail === "string" ? data.detail : `The guide API returned ${res.status}.`;
      throw new Error(detail);
    }
    return data;
  }

  async function getJSON(path) {
    const res = await fetch(API + path);
    if (!res.ok) throw new Error(`${path} returned ${res.status}`);
    return res.json();
  }

  function setBusy(on) {
    busy = on;
    els.send.disabled = on;
    renderHints();
  }

  // ---------------------------------------------------------------- rendering
  function addUser(text) {
    const div = el("div", "msg user");
    div.textContent = text;
    push(div);
    return div;
  }

  function addError(text) {
    const div = el("div", "msg bot error");
    div.textContent = text;
    push(div);
  }

  function answerCard(r, cls) {
    const card = el("div", cls);
    card.append(renderText(stripSources(r.answer)));

    const meta = el("div", "meta");
    meta.append(el("span", `badge ${r.engine}`, r.engine));
    if (r.llm && r.llm !== "none") meta.append(el("span", "chip", modelName(r.llm)));
    for (const s of r.sources || []) meta.append(el("span", "chip", `[${s}]`));
    if (typeof r.latency_ms === "number") meta.append(el("span", "latency", `${(r.latency_ms / 1000).toFixed(1)} s`));
    card.append(meta);

    if (r.hops && r.hops.length) card.append(pathView(r.hops));

    if (r.scenes && r.scenes.length) {
      const links = el("div", "scene-links");
      for (const id of r.scenes) {
        // only promise to go there if the tour can really be moved
        const b = el("button", "scene-btn", `${canMoveTour(id) ? "Go to" : "I'm at"}: ${sceneLabel(id)}`);
        b.type = "button";
        b.addEventListener("click", () => goTo(id));
        links.append(b);
      }
      card.append(links);
    }
    return card;
  }

  // The knowledge-graph path in words: [Ma Ye] is the horse (mount) of [Wenchang Dijun]
  function pathView(hops) {
    const det = el("details", "hops");
    det.open = true;
    det.append(el("summary", "", "Path through the knowledge graph"));
    const list = el("ol");
    // leave out a step that is repeated inside a longer one
    hops = hops.filter((h) => !hops.some((other) => other !== h && other.includes(h)));
    hops.forEach((hop, i) => {
      const li = el("li");
      li.title = hop; // the exact ids, for those who want to check
      li.hidden = i >= HOPS_SHOWN;
      hop.split(" ").forEach((tok, j) => {
        if (j) li.append(" ");
        const forward = tok.match(/^-(\w+)->$/);
        const backward = tok.match(/^<-(\w+)-$/);
        if (forward) li.append(el("span", "rel", labels.relations[forward[1]] || tok));
        else if (backward) li.append(el("span", "rel", labels.reversed[backward[1]] || tok));
        else li.append(el("span", "node", labels.nodes[tok] || tok));
      });
      list.append(li);
    });
    det.append(list);
    if (hops.length > HOPS_SHOWN) {
      const more = el("button", "more", `Show ${hops.length - HOPS_SHOWN} more`);
      more.type = "button";
      more.addEventListener("click", () => {
        for (const li of list.children) li.hidden = false;
        more.remove();
      });
      det.append(more);
    }
    return det;
  }

  function stripSources(text) {
    return (text || "").replace(/\n*\s*Sources:\s*(\[[A-Z0-9]+\](,\s*)?)+\s*$/, "").trim();
  }

  // Plain text with paragraphs and "- " bullet lists; everything is escaped by textContent.
  function renderText(text) {
    const frag = document.createDocumentFragment();
    let list = null;
    for (const raw of text.split("\n")) {
      const line = raw.trim();
      if (!line) { list = null; continue; }
      const m = line.match(/^[-*•]\s+(.*)$/) || line.match(/^\d+\.\s+(.*)$/);
      if (m) {
        if (!list) { list = el("ul"); frag.append(list); }
        list.append(el("li", "", m[1].replace(/\*\*/g, "")));
      } else {
        list = null;
        frag.append(el("p", "", line.replace(/\*\*/g, "")));
      }
    }
    return frag;
  }

  function el(tag, cls = "", text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  function push(node) {
    els.messages.append(node);
    els.messages.scrollTop = els.messages.scrollHeight;
  }

  init();
})();
