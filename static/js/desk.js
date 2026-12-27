/* UPSC Daily Desk — Theme toggle, native dialogs, date picker trigger, and AJAX actions */
(() => {
  const THEME_KEY = "color-scheme";
  const themeMeta = document.querySelector('meta[name="color-scheme"]');
  const darkMedia = window.matchMedia("(prefers-color-scheme: dark)");
  const liveRegion = document.getElementById("desk-live-region");

  function announce(message) {
    if (!liveRegion || !message) return;
    liveRegion.textContent = "";
    window.setTimeout(() => {
      liveRegion.textContent = message;
    }, 30);
  }

  function getStoredTheme() {
    try {
      return localStorage.getItem(THEME_KEY);
    } catch {
      return null;
    }
  }

  function getResolvedTheme() {
    const stored = getStoredTheme();
    if (stored === "light" || stored === "dark") return stored;
    return darkMedia.matches ? "dark" : "light";
  }

  function applyThemeMeta(value) {
    if (!themeMeta) return;
    themeMeta.content = value === "light" || value === "dark" ? value : "light dark";
  }

  function toggleTheme() {
    const current = getResolvedTheme();
    const target = current === "dark" ? "light" : "dark";
    const systemScheme = darkMedia.matches ? "dark" : "light";
    try {
      if (target === systemScheme) {
        localStorage.removeItem(THEME_KEY);
        applyThemeMeta("light dark");
        announce(`Theme reset to system preference (${systemScheme}).`);
      } else {
        localStorage.setItem(THEME_KEY, target);
        applyThemeMeta(target);
        announce(`Theme switched to ${target} mode.`);
      }
    } catch {
      applyThemeMeta(target === systemScheme ? "light dark" : target);
    }
  }

  document.querySelectorAll(".theme-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", toggleTheme);
  });

  window.addEventListener("storage", (event) => {
    if (event.key === THEME_KEY) {
      applyThemeMeta(event.newValue ?? "light dark");
    }
  });

  // Prevent double-submission on standard POST forms (avoids CSRF token rotation races)
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.matches("[data-note-form]") || form.id === "edit-tags-form") return;
    if ((form.method || "").toLowerCase() !== "post") return;
    if (form.dataset.submitting === "true") {
      event.preventDefault();
      return;
    }
    form.dataset.submitting = "true";
    const submitBtn = form.querySelector("button[type='submit'], input[type='submit']");
    if (submitBtn) {
      submitBtn.disabled = true;
    }
  });

  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    document.querySelectorAll("form[data-submitting='true']").forEach((form) => {
      delete form.dataset.submitting;
      const submitBtn = form.querySelector("button[type='submit'], input[type='submit']");
      if (submitBtn) submitBtn.disabled = false;
    });
  });

  // Fallback for browsers without <dialog closedby="any">
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const isOutside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = isOutside(e, dialog);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (pressedOutside && isOutside(e, dialog)) dialog.close();
      });
    }
  }

  // Modal helpers: Add Link & Daily Summary
  const addLinkTrigger = document.getElementById("open-add-link-modal");
  const addLinkDialog = document.getElementById("add-link-dialog");
  if (addLinkTrigger && addLinkDialog) {
    addLinkTrigger.addEventListener("click", () => addLinkDialog.showModal());
  }

  const summaryTrigger = document.getElementById("open-summary-modal");
  const summaryDialog = document.getElementById("daily-summary-dialog");
  if (summaryTrigger && summaryDialog) {
    summaryTrigger.addEventListener("click", () => summaryDialog.showModal());
  }

  document.querySelectorAll("[data-close-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dlg = btn.closest("dialog");
      if (dlg) dlg.close();
    });
  });

  // Date pill picker trigger (uses showPicker() when supported)
  const datePickerBtn = document.getElementById("date-picker-trigger");
  const dateInput = document.getElementById("digest-date-input");
  if (datePickerBtn && dateInput) {
    datePickerBtn.addEventListener("click", () => {
      if (typeof dateInput.showPicker === "function") {
        dateInput.showPicker();
      } else {
        dateInput.focus();
        dateInput.click();
      }
    });
  }

  function getCsrfToken() {
    const cookieMatch = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (cookieMatch) return decodeURIComponent(cookieMatch[1]);
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : "";
  }

  async function postJson(url, bodyObj) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      body: bodyObj ? JSON.stringify(bodyObj) : "{}",
    });
    if (response.redirected && response.url.includes("/login")) {
      window.location.href = response.url;
      return null;
    }
    if (response.status === 401) {
      window.location.href = "/login/";
      return null;
    }
    const data = await response.json().catch(() => ({ ok: false, error: "Unexpected response" }));
    if (!response.ok || !data.ok) {
      throw new Error(data.error || "Request failed");
    }
    return data;
  }

  function updateSummaryStrip(deltaRead, deltaNotes) {
    const readCountEls = document.querySelectorAll("[data-summary-read-count]");
    const totalCountEl = document.querySelector("[data-summary-total-count]");
    const pctEls = document.querySelectorAll("[data-summary-read-pct]");
    const progressBarEls = document.querySelectorAll("[data-summary-read-bar]");
    const notesCountEls = document.querySelectorAll("[data-summary-notes-count]");

    if (deltaRead !== 0 && readCountEls.length && totalCountEl) {
      const total = parseInt(totalCountEl.textContent, 10) || 0;
      const currentRead = parseInt(readCountEls[0].textContent, 10) || 0;
      const nextRead = Math.max(0, Math.min(total, currentRead + deltaRead));
      const pct = total > 0 ? Math.round((nextRead / total) * 100) : 0;
      readCountEls.forEach((el) => {
        el.textContent = String(nextRead);
      });
      pctEls.forEach((el) => {
        el.textContent = `${pct}%`;
      });
      progressBarEls.forEach((el) => {
        el.style.width = `${pct}%`;
      });
    }

    if (deltaNotes !== 0 && notesCountEls.length) {
      const currentNotes = parseInt(notesCountEls[0].textContent, 10) || 0;
      const nextNotes = Math.max(0, currentNotes + deltaNotes);
      notesCountEls.forEach((el) => {
        el.textContent = String(nextNotes);
      });
    }
  }

  function renderTagPills(card, tags) {
    const container = card.querySelector("[data-tags-container]");
    if (!container) return;
    container.innerHTML = "";
    const baseDigestUrl = container.dataset.tagBaseUrl || "/";
    if (!tags || tags.length === 0) {
      const emptySpan = document.createElement("span");
      emptySpan.className = "text-xs text-muted";
      emptySpan.textContent = "General";
      container.appendChild(emptySpan);
      return;
    }
    tags.forEach((tag, idx) => {
      if (idx > 0) {
        const dot = document.createElement("span");
        dot.className = "text-muted";
        dot.textContent = "·";
        container.appendChild(dot);
      }
      const link = document.createElement("a");
      const sep = baseDigestUrl.includes("?") ? "&" : "?";
      link.href = `${baseDigestUrl}${sep}tag=${encodeURIComponent(tag)}`;
      link.className = "text-xs font-medium text-muted hover:text-blue-500 desk-focus rounded";
      link.textContent = tag;
      container.appendChild(link);
    });
  }

  // Toggle Read
  document.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-action='toggle-read']");
    if (!btn) return;
    const card = btn.closest(".article-card");
    const url = btn.dataset.url;
    if (!card || !url) return;

    btn.disabled = true;
    try {
      const wasRead = card.dataset.read === "true";
      const data = await postJson(url);
      if (!data) return;
      card.dataset.read = data.is_read ? "true" : "false";
      btn.setAttribute("aria-pressed", data.is_read ? "true" : "false");
      btn.querySelector("[data-label]").textContent = data.is_read ? "Read" : "Mark Read";
      btn.classList.toggle("is-active", data.is_read);
      if (wasRead !== data.is_read) {
        updateSummaryStrip(data.is_read ? 1 : -1, 0);
      }
      announce(data.is_read ? "Article marked as read." : "Article marked as unread.");
    } catch (err) {
      announce(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  // Toggle Bookmark
  document.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-action='toggle-bookmark']");
    if (!btn) return;
    const card = btn.closest(".article-card");
    const url = btn.dataset.url;
    if (!card || !url) return;

    btn.disabled = true;
    try {
      const data = await postJson(url);
      if (!data) return;
      card.dataset.bookmarked = data.is_bookmarked ? "true" : "false";
      btn.setAttribute("aria-pressed", data.is_bookmarked ? "true" : "false");
      btn.querySelector("[data-label]").textContent = data.is_bookmarked ? "Bookmarked" : "Bookmark";
      btn.classList.toggle("is-active", data.is_bookmarked);
      announce(data.is_bookmarked ? "Added to Revision Vault." : "Removed from Revision Vault.");
    } catch (err) {
      announce(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  // Edit Tags modal
  const editTagsDialog = document.getElementById("edit-tags-dialog");
  const editTagsForm = document.getElementById("edit-tags-form");
  let activeTagCard = null;
  let activeTagUrl = "";

  document.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-action='open-edit-tags']");
    if (!btn || !editTagsDialog || !editTagsForm) return;
    activeTagCard = btn.closest(".article-card");
    activeTagUrl = btn.dataset.url || "";
    const currentTags = JSON.parse(activeTagCard?.dataset.tags || "[]");
    const titleEl = document.getElementById("edit-tags-article-title");
    if (titleEl) {
      titleEl.textContent = activeTagCard?.dataset.title || "";
    }
    editTagsForm.querySelectorAll("input[name='gs_tags']").forEach((checkbox) => {
      checkbox.checked = currentTags.includes(checkbox.value);
    });
    editTagsDialog.showModal();
  });

  if (editTagsForm && editTagsDialog) {
    editTagsForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!activeTagCard || !activeTagUrl) return;
      const selected = Array.from(
        editTagsForm.querySelectorAll("input[name='gs_tags']:checked")
      ).map((cb) => cb.value);
      const submitBtn = editTagsForm.querySelector("button[type='submit']");
      if (submitBtn) submitBtn.disabled = true;
      try {
        const data = await postJson(activeTagUrl, { gs_tags: selected });
        if (!data) return;
        activeTagCard.dataset.tags = JSON.stringify(data.gs_tags);
        renderTagPills(activeTagCard, data.gs_tags);
        editTagsDialog.close();
        announce("GS tags updated.");
      } catch (err) {
        announce(err.message);
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }

  // Group Notes: Add Note AJAX
  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-note-form]");
    if (!form) return;
    event.preventDefault();
    const card = form.closest(".article-card");
    const url = form.action;
    const typeSelect = form.querySelector("select[name='note_type']");
    const bodyInput = form.querySelector("textarea[name='body']");
    const errorEl = form.querySelector("[data-note-error]");
    const submitBtn = form.querySelector("button[type='submit']");

    const noteType = typeSelect ? typeSelect.value : "PRELIMS";
    const body = bodyInput ? bodyInput.value.trim() : "";
    if (!body) {
      if (errorEl) {
        errorEl.textContent = "Write a brief note before posting.";
        errorEl.classList.remove("hidden");
      }
      bodyInput?.focus();
      return;
    }

    if (errorEl) errorEl.classList.add("hidden");
    if (submitBtn) submitBtn.disabled = true;

    try {
      const data = await postJson(url, { note_type: noteType, body });
      if (!data) return;
      const list = card.querySelector("[data-notes-list]");
      const emptyMsg = card.querySelector("[data-notes-empty]");
      if (emptyMsg) emptyMsg.remove();

      if (list) {
        const li = document.createElement("li");
        li.className = "p-2.5 rounded-lg surface-subtle text-sm space-y-1";
        li.dataset.noteId = String(data.note.id);

        const header = document.createElement("div");
        header.className = "flex items-center justify-between gap-2 text-xs text-muted";

        const left = document.createElement("div");
        left.className = "flex items-center gap-2";

        const badge = document.createElement("span");
        badge.className = "px-1.5 py-0.5 rounded font-semibold uppercase tracking-wide bg-blue-600/15 text-blue-600 dark:text-blue-300";
        badge.textContent = data.note.note_type_label;

        const author = document.createElement("span");
        author.className = "font-medium";
        author.textContent = data.note.author;

        const timeSpan = document.createElement("span");
        timeSpan.textContent = data.note.created_at;

        left.append(badge, author, timeSpan);
        header.appendChild(left);

        if (data.note.can_delete) {
          const delBtn = document.createElement("button");
          delBtn.type = "button";
          delBtn.dataset.action = "delete-note";
          delBtn.dataset.url = `/api/notes/${data.note.id}/delete/`;
          delBtn.className = "text-xs text-rose-500 hover:underline desk-focus";
          delBtn.textContent = "Delete";
          header.appendChild(delBtn);
        }

        const p = document.createElement("p");
        p.className = "whitespace-pre-line leading-relaxed";
        p.textContent = data.note.body;

        li.append(header, p);
        list.appendChild(li);
      }

      const countSpan = card.querySelector("[data-notes-count]");
      if (countSpan) countSpan.textContent = String(data.note_count);
      if (bodyInput) bodyInput.value = "";
      updateSummaryStrip(0, 1);
      announce("Group note posted.");
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err.message;
        errorEl.classList.remove("hidden");
      }
      announce(err.message);
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  // Group Notes: Delete Note AJAX
  document.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-action='delete-note']");
    if (!btn) return;
    const card = btn.closest(".article-card");
    const noteItem = btn.closest("li[data-note-id]");
    const url = btn.dataset.url;
    if (!card || !noteItem || !url) return;

    btn.disabled = true;
    try {
      const data = await postJson(url);
      if (!data) return;
      noteItem.remove();
      const countSpan = card.querySelector("[data-notes-count]");
      if (countSpan) countSpan.textContent = String(data.note_count);
      updateSummaryStrip(0, -1);
      announce("Group note deleted.");
    } catch (err) {
      announce(err.message);
      btn.disabled = false;
    }
  });
})();
