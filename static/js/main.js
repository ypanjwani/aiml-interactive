(() => {
  "use strict";

  const dataEl = document.getElementById("articles-data");
  const articles = dataEl ? JSON.parse(dataEl.textContent) : [];
  if (!articles.length) return;

  const $ = (id) => document.getElementById(id);
  const bySlug = new Map(articles.map((a) => [a.slug, a]));
  const homeTitle = document.body.dataset.homeTitle;
  const siteName = document.body.dataset.siteName;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const el = (tag, props = {}, children = []) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...[].concat(children));
    return node;
  };

  // ================= Category filter =================

  const cards = [...document.querySelectorAll(".card")];
  const chipsEl = $("category-chips");
  const categories = [...new Set(articles.map((a) => a.category).filter(Boolean))].sort((x, y) => x.localeCompare(y));
  let category = null;

  const countIn = (c) => articles.filter((a) => a.category === c).length;

  function chip(label, count, pressed, onClick) {
    const b = el("button", { type: "button", className: "chip" }, [label, el("span", { className: "n", textContent: count })]);
    b.setAttribute("aria-pressed", String(pressed));
    b.addEventListener("click", onClick);
    return b;
  }

  function renderChips() {
    chipsEl.replaceChildren(
      chip("All", articles.length, !category, () => setCategory(null)),
      ...categories.map((c) => chip(c, countIn(c), category === c, () => setCategory(category === c ? null : c)))
    );
  }

  function applyFilter() {
    let shown = 0;
    for (const card of cards) {
      const ok = !category || card.dataset.category === category;
      card.hidden = !ok;
      if (ok) {
        card.style.setProperty("--i", shown++);
        // Replay the entrance animation for cards that come back into view.
        card.style.animation = "none";
        void card.offsetWidth;
        card.style.animation = "";
      }
    }
  }

  function setCategory(c) {
    category = c;
    renderChips();
    applyFilter();
    const q = new URLSearchParams(location.search);
    if (c) q.set("category", c); else q.delete("category");
    const search = q.toString() ? `?${q}` : "";
    history.replaceState(history.state, "", location.pathname + search + location.hash);
  }

  if (chipsEl) {
    const fromUrl = new URLSearchParams(location.search).get("category");
    category = categories.includes(fromUrl) ? fromUrl : null;
    renderChips();
    applyFilter();
  }

  // ================= Modal =================

  const modal = $("modal");
  const backdrop = $("backdrop");
  const media = $("modal-media");
  const scroller = modal.querySelector(".modal-scroll");
  const CLOSE_MS = reducedMotion ? 0 : 300;
  let current = null;       // slug shown in the modal
  let isOpen = false;
  let returnFocus = null;   // element to focus when the modal closes
  let closeTimer = null;

  const cardLink = (slug) => document.querySelector(`.card-link[data-slug="${CSS.escape(slug)}"]`);

  // Thumbnail first (instant), then the animated preview fades in once it has loaded.
  function renderMedia(a) {
    const preview = a.preview;
    const isVideo = preview && /\.(mp4|webm)$/i.test(preview);
    media.classList.remove("ready");
    media.style.aspectRatio = "";
    media.replaceChildren(el("img", { src: a.thumbnail, alt: "" }));
    const ready = () => media.classList.add("ready");

    if (!preview) return ready();

    if (isVideo) {
      const v = el("video", { src: preview, poster: a.thumbnail, muted: true, loop: true, playsInline: true, className: "preview" });
      v.setAttribute("aria-label", `Preview of ${a.title}`);
      if (reducedMotion) v.controls = true;
      else v.autoplay = true;
      v.addEventListener("loadeddata", () => { v.classList.add("is-loaded"); ready(); }, { once: true });
      media.append(v);
      return;
    }

    const showGif = () => {
      const img = el("img", { alt: `Animated preview of ${a.title}`, className: "preview" });
      img.addEventListener("load", () => {
        if (current !== a.slug) return;
        // Fit the frame to the GIF's real shape so the whole animation shows.
        if (img.naturalWidth && img.naturalHeight) media.style.aspectRatio = `${img.naturalWidth} / ${img.naturalHeight}`;
        requestAnimationFrame(() => img.classList.add("is-loaded"));
        ready();
      }, { once: true });
      img.addEventListener("error", ready, { once: true });
      img.src = preview;
      media.append(img);
    };

    if (reducedMotion) {
      // Show the still and let the reader opt in to the animation.
      ready();
      const play = el("button", { type: "button", className: "btn-ghost play-preview", textContent: "▶ Play preview" });
      play.addEventListener("click", () => { play.remove(); showGif(); });
      media.append(play);
    } else {
      showGif();
    }
  }

  function fill(a) {
    current = a.slug;
    $("modal-cat").textContent = a.category || "";
    $("modal-title").textContent = a.title;
    $("modal-desc").textContent = a.description;
    $("modal-read").href = a.github_url;
    renderMedia(a);
    document.title = `${a.title} · ${siteName}`;
    scroller.scrollTop = 0;
  }

  function show(slug) {
    const a = bySlug.get(slug);
    if (!a) return hide();
    fill(a);
    if (isOpen) return;
    isOpen = true;

    clearTimeout(closeTimer);
    returnFocus = document.activeElement && document.activeElement !== document.body
      ? document.activeElement
      : cardLink(slug);
    modal.hidden = false;
    backdrop.hidden = false;
    document.body.classList.add("locked");
    // Next frame, so the open transition runs from the hidden state.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      modal.classList.add("open");
      backdrop.classList.add("open");
    }));
    $("modal-close").focus({ preventScroll: true });
  }

  function hide() {
    if (!isOpen) return;
    isOpen = false;
    const slug = current;
    current = null;
    modal.classList.remove("open");
    backdrop.classList.remove("open");
    document.body.classList.remove("locked");
    document.title = homeTitle;
    media.querySelectorAll("video").forEach((v) => v.pause());
    closeTimer = setTimeout(() => {
      modal.hidden = true;
      backdrop.hidden = true;
      media.replaceChildren();
    }, CLOSE_MS);

    const target = (slug && cardLink(slug)) || returnFocus;
    if (target && target.focus) target.focus({ preventScroll: true });
  }

  function step(dir) {
    // Step through the cards currently shown (the selected category).
    const list = cards.filter((c) => !c.hidden).map((c) => c.dataset.slug);
    const i = list.indexOf(current);
    if (i < 0 || list.length < 2) return;
    const next = list[(i + dir + list.length) % list.length];
    // Replace, so stepping through articles doesn't fill the Back history.
    // Keep the entry's state: a direct /#slug arrival must still close without leaving the site.
    history.replaceState(history.state, "", `${location.pathname}${location.search}#${encodeURIComponent(next)}`);
    show(next);
  }

  // ================= URL routing =================
  // #slug opens the modal; Back/Forward move between grid and modal.

  const slugFromHash = () => {
    try { return decodeURIComponent(location.hash.slice(1)); } catch { return ""; }
  };

  function route() {
    const slug = slugFromHash();
    if (slug && bySlug.has(slug)) show(slug);
    else hide();
  }

  function open(slug) {
    if (current === slug) return;
    history.pushState({ modal: true }, "", `${location.pathname}${location.search}#${encodeURIComponent(slug)}`);
    show(slug);
  }

  function close() {
    if (history.state && history.state.modal) {
      history.back(); // popstate -> route() -> hide()
    } else {
      // Arrived directly on /#slug: drop the hash without leaving the site.
      history.replaceState(null, "", location.pathname + location.search);
      hide();
    }
  }

  window.addEventListener("popstate", route);
  window.addEventListener("hashchange", route);

  $("grid").addEventListener("click", (e) => {
    const link = e.target.closest(".card-link");
    if (!link || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; // let new-tab clicks through
    e.preventDefault();
    open(link.dataset.slug);
  });

  $("modal-close").addEventListener("click", close);
  backdrop.addEventListener("click", close);

  document.addEventListener("keydown", (e) => {
    if (!isOpen) return;
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && !(e.target instanceof Element && e.target.closest("video"))) {
      step(e.key === "ArrowLeft" ? -1 : 1);
    } else if (e.key === "Tab") {
      // Keep focus inside the modal while it is open.
      const focusables = [...modal.querySelectorAll("button:not(:disabled), a[href], video[controls]")];
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      else if (!modal.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
    }
  });

  // ================= Start =================

  // /a/<slug> share links: show the normal URL, open that article.
  const shareSlug = document.body.dataset.shareSlug;
  if (shareSlug && bySlug.has(shareSlug)) {
    history.replaceState(null, "", `/${location.search}#${encodeURIComponent(shareSlug)}`);
  }
  route();
})();
