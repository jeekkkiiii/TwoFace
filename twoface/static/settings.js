// The Settings page inside the control panel. It's drawn from the list of settings TwoFace sends (hello.settings),
// sends only what you changed, and shows what applied now and what waits for a restart.
(() => {
  const T = window.TwoFace;
  const $ = (id) => document.getElementById(id);
  const view = $("settings-view"), main = document.querySelector("main"), openBtn = $("open-settings");

  let schema = [], groups = [], values = {}, pending = new Set(), canEdit = false, mics = [];
  let moodsAbout = {}, categories = [];
  let discordPeople = [];  // who's in voice on Discord, for "You on Discord"
  const discordPickers = new Set();  // repaint these when the list comes in
  const fields = new Map();    // key -> { setting, box, control }
  const touched = new Map();   // key -> the value you typed but haven't saved
  let errors = {};
  let barMsg = "", barKind = "";

  function el(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (v !== false && v !== null && v !== undefined) e.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids) if (kid) e.append(kid);
    return e;
  }
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const EMPTY_LABEL = { "streamer.camera": "No webcam on screen", "claude.ambient_model": "Same model" };

  // ---- one control per kind of setting: { el, get(), set(value) } ----
  function seg(options, onPick) {
    const box = el("div", { class: "seg" });
    let cur;
    for (const [value, label] of options) {
      box.append(el("button", { type: "button", text: label, onclick: () => { cur = value; paint(); onPick(); } }));
    }
    const paint = () => [...box.children].forEach((b, i) => b.classList.toggle("sel", options[i][0] === cur));
    return { el: box, get: () => cur, set: (v) => { cur = v; paint(); } };
  }

  function selectWithOther(s, options, otherLabel, changed) {
    // A dropdown; "Other..." shows a text box for a value that isn't in the list.
    const OTHER = "__other";
    const sel = el("select", { "aria-label": s.label });
    for (const [value, label] of options) {
      if (Array.isArray(label)) {  // a group of options
        const g = el("optgroup", { label: value });
        for (const [v, l] of label) g.append(new Option(l, v));
        sel.append(g);
      } else sel.append(new Option(label, value));
    }
    sel.append(new Option(otherLabel, OTHER));
    const text = el("input", { type: "text", maxlength: s.maxlen, placeholder: "Type it here", hidden: true });
    const known = new Set([...sel.options].map((o) => o.value).filter((v) => v !== OTHER));
    sel.onchange = () => { text.hidden = sel.value !== OTHER; if (!text.hidden) text.focus(); changed(); };
    text.oninput = changed;
    return {
      el: el("div", { class: "row" }, sel, text),
      get: () => (sel.value === OTHER ? text.value.trim() : sel.value),
      set: (v) => {
        v = v ?? "";
        if (known.has(v)) { sel.value = v; text.hidden = true; }
        else { sel.value = OTHER; text.hidden = false; text.value = v; }
      },
    };
  }

  function discordPicker(s, changed) {
    // "You on Discord": the people in voice channels the bot can see. Saved as the account's ID.
    const sel = el("select", { "aria-label": s.label });
    let cur = "";
    const paint = () => {
      const opts = [["", "Not picked"], ...discordPeople.map((p) => [p.id, `${p.name} — ${p.channel}`])];
      if (cur && !discordPeople.some((p) => p.id === cur)) opts.push([cur, "Saved: " + cur]);
      sel.replaceChildren(...opts.map(([v, l]) => new Option(l, v)));
      sel.value = cur;
    };
    sel.onchange = () => { cur = sel.value; changed(); };
    const refresh = el("button", { type: "button", text: "Refresh list", onclick: () => T.send({ type: "discord_people" }) });
    const hint = el("span", { class: "hint", text: "" });
    const picker = { paint, hint };
    discordPickers.add(picker);
    paint();
    T.send({ type: "discord_people" });
    return {
      el: el("div", { class: "row" }, sel, refresh, hint),
      get: () => cur,
      set: (v) => { cur = v ?? ""; paint(); },
    };
  }

  T.on("discord_people", (ev) => {
    discordPeople = Array.isArray(ev.people) ? ev.people : [];
    for (const p of discordPickers) {
      if (!p.hint.isConnected) { discordPickers.delete(p); continue; }
      p.paint();
      p.hint.textContent = discordPeople.length ? "" : "Nobody found: save the bot token, join a voice channel, then Refresh.";
    }
  });

  function control(s, changed) {
    switch (s.kind) {
      case "bool":
        return seg([[true, "On"], [false, "Off"]], changed);
      case "int": case "float": {
        const input = el("input", { type: "number", min: s.min, max: s.max, step: s.kind === "int" ? 1 : 0.1,
                                    "aria-label": s.label, oninput: changed });
        return { el: input, get: () => (input.value.trim() === "" ? null : Number(input.value)),
                 set: (v) => { input.value = v ?? ""; } };
      }
      case "str": {
        const input = el("input", { type: "text", maxlength: s.maxlen, "aria-label": s.label, oninput: changed });
        return { el: input, get: () => input.value, set: (v) => { input.value = v ?? ""; } };
      }
      case "text": {
        const area = el("textarea", { maxlength: s.maxlen, rows: 3, "aria-label": s.label, oninput: changed });
        return { el: area, get: () => area.value, set: (v) => { area.value = v ?? ""; } };
      }
      case "choice": {
        const opts = s.choices.map((c) => [c, c === "" ? (EMPTY_LABEL[s.key] || "None") : c]);
        if (opts.length <= 3 && opts.every(([, l]) => l.length <= 14)) return seg(opts, changed);
        const sel = el("select", { "aria-label": s.label, onchange: changed });
        for (const [v, l] of opts) sel.append(new Option(l, v));
        return { el: sel, get: () => sel.value, set: (v) => { sel.value = v; } };
      }
      case "choice_or_text":
        return selectWithOther(s, s.choices.map((c) => [c, c === "" ? (EMPTY_LABEL[s.key] || "None") : c]),
                               "Other...", changed);
      case "discord_me": return discordPicker(s, changed);
      case "mic":
        return selectWithOther(s, [["", "System default"], ...mics.map((m) => [m, m])], "Other (name or number)...", changed);
      case "category": {
        const byGroup = new Map();
        for (const c of categories) { if (!byGroup.has(c.group)) byGroup.set(c.group, []); byGroup.get(c.group).push([c.name, c.name]); }
        return selectWithOther(s, [["", "Not set: chat goes by the screen"], ...byGroup.entries()], "Another game...", changed);
      }
      case "secret": {
        const input = el("input", { type: "password", maxlength: s.maxlen, autocomplete: "new-password", "aria-label": s.label });
        let isSet = false, clear = false;
        const note = el("span", { class: "help" });
        const clearBtn = el("button", { type: "button", class: "linkish", text: "Clear" });
        const paint = () => {
          input.placeholder = clear ? "Will be cleared when you save" : isSet ? "•••••• (saved)" : "Not set";
          clearBtn.hidden = !isSet || clear;
          note.textContent = isSet && !clear ? "Leave it empty to keep it." : "";
        };
        input.oninput = () => { clear = false; paint(); changed(); };
        clearBtn.onclick = () => { input.value = ""; clear = true; paint(); changed(); };
        return {
          el: el("div", { class: "row" }, input, clearBtn, note),
          // undefined = unchanged (nothing is sent), null = clear it
          get: () => (clear ? null : input.value ? input.value : undefined),
          set: (v) => { isSet = !!(v && v.set); clear = false; input.value = ""; paint(); },
        };
      }
      case "words": {
        let words = [];
        const chips = el("div", { class: "wordchips" });
        const input = el("input", { type: "text", maxlength: 60, placeholder: "Add a word, then Enter" });
        const paint = () => chips.replaceChildren(...words.map((w, i) => el("span", {}, w,
          el("button", { type: "button", title: "Remove", "aria-label": "Remove " + w, text: "×",
                         onclick: () => { words = words.filter((_, j) => j !== i); paint(); changed(); } }))));
        const add = () => {
          const w = input.value.trim();
          if (w && !words.includes(w)) { words = [...words, w]; paint(); changed(); }
          input.value = "";
        };
        input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } };
        return { el: el("div", { class: "ctl" }, chips, el("div", { class: "row" }, input,
                   el("button", { type: "button", text: "Add", onclick: add }))),
                 get: () => words, set: (v) => { words = [...(v || [])]; paint(); } };
      }
      case "moods": {
        let picked = [];
        const box = el("div", { class: "chips" });
        const paint = () => [...box.children].forEach((b) => b.classList.toggle("sel",
          b.dataset.v ? picked.includes(b.dataset.v) : picked.length === 0));
        box.append(el("button", { type: "button", "data-v": "", text: "Normal",
                                  onclick: () => { picked = []; paint(); changed(); } }));
        for (const [name, about] of Object.entries(moodsAbout)) {
          box.append(el("button", { type: "button", "data-v": name, text: name, title: about, onclick: () => {
            picked = picked.includes(name) ? picked.filter((m) => m !== name) : [...picked, name]; paint(); changed();
          } }));
        }
        return { el: box, get: () => picked, set: (v) => { picked = [...(v || [])]; paint(); } };
      }
      case "regulars": {
        let rows = [];
        const list = el("div", { class: "regs" });
        const paint = () => {
          list.replaceChildren(...rows.map((r, i) => {
            const name = el("input", { type: "text", maxlength: 25, placeholder: "Name", value: r.name || "",
                                       oninput: (e) => { r.name = e.target.value; changed(); } });
            const who = el("input", { type: "text", maxlength: 200, placeholder: "Personality (optional)",
                                      value: r.personality || "",
                                      oninput: (e) => { r.personality = e.target.value; changed(); } });
            const badges = el("span", {}, ...["mod", "vip", "sub"].map((b) => el("label", {},
              el("input", { type: "checkbox", checked: (r.badges || []).includes(b), onchange: (e) => {
                r.badges = e.target.checked ? [...(r.badges || []), b] : (r.badges || []).filter((x) => x !== b);
                changed();
              } }), " " + b)));
            const remove = el("button", { type: "button", text: "Remove",
                                          onclick: () => { rows.splice(i, 1); paint(); changed(); } });
            return el("div", { class: "reg" }, name, who, badges, remove);
          }));
        };
        const add = el("button", { type: "button", text: "Add a regular",
                                   onclick: () => { rows.push({ name: "" }); paint(); changed(); } });
        const clean = () => rows.map((r) => {
          const out = { name: (r.name || "").trim() };
          if ((r.personality || "").trim()) out.personality = r.personality.trim();
          if ((r.badges || []).length) out.badges = r.badges;
          return out;
        });
        return { el: el("div", { class: "ctl" }, list, el("div", {}, add)), get: clean,
                 set: (v) => { rows = (v || []).map((r) => ({ ...r, badges: [...(r.badges || [])] })); paint(); } };
      }
      case "mods": return modsEditor(changed);
    }
    return { el: el("span", { class: "help", text: "Edit this one in config.toml." }), get: () => undefined, set: () => {} };
  }

  // ---- your mods: one card each ----
  const MAX_MODS = 5;
  const JOBS = [["settings", "Settings"], ["polls", "Polls & reminders"], ["questions", "Answers questions"],
                ["memory", "Remembers things"], ["all", "All"]];
  const MOD_COLORS = ["#4DABF7", "#DA77F2", "#69DB7C", "#FFA94D", "#FF6B6B"];
  const MOD_FIELDS = ["name", "color", "personality", "job", "answer", "chatty", "catchphrase", "emote", "backstory"];
  function modsEditor(changed) {
    let rows = [], open = new Set([0]);
    const list = el("div", { class: "mods" });
    const add = el("button", { type: "button", text: "+ Add mod", onclick: () => {
      rows.push({ name: "", color: MOD_COLORS[rows.length % MOD_COLORS.length], job: "settings", answer: "short",
                  chatty: "sometimes", personality: "", catchphrase: "", emote: "", backstory: "" });
      open.add(rows.length - 1); paint(); changed();
    } });
    const pick = (r, key, options, after) => {
      const c = seg(options, () => { r[key] = c.get(); after(); changed(); });
      c.set(r[key]); return c.el;
    };
    const text = (r, key, max, placeholder, after) => el("input", { type: "text", maxlength: max, placeholder,
      value: r[key] || "", oninput: (e) => { r[key] = e.target.value; if (after) after(); changed(); } });
    const line = (label, ctl, help) => el("div", { class: "modrow" }, el("label", { text: label }),
      el("div", {}, ctl, help ? el("div", { class: "help", text: help }) : null));
    function paint() {
      list.replaceChildren(...rows.map((r, i) => {
        const title = el("span", { class: "modname" });
        const dot = el("span", { class: "swatch" });
        const head = () => { title.textContent = r.name || "New mod"; dot.style.background = r.color;
                             jobTag.textContent = (JOBS.find(([v]) => v === r.job) || JOBS[0])[1]; };
        const jobTag = el("span", { class: "help" });
        const card = el("details", { class: "modcard", ontoggle: (e) => {
          if (e.target.open) open.add(i); else open.delete(i);
        } },
          el("summary", {}, dot, title, jobTag),
          line("Name", text(r, "name", 20, "One word, like Biscuit", head),
               "What you call them: start a sentence with it to talk to just this mod."),
          line("Colour", el("input", { type: "color", value: r.color || "#4DABF7",
                                       oninput: (e) => { r.color = e.target.value; head(); changed(); } })),
          line("Personality", text(r, "personality", 200, "dry, protective of the streamer, hates backseaters")),
          line("Job", pick(r, "job", JOBS, head),
               'When you say "mods, ...", the mod whose job fits answers. All: this mod takes any request no other mod\'s job covers.'),
          line("How they answer", pick(r, "answer", [["short", "Short"], ["detailed", "Detailed"]], () => {}),
               "Detailed mods may write longer answers to your questions."),
          line("How chatty", pick(r, "chatty", [["rarely", "Rarely"], ["sometimes", "Sometimes"], ["often", "Often"]], () => {}),
               "How often they chat between your commands."),
          line("Catchphrase", text(r, "catchphrase", 60, "hydrate or diedrate")),
          line("Favourite emote", text(r, "emote", 30, "Okayge")),
          line("Backstory", text(r, "backstory", 200, "modded since day one, owns three cats")),
          el("div", { class: "modrow" }, el("span"), el("div", {}, el("button", { type: "button", text: "Remove " + (r.name || "this mod"),
            onclick: () => { rows.splice(i, 1); open = new Set([...open].filter((j) => j !== i).map((j) => j > i ? j - 1 : j));
                             paint(); changed(); } }))));
        card.open = open.has(i);
        head();
        return card;
      }));
      if (!rows.length) list.append(el("p", { class: "help", text: "No mods: lines starting with \"mods\" are just talk to chat." }));
      add.disabled = rows.length >= MAX_MODS;
      add.title = add.disabled ? `${MAX_MODS} mods at most` : "";
    }
    const clean = () => rows.map((r) => {
      const out = {};
      for (const k of MOD_FIELDS) out[k] = typeof r[k] === "string" ? r[k].trim() : r[k];
      return out;
    });
    return { el: el("div", { class: "ctl" }, list, el("div", {}, add)), get: clean,
             set: (v) => { rows = (v || []).map((r) => ({ ...r })); paint(); } };
  }

  // ---- building the page ----
  function build() {
    fields.clear();
    const nav = el("nav", { class: "set-nav", "aria-label": "Settings groups" });
    const cards = el("div", { class: "set-cards" });
    for (const g of groups) {
      const items = schema.filter((s) => s.group === g.key);
      if (!items.length) continue;
      nav.append(el("a", { href: "#set-" + g.key, text: g.title, onclick: (e) => {
        e.preventDefault(); const c = $("set-" + g.key); if (c.tagName === "DETAILS") c.open = true;
        c.closest("section").scrollIntoView({ behavior: "smooth" });
      } }));
      const body = items.map(fieldBox);
      if (g.key === "advanced") {
        cards.append(el("section", {}, el("details", { id: "set-" + g.key },
          el("summary", {}, el("h2", { text: g.title })),
          el("p", { class: "hint", text: "Rarely needed. Change these only if you know you need to." }), ...body)));
      } else {
        cards.append(el("section", { id: "set-" + g.key }, el("h2", { text: g.title }), ...body));
      }
    }
    const back = el("button", { type: "button", text: "← Back to control panel", onclick: () => show(false) });
    const top = el("div", { class: "set-top" }, back, el("h2", { text: "Settings" }),
      el("p", { class: "hint", text: "Saved to config.toml. Tagged settings take effect after a restart." }));
    const bar = el("div", { class: "set-bar", id: "set-bar" });
    view.replaceChildren(top, el("div", { class: "set-layout" }, nav, cards), bar);
    for (const [key] of fields) paintField(key, true);
    paintBar();
  }

  function fieldBox(s) {
    const tag = el("span", { class: "tag" });
    const err = el("div", { class: "err", hidden: true });
    const warn = el("div", { class: "warn", hidden: true });
    const c = control(s, () => onChange(s.key));
    const box = el("div", { class: "field", "data-key": s.key },
      el("div", { class: "lbl" }, el("div", { text: s.label }), tag),
      el("div", { class: "ctl" }, c.el, el("div", { class: "help", text: s.help }), warn, err));
    fields.set(s.key, { setting: s, box, control: c, tag, err, warn });
    return box;
  }

  function onChange(key) {
    const f = fields.get(key);
    const v = f.control.get();
    if (v === undefined || same(v, values[key])) touched.delete(key); else touched.set(key, v);
    const wasFlagged = key in errors;
    delete errors[key];
    // A red message stays until the last setting it flagged is fixed (or, if it flagged none, until the next save).
    if (barKind !== "bad" || (wasFlagged && !Object.keys(errors).length)) { barMsg = ""; barKind = ""; }
    paintField(key, false);
    paintBar();
  }

  function paintField(key, withValue) {
    const f = fields.get(key), s = f.setting;
    if (withValue && !touched.has(key)) f.control.set(values[key]);
    const waiting = pending.has(key);
    f.tag.textContent = waiting ? "saved, waiting for restart" : s.live ? "" : "applies after restart";
    f.tag.className = "tag" + (waiting ? " waiting" : "");
    f.tag.hidden = !f.tag.textContent;
    f.err.textContent = errors[key] || ""; f.err.hidden = !errors[key];
    f.box.classList.toggle("bad", !!errors[key]);
    f.box.classList.toggle("touched", touched.has(key));
    if (key === "server.host") {
      const host = String(touched.has(key) ? touched.get(key) : values[key] || "").trim();
      f.warn.hidden = !["0.0.0.0", "::", ""].includes(host);
      f.warn.textContent = "Other devices on your network can then open TwoFace with the access token.";
    }
    for (const input of f.box.querySelectorAll("input, select, textarea, button")) input.disabled = !canEdit;
  }

  function paintBar() {
    const bar = $("set-bar");
    if (!bar) return;
    if (!canEdit) {
      bar.replaceChildren(el("span", { class: "msg", text: "Change settings on the PC running TwoFace." }));
      return;
    }
    const n = touched.size;
    const msg = barMsg || (n ? `You have unsaved changes (${n}).` : pending.size
      ? `${pending.size} saved setting${pending.size > 1 ? "s wait" : " waits"} for a restart.` : "No unsaved changes.");
    const kind = barMsg ? barKind : n ? "dirty" : "";
    const save = el("button", { type: "button", class: "primary", text: "Save", disabled: !n,
                                onclick: () => submit("settings_save") });
    const restart = el("button", { type: "button", text: "Save & restart", disabled: !n && !pending.size,
                                   title: "Saves, then TwoFace restarts itself: chat is gone for a few seconds",
                                   onclick: () => submit("settings_restart") });
    bar.replaceChildren(el("span", { class: "msg " + kind, text: msg }), save, restart);
  }

  function submit(type) {
    barMsg = type === "settings_restart" ? "Saving, then restarting..." : "Saving...";
    barKind = "";
    if (!T.send({ type, values: Object.fromEntries(touched) })) {
      barMsg = "Not connected to TwoFace"; barKind = "bad";
    }
    paintBar();
  }

  function show(on) {
    if (!on && touched.size && !confirm("You have unsaved changes. Leave without saving?")) return;
    if (!on && touched.size) { touched.clear(); errors = {}; barMsg = ""; for (const [k] of fields) paintField(k, true); paintBar(); }
    view.hidden = !on; main.hidden = on;
    openBtn.classList.toggle("on", on);
    openBtn.textContent = on ? "Close settings" : "Settings";
    window.scrollTo(0, 0);
  }
  openBtn.onclick = () => show(view.hidden);

  // ---- messages from TwoFace ----
  T.on("hello", (ev) => {
    const banner = $("restart-banner");
    if (!banner.hidden || T.restarting) {
      clearTimeout(gaveUp);
      banner.hidden = true; banner.classList.remove("failed"); T.restarting = false;
      barMsg = "Restarted with your new settings."; barKind = "ok";
    }
    const s = ev.settings;
    if (!s) { openBtn.hidden = true; return; }
    moodsAbout = ev.moods || {}; categories = ev.categories || [];
    values = s.values; pending = new Set(s.pending_restart); canEdit = s.can_edit; mics = s.mics || [];
    if (!fields.size || !touched.size || !same(schema, s.schema)) {
      schema = s.schema; groups = s.groups;
      if (!touched.size) errors = {};
      build();
    } else {
      for (const [k] of fields) paintField(k, true);
      paintBar();
    }
  });

  T.on("settings", (ev) => {
    values = ev.values; pending = new Set(ev.pending_restart);
    for (const [k] of fields) paintField(k, true);  // only fields you haven't touched take the new value
    paintBar();
  });

  T.on("settings_result", (ev) => {
    if (ev.ok) {
      for (const k of [...ev.applied, ...ev.restart]) touched.delete(k);
      errors = {};
      const parts = [];
      if (ev.applied.length) parts.push(`Applied now: ${ev.applied.length}.`);
      if (ev.restart.length) parts.push(`Waiting for a restart: ${ev.restart.length}.`);
      barMsg = "Saved. " + parts.join(" "); barKind = "ok";
    } else {
      errors = ev.errors || {};
      barMsg = ev.message || "Couldn't save."; barKind = "bad";
      const first = Object.keys(errors).find((k) => fields.has(k));
      if (first) {
        const box = fields.get(first).box, det = box.closest("details");
        if (det) det.open = true;
        box.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }
    for (const [k] of fields) paintField(k, false);
    paintBar();
  });

  T.restartTimeout = 45000;
  let gaveUp = null;
  T.on("restarting", (ev) => {
    T.restarting = true;
    clearTimeout(gaveUp);
    gaveUp = setTimeout(() => {  // it never came back: say so, instead of "Restarting..." forever
      if (!T.restarting) return;
      T.restarting = "failed";
      const banner = $("restart-banner");
      banner.textContent = "TwoFace didn't come back after restarting. Start it again from the TwoFace icon on " +
        "your desktop. What went wrong is in twoface.log, in the TwoFace folder.";
      banner.classList.add("failed");
      barMsg = "TwoFace didn't come back after restarting."; barKind = "bad";
      paintBar();
    }, T.restartTimeout);
    touched.clear();
    barMsg = "Restarting..."; barKind = "";
    paintBar();
    const banner = $("restart-banner");
    banner.hidden = false;
    if (ev.new_port) {
      banner.textContent = `TwoFace moved to port ${ev.new_port}. Update the overlay and dock URLs in OBS ` +
        "(Add to OBS shows the new ones). Restarting TwoFace with your new settings...";
      // Go there once TwoFace answers at the new address: going too soon lands on the browser's error page.
      const origin = `${location.protocol}//${location.hostname}:${ev.new_port}`;
      const poll = () => fetch(origin + "/static/logo.svg", { mode: "no-cors", cache: "no-store" })
        .then(() => { location.href = origin + location.pathname + location.search; })
        .catch(() => setTimeout(poll, 700));
      setTimeout(poll, 1000);
    } else {
      banner.textContent = "Restarting TwoFace with your new settings...";
    }
  });
})();
