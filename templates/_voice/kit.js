// Helpers for voice-video scenes. Everything runs off the paused GSAP timeline `tl` (no timers, no callbacks).
window.KIT = (() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => document.querySelectorAll(s);
  const el = (s) => (typeof s === "string" ? $(s) : s);

  function timeline() {
    const tl = gsap.timeline({ paused: true });
    window.__timelines = window.__timelines || {};
    window.__timelines["main"] = tl;
    return tl;
  }
  // Characters as spans for a report-style type-on. Words stay whole, so text never breaks mid-word.
  function chars(sel, text) {
    const box = el(sel);
    box.textContent = "";
    text.split(" ").forEach((word, i, all) => {
      const w = document.createElement("span");
      w.style.display = "inline-block"; w.style.whiteSpace = "nowrap";
      for (const c of word + (i < all.length - 1 ? " " : "")) {
        const s = document.createElement("span"); s.className = "ch"; s.textContent = c; w.appendChild(s);
      }
      box.appendChild(w);
    });
    return box.querySelectorAll(".ch");
  }
  // Plain text as word spans; words from index `hot` on (negative counts from the end) take the accent colour.
  function words(sel, text, hot = null) {
    const box = el(sel);
    const list = text.split(/\s+/).filter(Boolean);
    const from = hot === null ? list.length : (hot < 0 ? list.length + hot : hot);
    box.textContent = "";
    list.forEach((w, i) => {
      const s = document.createElement("span"); s.className = "w" + (i >= from ? " accent" : ""); s.textContent = w; box.appendChild(s);
    });
    return box.querySelectorAll(".w");
  }
  function type(tl, sel, text, at, dur) {
    const nodes = chars(sel, text);
    tl.from(nodes, { opacity: 0, duration: 0.01, stagger: dur / Math.max(1, nodes.length) }, at);
    return nodes;
  }
  function reveal(tl, sel, text, at, hot = null, stagger = 0.08) {
    const nodes = words(sel, text, hot);
    tl.from(nodes, { opacity: 0, duration: 0.18, ease: "power2.out",
      stagger: Math.min(stagger, 0.4 / Math.max(1, nodes.length - 1)) }, at);
  }
  function fade(tl, sel, at) {
    tl.from(sel, { opacity: 0, duration: 0.18, ease: "power2.out" }, at);
  }
  // Draw a rule under an existing label without reflowing or scaling its text.
  function mark(tl, sel, at) {
    const box = el(sel);
    if (!box) return;
    if (getComputedStyle(box).position === "static") box.style.position = "relative";
    const rule = document.createElement("span");
    rule.style.cssText = "position:absolute;left:0;bottom:-.07em;width:100%;height:.055em;min-height:3px;background:var(--accent);transform-origin:left center;pointer-events:none";
    box.appendChild(rule);
    tl.fromTo(rule, { scaleX: 0 }, { scaleX: 1, duration: 0.28, ease: "power2.out" }, at);
  }
  function slide(tl, sel, at, x = 0, y = 12) {
    const limit = v => Math.max(-16, Math.min(16, v));
    tl.from(sel, { opacity: 0, x: limit(x), y: limit(y), duration: 0.24, ease: "power2.out" }, at);
  }
  // Draw an SVG path on.
  function wire(tl, sel, at, dur = 0.4) {
    const p = el(sel), len = p.getTotalLength();
    gsap.set(p, { strokeDasharray: len, strokeDashoffset: len });
    tl.to(p, { strokeDashoffset: 0, duration: dur, ease: "power2.out" }, at);
  }
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  function lit(tl, sel, at) {
    tl.to(sel, { borderColor: css("--accent"), boxShadow: `0 0 0 3px ${css("--glow")}, 0 18px 50px ${css("--glow")}`, duration: 0.3 }, at);
  }
  function dim(tl, sel, at) {
    tl.to(sel, { borderColor: css("--line"), boxShadow: "0 18px 40px rgba(0,0,0,.35)", duration: 0.4 }, at);
  }
  // A number or timecode driven by the timeline.
  function count(tl, sel, from, to, at, dur, fmt = (v) => Math.round(v).toLocaleString("en-US")) {
    const box = el(sel), o = { v: from };
    box.textContent = fmt(from);
    tl.to(o, { v: to, duration: dur, ease: "power2.out", onUpdate: () => { box.textContent = fmt(o.v); } }, at);
  }
  // A bar growing to `fraction` of its track.
  function bar(tl, sel, at, fraction, dur = 0.7) {
    tl.fromTo(sel, { scaleX: 0 }, { scaleX: Math.max(0, Math.min(1, fraction)), duration: dur, ease: "expo.out", immediateRender: true }, at);
  }
  // A grid of n dots in `cols` columns, all dim ("off") until lit.
  function grid(sel, n, cols) {
    const box = el(sel);
    box.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
    box.textContent = "";
    for (let i = 0; i < n; i++) { const d = document.createElement("i"); d.className = "off"; box.appendChild(d); }
    return box.querySelectorAll("i");
  }
  // Light dots [from, to) of a grid across `dur` seconds: cls "" = white, "hit" = the accent.
  function light(tl, sel, at, from, to, cls = "", dur = 0.8) {
    const dots = Array.from(el(sel).querySelectorAll("i")).slice(from, to);
    dots.forEach((d, i) => tl.set(d, { className: cls }, at + (dur * i) / Math.max(1, dots.length)));
  }
  // Saved scenes may still call the old helpers. Preserve their cue without moving the camera.
  return { $, $$, timeline, chars, words, type, reveal, fade, mark, slide, wire, lit, dim, count, bar, grid, light,
    pop: fade, push: (tl, sel, at) => { if (at > 0) fade(tl, sel, at); }, sparks: () => {} };
})();
