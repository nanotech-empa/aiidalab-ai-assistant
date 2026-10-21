export default {
  render({ model, el }) {
    el.classList.add("assistant-activity");
    el.innerHTML = `
      <style>
        .assistant-activity { width:100%; box-sizing:border-box; }
        .assistant-activity .activity-row { display:flex; align-items:center; gap:8px; padding:6px 0; }
        .assistant-activity .activity-row.running { background:#eef6ff; border-radius:5px; padding:10px; }
        .assistant-activity .activity-message { flex:1; }
        .assistant-activity .activity-message p { margin:0; }
        .assistant-activity .activity-elapsed { white-space:nowrap; font-size:12px; }
        .assistant-activity .activity-spinner {
          flex-shrink:0; width:15px; height:15px; border:2px solid #c5d9eb;
          border-top-color:#2878b5; border-radius:50%; animation:assistant-spin 1s linear infinite;
        }
        .assistant-activity [hidden] { display:none !important; }
        .assistant-transcript { overflow-anchor:none; }
        @keyframes assistant-spin { to { transform:rotate(360deg); } }
        @media (prefers-reduced-motion:reduce) { .assistant-activity .activity-spinner { animation:none; } }
      </style>
      <button type="button" class="activity-latest" hidden>Latest messages ↓</button>
      <div class="activity-row">
        <span class="activity-spinner" aria-hidden="true" hidden></span>
        <div class="activity-message" role="status" aria-live="polite"></div>
        <span class="activity-elapsed" aria-hidden="true" hidden></span>
      </div>`;
    const row = el.querySelector(".activity-row");
    const message = el.querySelector(".activity-message");
    const spinner = el.querySelector(".activity-spinner");
    const elapsed = el.querySelector(".activity-elapsed");
    const latest = el.querySelector(".activity-latest");
    let timer, frame, transcript;
    let following = true;
    function tick() {
      const seconds = Math.max(0, Math.floor(Date.now() / 1000 - model.get("started_at")));
      elapsed.textContent = `${seconds}s elapsed`;
    }
    function update() {
      const busy = model.get("busy");
      // value has the same trusted/escaped HTML boundary as ipywidgets.HTML.
      message.innerHTML = model.get("value") || (busy ? "Preparing request…" : "");
      row.hidden = !busy && !model.get("value");
      row.classList.toggle("running", busy);
      spinner.hidden = elapsed.hidden = !busy;
      clearInterval(timer);
      if (busy) { tick(); timer = setInterval(tick, 1000); }
    }
    function bottom() {
      if (!transcript) return;
      transcript.scrollTop = transcript.scrollHeight;
      following = true;
      latest.hidden = true;
    }
    function changed() {
      cancelAnimationFrame(frame);
      if (following) frame = requestAnimationFrame(bottom);
      else latest.hidden = false;
    }
    function scrolled() {
      following = transcript.scrollHeight - transcript.clientHeight - transcript.scrollTop < 24;
      if (following) latest.hidden = true;
    }
    function follow() { following = true; changed(); }
    const contentObserver = new MutationObserver(changed);
    function bind() {
      if (transcript) return;
      transcript = el.closest(".aiidalab-assistant")?.querySelector(".assistant-transcript");
      if (!transcript) return;
      attachObserver.disconnect();
      contentObserver.observe(transcript, { childList:true, subtree:true, characterData:true });
      transcript.addEventListener("scroll", scrolled);
      transcript.addEventListener("load", changed, true); // Images can resize after rendering.
      changed();
    }
    const attachObserver = new MutationObserver(bind);
    attachObserver.observe(document.body, { childList:true, subtree:true });
    latest.onclick = bottom;
    model.on("change:value", update);
    model.on("change:busy", update);
    model.on("change:started_at", update);
    model.on("change:follow", follow);
    bind();
    update();
    return () => {
      clearInterval(timer);
      cancelAnimationFrame(frame);
      contentObserver.disconnect();
      attachObserver.disconnect();
      transcript?.removeEventListener("scroll", scrolled);
      transcript?.removeEventListener("load", changed, true);
      model.off("change:value", update);
      model.off("change:busy", update);
      model.off("change:started_at", update);
      model.off("change:follow", follow);
    };
  }
};
