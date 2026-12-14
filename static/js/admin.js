(() => {
  "use strict";

  const API = "/api/admin/articles";
  const LIMITS = { title: [3, 120], description: [20, 300] };

  const form = document.getElementById("article-form");
  const formTitle = document.getElementById("form-title");
  const submitBtn = document.getElementById("submit-btn");
  const cancelBtn = document.getElementById("cancel-btn");
  const list = document.getElementById("article-list");
  const empty = document.getElementById("empty");
  const count = document.getElementById("count");
  const categoryList = document.getElementById("category-list");
  const imagePreview = document.getElementById("image-preview");
  const imageHint = document.getElementById("image-hint");
  const previewMedia = document.getElementById("preview-media");
  const removePreviewWrap = document.getElementById("remove-preview-wrap");
  const slugHint = document.getElementById("slug-hint");
  const toast = document.getElementById("toast");

  let articles = [];
  let editingId = null;
  let toastTimer = null;

  // ---------- helpers ----------

  const el = (tag, props = {}, children = []) => {
    const node = Object.assign(document.createElement(tag), props);
    for (const c of [].concat(children)) node.append(c);
    return node;
  };

  // Thumbnails keep the same file name when replaced; bust the browser cache.
  const withVersion = (url, a) => (url && url.startsWith("/static/") ? `${url}?v=${encodeURIComponent(a.updated_at)}` : url);

  const formatDate = (iso) =>
    iso ? new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "";

  function showToast(message, kind = "", details = []) {
    toast.className = `toast ${kind}`;
    toast.replaceChildren(el("strong", { textContent: message }));
    if (details.length) toast.append(el("ul", {}, details.map((d) => el("li", { textContent: d }))));
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (toast.hidden = true), details.length ? 7000 : 3500);
  }

  function clearErrors() {
    form.querySelectorAll("[data-error-for]").forEach((p) => (p.textContent = ""));
    form.querySelectorAll(".field.invalid").forEach((f) => f.classList.remove("invalid"));
  }

  function showErrors(errors) {
    for (const [field, msg] of Object.entries(errors)) {
      const slot = form.querySelector(`[data-error-for="${field}"]`) || form.querySelector('[data-error-for="form"]');
      slot.textContent = msg;
      const wrap = slot.closest(".field");
      if (wrap) wrap.classList.add("invalid");
    }
    // Focus the first invalid field in page order (the server's JSON keys are sorted alphabetically).
    const first = form.querySelector(".field.invalid input, .field.invalid textarea");
    if (first) first.focus();
    else form.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function updateCounter(name) {
    const input = form.elements[name];
    const counter = form.querySelector(`.counter[data-for="${name}"]`);
    const len = input.value.trim().length;
    const [lo, hi] = LIMITS[name];
    counter.textContent = `${len}/${hi}`;
    counter.classList.toggle("over", len > 0 && (len < lo || len > hi));
  }

  function setMedia(container, url, isVideo) {
    container.replaceChildren();
    if (!url) return;
    container.append(isVideo ? el("video", { src: url, muted: true, loop: true, autoplay: true, playsInline: true }) : el("img", { src: url, alt: "" }));
  }

  // ---------- list ----------

  async function loadArticles() {
    const res = await fetch(API);
    articles = await res.json();
    renderList();
    renderCategories();
  }

  function renderCategories() {
    const cats = [...new Set(articles.map((a) => a.category))].sort((a, b) => a.localeCompare(b));
    categoryList.replaceChildren(...cats.map((c) => el("option", { value: c })));
  }

  function renderList() {
    count.textContent = articles.length ? `(${articles.length})` : "";
    empty.hidden = articles.length > 0;
    list.replaceChildren(...articles.map(renderItem));
  }

  function renderItem(a) {
    const meta = el("div", { className: "meta" }, [
      el("span", { className: `pill ${a.status}`, textContent: a.status }),
      el("span", { textContent: a.category }),
      el("span", { textContent: a.published_at ? `published ${formatDate(a.published_at)}` : `created ${formatDate(a.created_at)}` }),
      el("span", { textContent: `#${a.slug}` }),
    ]);

    const editBtn = el("button", { type: "button", className: "btn small", textContent: "Edit" });
    editBtn.addEventListener("click", () => startEdit(a.id));

    const delBtn = el("button", { type: "button", className: "btn small danger", textContent: "Delete" });
    twoStep(delBtn, "Delete", "Confirm delete?", () => deleteArticle(a));

    const actions = [editBtn, delBtn];
    if (a.status === "published") {
      if (a.newsletter_sent_at) {
        meta.append(el("span", { className: "pill emailed", textContent: `emailed ${formatDate(a.newsletter_sent_at)}` }));
      } else {
        const testBtn = el("button", { type: "button", className: "btn small", textContent: "Send test" });
        testBtn.addEventListener("click", () => newsletterAction(a, "test", testBtn));
        const sendBtn = el("button", { type: "button", className: "btn small send", textContent: "Email subscribers" });
        twoStep(sendBtn, "Email subscribers", "Confirm: email everyone?", () => newsletterAction(a, "send", sendBtn));
        actions.push(testBtn, sendBtn);
      }
    }

    const item = el("li", { className: "article-item" + (a.id === editingId ? " editing" : "") }, [
      el("img", { src: withVersion(a.thumbnail, a), alt: "", loading: "lazy" }),
      el("div", {}, [el("h3", { textContent: a.title }), meta, el("div", { className: "item-actions" }, actions)]),
    ]);
    return item;
  }

  // Two-step confirm instead of a browser confirm() popup.
  function twoStep(btn, label, confirmLabel, action) {
    let armed = null;
    btn.addEventListener("click", async () => {
      if (!armed) {
        btn.textContent = confirmLabel;
        btn.classList.add("confirm");
        armed = setTimeout(() => {
          armed = null;
          btn.textContent = label;
          btn.classList.remove("confirm");
        }, 4000);
        return;
      }
      clearTimeout(armed);
      btn.disabled = true;
      await action();
    });
  }

  async function newsletterAction(a, kind, btn) {
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = kind === "test" ? "Sending test…" : "Checking site & sending…";
    try {
      const res = await fetch(`${API}/${a.id}/newsletter/${kind}`, { method: "POST" });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
      const message = kind === "test" ? `Test sent to ${body.sent_to}` : `Emailed "${a.title}" to subscribers`;
      showToast(message, (body.warnings || []).length ? "warn" : "", body.warnings || []);
    } catch (err) {
      showToast(kind === "test" ? "Test email failed" : "Not sent", "error", [err.message]);
    }
    await loadArticles();
    btn.disabled = false;
    btn.textContent = label;
  }

  async function deleteArticle(a) {
    try {
      const res = await fetch(`${API}/${a.id}`, { method: "DELETE" });
      if (!res.ok) throw new Error((await res.json()).error || `HTTP ${res.status}`);
      if (editingId === a.id) resetForm();
      showToast(`Deleted "${a.title}"`);
    } catch (err) {
      showToast("Delete failed", "error", [err.message]);
    }
    await loadArticles();
  }

  // ---------- form ----------

  function resetForm() {
    editingId = null;
    form.reset();
    clearErrors();
    formTitle.textContent = "New article";
    submitBtn.textContent = "Create article";
    cancelBtn.hidden = true;
    removePreviewWrap.hidden = true;
    slugHint.hidden = true;
    imagePreview.hidden = true;
    imagePreview.removeAttribute("src");
    imageHint.textContent = "No image → uses the page's og:image, else a placeholder.";
    previewMedia.replaceChildren();
    updateCounter("title");
    updateCounter("description");
    renderList();
  }

  async function startEdit(id) {
    const res = await fetch(`${API}/${id}`);
    if (!res.ok) {
      showToast("Could not load article", "error");
      return loadArticles();
    }
    const a = await res.json();
    resetForm();
    editingId = a.id;

    form.elements.title.value = a.title;
    form.elements.description.value = a.description;
    form.elements.github_url.value = a.github_url;
    form.elements.category.value = a.category;
    form.elements.tags.value = a.tags.join(", ");
    form.querySelector(`input[name="status"][value="${a.status}"]`).checked = true;

    imagePreview.src = withVersion(a.thumbnail, a);
    imagePreview.hidden = false;
    imageHint.textContent = `Current: ${a.thumbnail_source}. Choose a file to replace it.`;
    if (a.preview) {
      setMedia(previewMedia, withVersion(a.preview, a), /\.(mp4|webm)$/i.test(a.preview));
      removePreviewWrap.hidden = false;
    }
    slugHint.textContent = a.published_at
      ? `Link: #${a.slug} (fixed, this article has been published)`
      : `Link: #${a.slug} (follows the title until first published)`;
    slugHint.hidden = false;

    formTitle.textContent = `Edit article #${a.id}`;
    submitBtn.textContent = "Save changes";
    cancelBtn.hidden = false;
    updateCounter("title");
    updateCounter("description");
    renderList();
    form.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearErrors();
    const data = new FormData(form);
    if (editingId === null) data.delete("remove_preview");

    submitBtn.disabled = true;
    const label = submitBtn.textContent;
    submitBtn.textContent = "Checking link…";
    try {
      const res = await fetch(editingId === null ? API : `${API}/${editingId}`, {
        method: editingId === null ? "POST" : "PUT",
        body: data,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        showErrors(body.errors || { form: body.error || `Request failed (HTTP ${res.status})` });
        return;
      }
      const verb = editingId === null ? "Created" : "Saved";
      const warnings = body.warnings || [];
      showToast(`${verb} "${body.article.title}"`, warnings.length ? "warn" : "", warnings);
      resetForm();
      await loadArticles();
    } catch (err) {
      showErrors({ form: "Could not reach the server. Is Flask running?" });
    } finally {
      submitBtn.disabled = false;
      if (submitBtn.textContent === "Checking link…") submitBtn.textContent = label;
    }
  });

  cancelBtn.addEventListener("click", resetForm);

  ["title", "description"].forEach((name) => form.elements[name].addEventListener("input", () => updateCounter(name)));

  form.elements.image.addEventListener("change", () => {
    const file = form.elements.image.files[0];
    if (file) {
      imagePreview.src = URL.createObjectURL(file);
      imagePreview.hidden = false;
    }
  });

  form.elements.preview.addEventListener("change", () => {
    const file = form.elements.preview.files[0];
    if (file) setMedia(previewMedia, URL.createObjectURL(file), /^video\//.test(file.type));
  });

  updateCounter("title");
  updateCounter("description");
  loadArticles().catch(() => showToast("Could not load articles", "error"));
})();
