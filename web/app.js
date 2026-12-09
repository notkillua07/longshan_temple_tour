// Temple guide page: LiveTour iframe + chat with the agent API (POST /ask).
(() => {
  "use strict";

  const API = (window.TOUR_CONFIG && window.TOUR_CONFIG.apiBase || "http://localhost:8000").replace(/\/$/, "");
  const LIVETOUR_PARAMS = "ui=true&hideLTName=true&hideComment=true";
  const MODES = ["cag", "rag", "graphrag"];
  const SUGGESTIONS = [
    "When was the temple founded?",
    "Where is Yue Lao?",
    "Who is this goddess?",
    "I have exams next week, where should I pray?",
    "What are the opening hours?",
    "Who attends the goddess of childbirth, and who else in that hall protects women in childbirth?",
  ];

  const $ = (id) => document.getElementById(id);
  const els = {
    frame: $("tour-frame"), empty: $("tour-empty"), guide: $("guide"),
    scene: $("scene-select"), llm: $("llm-select"), compare: $("compare-toggle"),
    messages: $("messages"), form: $("ask-form"), question: $("question"), send: $("send"),
    suggestions: $("suggestions"), open: $("open-guide"), close: $("close-guide"),
  };

  let scenes = [];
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
    renderSuggestions();
    await Promise.all([loadTour(), loadScenes()]);
    const fromUrl = new URLSearchParams(location.search).get("scene");
    if (fromUrl) {
      setScene(fromUrl);
      openGuide(); // opened from an "Ask the guide" tag inside a panorama
    }
  }

  async function loadTour() {
    if (new URLSearchParams(location.search).get("tour") === "off") {
      // ?tour=off: skip the 360° tour (tests, screenshots, slow machines)
      els.frame.hidden = true;
      els.empty.hidden = false;
      els.empty.querySelector(".tour-empty-title").textContent = "Virtual tour turned off (?tour=off).";
      els.empty.querySelector(".muted").textContent = "Remove ?tour=off from the address to show it.";
      return;
    }
    try {
      const cfg = await getJSON("/config");
      if (!cfg.livetour_url) throw new Error("no LIVETOUR_URL");
      const sep = cfg.livetour_url.includes("?") ? "&" : "?";
      els.frame.src = cfg.livetour_url + sep + LIVETOUR_PARAMS;
    } catch (err) {
      els.frame.hidden = true;
      els.empty.hidden = false;
      if (!(err.message || "").includes("LIVETOUR")) {
        els.empty.querySelector(".muted").textContent = `Could not reach the guide API at ${API}. Is the backend running?`;
      }
    }
  }

  async function loadScenes() {
    try {
      scenes = await getJSON("/scenes");
    } catch {
      scenes = [];
      addError(`Could not load the scene list from ${API}/scenes.`);
    }
    for (const s of scenes) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = s.label;
      els.scene.append(opt);
    }
  }

  function setScene(id) {
    const known = scenes.some((s) => s.id === id);
    els.scene.value = known ? id : "";
    const url = new URL(location.href);
    if (known) url.searchParams.set("scene", id); else url.searchParams.delete("scene");
    history.replaceState(null, "", url);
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
    els.scene.addEventListener("change", () => setScene(els.scene.value));
    els.compare.addEventListener("change", () => els.guide.classList.toggle("wide", els.compare.checked));
    els.open.addEventListener("click", openGuide);
    els.close.addEventListener("click", () => els.guide.classList.remove("open"));
  }

  function openGuide() {
    els.guide.classList.add("open");
  }

  function renderSuggestions() {
    for (const q of SUGGESTIONS) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = q;
      b.addEventListener("click", () => ask(q));
      els.suggestions.append(b);
    }
  }

  // ---------------------------------------------------------------- asking
  async function ask(question) {
    els.question.value = "";
    addUser(question);
    const scene = els.scene.value || null;
    const llm = els.llm.value || null;
    setBusy(true);
    const pending = addPending(els.compare.checked ? "Asking all three engines…" : "Thinking…");
    try {
      if (els.compare.checked) {
        const results = await Promise.all(
          MODES.map((mode) => postAsk({ question, scene, mode, llm }).catch((err) => ({ error: err.message, mode })))
        );
        pending.remove();
        addCompare(results);
      } else {
        const r = await postAsk({ question, scene, mode: "auto", session_id: sessionId, llm });
        pending.remove();
        addAnswer(r);
      }
    } catch (err) {
      pending.remove();
      addError(err.message);
    } finally {
      setBusy(false);
      els.question.focus();
    }
  }

  async function postAsk(body) {
    const res = await fetch(API + "/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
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

  function setBusy(busy) {
    els.send.disabled = busy;
    els.send.textContent = busy ? "…" : "Ask";
  }

  // ---------------------------------------------------------------- rendering
  function addUser(text) {
    const div = el("div", "msg user");
    div.textContent = text;
    push(div);
  }

  function addPending(text) {
    const div = el("div", "msg bot pending");
    div.textContent = text;
    push(div);
    return div;
  }

  function addError(text) {
    const div = el("div", "msg bot error");
    div.textContent = text;
    push(div);
  }

  function addAnswer(r) {
    push(answerCard(r, "msg bot"));
  }

  function addCompare(results) {
    const grid = el("div", "compare");
    results.forEach((r, i) => {
      if (r.error) {
        const card = el("div", "msg error");
        card.append(el("h3", "", MODES[i]));
        card.append(el("p", "", r.error));
        grid.append(card);
      } else {
        const card = answerCard(r, "msg");
        card.prepend(el("h3", "", MODES[i]));
        grid.append(card);
      }
    });
    push(grid);
  }

  function answerCard(r, cls) {
    const card = el("div", cls);
    card.append(renderText(stripSources(r.answer)));

    const meta = el("div", "meta");
    meta.append(el("span", `badge ${r.engine}`, r.engine));
    if (r.llm && r.llm !== "none") meta.append(el("span", "chip", r.llm === "gemini" ? "Gemini" : "Local model"));
    for (const s of r.sources || []) meta.append(el("span", "chip", `[${s}]`));
    if (typeof r.latency_ms === "number") meta.append(el("span", "latency", `${(r.latency_ms / 1000).toFixed(1)} s`));
    card.append(meta);

    if (r.hops && r.hops.length) {
      const det = el("details", "hops");
      det.open = true;
      det.append(el("summary", "", `Knowledge-graph path (${r.hops.length} hop${r.hops.length > 1 ? "s" : ""})`));
      const ol = el("ol");
      for (const h of r.hops) {
        // keep "-relation->" and node ids whole; wrap only between them
        const li = el("li");
        h.split(" ").forEach((tok, i) => {
          if (i) li.append(" ");
          li.append(el("span", "tok", tok));
        });
        ol.append(li);
      }
      det.append(ol);
      card.append(det);
    }

    if (r.scenes && r.scenes.length) {
      const links = el("div", "scene-links");
      for (const id of r.scenes) {
        const b = el("button", "scene-btn", `Go to: ${sceneLabel(id)}`);
        b.type = "button";
        b.addEventListener("click", () => setScene(id));
        links.append(b);
      }
      card.append(links);
    }
    return card;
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
