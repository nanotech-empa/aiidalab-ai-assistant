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
        .assistant-transcript .widget-html-content { flex:1; min-width:0; }
        .assistant-transcript .assistant-message {
          box-sizing:border-box; width:fit-content; max-width:min(94%, 84ch);
          margin:6px auto 12px 0; padding:10px 14px; border-radius:12px;
          border:1px solid var(--jp-border-color2,#d8dfe7);
          background:var(--jp-layout-color1,#fff); color:var(--jp-content-font-color1,#172331);
          line-height:1.5; overflow-wrap:anywhere;
        }
        .assistant-transcript .assistant-message-user {
          margin-left:auto; margin-right:0; max-width:min(84%,72ch);
          color:#fff; background:#14549a; border-color:#14549a; border-bottom-right-radius:3px;
        }
        .assistant-transcript .assistant-message-assistant { border-bottom-left-radius:3px; }
        .assistant-transcript .assistant-message-assistant:has(.assistant-table) { max-width:min(100%,110ch); }
        .assistant-transcript .assistant-message-error { border-inline-start:4px solid #b24725; }
        .assistant-transcript .assistant-speaker { font-size:.86em; font-weight:700; margin-bottom:4px; }
        .assistant-transcript .assistant-message-body { white-space:pre-line; }
        .assistant-transcript .assistant-message-body :is(ul,ol,table) { white-space:normal; }
        .assistant-transcript .assistant-message-body :is(ul,ol) { padding-inline-start:1.6em; margin:.25em 0; }
        .assistant-transcript .assistant-message-body h4 { font-size:1.07em; margin:.4em 0 .15em; }
        .assistant-transcript .assistant-message-body code { padding:.05em .25em; background:var(--jp-layout-color2,#eff2f5); border-radius:3px; }
        .assistant-transcript .assistant-message a { text-decoration:underline; }
        .assistant-transcript .assistant-message-user :is(a,code,strong,em,h4) { color:inherit; }
        .assistant-transcript .assistant-message-user code { background:#0e427d; }
        .assistant-transcript .assistant-table { max-width:100%; overflow-x:auto; }
        .assistant-transcript .assistant-table th { font-weight:700; }
        .assistant-transcript .assistant-table code { white-space:nowrap; }
        .assistant-transcript .assistant-table :is(td,th) { border:1px solid var(--jp-border-color2,#d8dfe7); }
        .assistant-transcript .assistant-table tr:nth-child(even) { background:var(--jp-layout-color2,#eff2f5); }
        .assistant-transcript .assistant-message-user tr:nth-child(even) { background:#0e427d; }
        .assistant-transcript .assistant-record-links { margin-top:.65em; }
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
