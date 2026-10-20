export default {
  render({ model, el }) {
    el.classList.add("assistant-image-drop");
    el.innerHTML = `
      <style>
        .assistant-image-drop { width:100%; box-sizing:border-box; }
        .assistant-image-drop .drop-zone {
          border:1px dashed #8ca2b5; border-radius:6px; padding:10px 12px;
          color:inherit; background:rgba(128,160,180,.06);
        }
        .assistant-image-drop .drop-zone.dragging { background:#e5f2ff; border-color:#2878b5; }
        .assistant-image-drop button { cursor:pointer; }
        .assistant-image-drop input[type=file] { display:none !important; }
        .assistant-image-drop .image-previews { display:flex; gap:10px; flex-wrap:wrap; }
        .assistant-image-drop figure { margin:10px 0 0; max-width:170px; }
        .assistant-image-drop img { max-width:160px; height:95px; object-fit:contain; display:block; }
        .assistant-image-drop figcaption { overflow-wrap:anywhere; font-size:12px; }
        .assistant-image-drop .image-error { color:#b42318; margin-top:5px; }
        .assistant-image-drop small { display:block; margin-top:4px; color:#596575; }
      </style>
      <div class="drop-zone" tabindex="0" aria-label="Attach images">
        Drop images into this chat, paste, or <button type="button" class="browse">Browse images</button>
        <input type="file" accept="image/png,image/jpeg,image/webp" multiple hidden>
        <small>PNG, JPEG or WebP · up to 4 images, 8 MiB each, 16 MiB total. Sent with your message.</small>
        <div class="image-previews"></div>
        <div class="image-error" role="status"></div>
      </div>`;
    const zone = el.querySelector(".drop-zone");
    const input = el.querySelector("input");
    const browse = el.querySelector(".browse");
    const preview = el.querySelector(".image-previews");
    const error = el.querySelector(".image-error");
    // Widget views can render before joining the panel's DOM. Resolve their
    // owning chat at event time; keep document listeners scoped to that chat.
    const owns = event => (el.closest(".aiidalab-assistant") || el).contains(event.target);
    let closed = false;
    let reading = false;
    let generation = 0;
    const read = file => new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve({name:file.name, data:reader.result.split(",", 2)[1]});
      reader.onerror = () => reject(new Error("Could not read this image."));
      reader.readAsDataURL(file);
    });
    async function upload(files) {
      if (model.get("disabled") || reading) return;
      const batch = [...files];
      if (!batch.length) return;
      const token = generation;
      const revision = model.get("revision");
      try {
        if (batch.length + model.get("previews").length > 4) throw new Error("Attach at most four images.");
        if (batch.some(f => f.size > 8 * 1024 * 1024)) throw new Error("Each image must be at most 8 MiB.");
        reading = true;
        browse.disabled = true;
        const items = await Promise.all(batch.map(read));
        if (!closed && token === generation && !model.get("disabled")) {
          model.send({event:"upload", files:items, revision});
        }
      } catch (e) {
        error.textContent = e.message;
      } finally {
        reading = false;
        browse.disabled = model.get("disabled");
        input.value = "";
      }
    }
    function update() {
      preview.replaceChildren();
      for (const image of model.get("previews")) {
        const figure = document.createElement("figure");
        const img = document.createElement("img");
        img.src = image.url;
        img.alt = image.name;
        const caption = document.createElement("figcaption");
        caption.textContent = `${image.name} · ${image.width} × ${image.height} `;
        const remove = document.createElement("button");
        remove.textContent = "Remove";
        remove.type = "button";
        remove.setAttribute("aria-label", `Remove ${image.name}`);
        remove.disabled = model.get("disabled");
        remove.onclick = () => model.send({event:"remove", id:image.id, revision:model.get("revision")});
        caption.append(remove);
        figure.append(img, caption);
        preview.append(figure);
      }
      browse.disabled = model.get("disabled") || reading;
      error.textContent = model.get("error");
    }
    function drag(event) {
      if (!owns(event)) return;
      if ([...(event.dataTransfer?.types || [])].includes("Files")) {
        event.preventDefault();
        event.stopPropagation();
        zone.classList.toggle("dragging", !model.get("disabled"));
      }
    }
    function leave(event) {
      if (!event || owns(event)) zone.classList.remove("dragging");
    }
    function drop(event) {
      if (!owns(event)) return;
      if (!event.dataTransfer?.files.length) return;
      event.preventDefault();
      event.stopPropagation();
      leave();
      upload(event.dataTransfer.files);
    }
    function paste(event) {
      if (!owns(event)) return;
      const files = [...(event.clipboardData?.files || [])].filter(f => f.type.startsWith("image/"));
      if (!files.length) return; // Ordinary text paste keeps its normal behavior.
      event.preventDefault();
      event.stopPropagation();
      upload(files);
    }
    function disabledChanged() { generation++; update(); }
    browse.onclick = () => input.click();
    input.onchange = () => upload(input.files);
    document.addEventListener("dragover", drag, true);
    document.addEventListener("dragleave", leave, true);
    document.addEventListener("drop", drop, true);
    document.addEventListener("paste", paste, true);
    model.on("change:previews", update);
    model.on("change:error", update);
    model.on("change:disabled", disabledChanged);
    model.on("change:revision", disabledChanged);
    update();
    return () => {
      closed = true;
      document.removeEventListener("dragover", drag, true);
      document.removeEventListener("dragleave", leave, true);
      document.removeEventListener("drop", drop, true);
      document.removeEventListener("paste", paste, true);
      model.off("change:previews", update);
      model.off("change:error", update);
      model.off("change:disabled", disabledChanged);
      model.off("change:revision", disabledChanged);
    };
  }
};
