(() => {
  const IMAGE_EXTS = new Set([".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff"]);
  const HIGHLIGHT_MAX_BYTES = 120_000;

  const SNIPPETS = {
    list: `\n\\begin{itemize}\n  \\item First item\n  \\item Second item\n\\end{itemize}\n`,
    link: `\\href{https://example.org}{link text}`,
    ref: `~\\ref{fig:example}`,
    figure: `\n\\begin{figure}[htbp]\n  \\centering\n  \\includegraphics[width=0.85\\linewidth]{figures/example.pdf}\n  \\caption{Describe your figure clearly here.}\n  \\label{fig:example}\n\\end{figure}\n`,
    table: `\n\\begin{table}[htbp]\n  \\centering\n  \\caption{Example results summary.}\n  \\label{tab:example}\n  \\begin{tabular}{lccc}\n    \\toprule\n    Model & Metric A & Metric B & Time (s) \\\\\n    \\midrule\n    Baseline & 0.812 & 0.774 & 1.40 \\\\\n    Proposed & \\textbf{0.894} & \\textbf{0.851} & \\textbf{0.62} \\\\\n    \\bottomrule\n  \\end{tabular}\n\\end{table}\n`,
    chart: `\n% Add \\usepackage{pgfplots} and \\pgfplotsset{compat=1.18} in preamble\n\\begin{figure}[htbp]\n  \\centering\n  \\begin{tikzpicture}\n    \\begin{axis}[\n      width=0.82\\linewidth, height=6cm,\n      xlabel={Epoch}, ylabel={Loss},\n      grid=both, legend pos=north east\n    ]\n      \\addplot+[thick] coordinates {(1,0.92) (2,0.58) (3,0.34) (4,0.22)};\n      \\addlegendentry{Train}\n    \\end{axis}\n  \\end{tikzpicture}\n  \\caption{Vector chart rendered with PGFPlots.}\n  \\label{fig:chart}\n\\end{figure}\n`,
    equation: `\n\\begin{equation}\n  E = mc^2\n  \\label{eq:example}\n\\end{equation}\n`,
  };

  const bufKey = (proj, rel) => `${proj || ''}::${String(rel || '').replace(/^\.\//, '')}`;
  const state = {
    project: null,
    activeFile: null,
    openTabs: [],
    dirtyFiles: new Set(),
    tabBuffers: {},
    fileVersions: {},
    tree: [],
    includes: [],
    inputs: [],
    selectedIncludeOnly: new Set(),
    lastFixes: [],
    lastDiags: [],
    lastLogTail: "",
    lastFix: null,
    shareToken: new URLSearchParams(window.location.search).get("share") || "",
    role: "owner",
    clientId: localStorage.getItem("tf_client_id") || (() => { const id = "c_" + Math.random().toString(36).slice(2, 10); localStorage.setItem("tf_client_id", id); return id; })(),
    userName: localStorage.getItem("tf_user_name") || "Editor",
    userColor: localStorage.getItem("tf_user_color") || "#3b82f6",
    blameVisible: false,
    blameLines: [],
    locks: {},
    comments: [],
    shares: [],
    presence: [],
    sse: null,
    bibCache: [],
    projectDetails: [],
    templates: [],
    tplCategory: "All",
    viewMode: "list",
    homeFilter: "all", // "all" | "pinned" | "archived"
    pFilter: "all",
    showAllProjects: false,
    tplQuery: "",
  };

  const $ = (id) => document.getElementById(id);

  // Toast notifications (replaces alert)
  function toast(msg, kind = "info", actionLabel = null, onAction = null) {
    const host = $("toastHost");
    const textKey = String(msg);
    for (const existing of host.querySelectorAll(".toast")) {
      if (existing.dataset.msgKey === textKey) existing.remove();
    }
    const el = document.createElement("div");
    el.dataset.msgKey = textKey;
    el.className = `toast ${kind}`;
    const span = document.createElement("span");
    span.textContent = String(msg);
    el.appendChild(span);
    if (actionLabel && typeof onAction === "function") {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "toast-action";
      btn.textContent = actionLabel;
      btn.addEventListener("click", async () => { el.remove(); await onAction(); });
      el.appendChild(btn);
    }
    host.appendChild(el);
    el.title = "Click to dismiss";
    el.style.cursor = "pointer";
    el.addEventListener("click", () => el.remove());
    const ttl = kind === "err" ? 7500 : (actionLabel ? 6500 : 3500);
    setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 220); }, ttl);
  }

  // Custom modal dialogs (replaces prompt & confirm completely)
  function showDialog({ title, message = "", mode = "confirm", defaultValue = "", okText = "OK" }) {
    return new Promise((resolve) => {
      const backdrop = $("appDialogBackdrop");
      const titleEl = $("appDialogTitle");
      const msgEl = $("appDialogMessage");
      const inputEl = $("appDialogInput");
      const errEl = $("appDialogError");
      const okBtn = $("appDialogOk");
      const cancelBtn = $("appDialogCancel");

      titleEl.textContent = title;
      msgEl.textContent = message;
      errEl.classList.add("hidden");
      okBtn.textContent = okText;

      if (mode === "prompt") {
        inputEl.classList.remove("hidden");
        inputEl.value = defaultValue;
      } else {
        inputEl.classList.add("hidden");
      }

      backdrop.classList.remove("hidden");
      if (mode === "prompt") setTimeout(() => { inputEl.focus(); inputEl.select(); }, 20);
      else setTimeout(() => okBtn.focus(), 20);

      const cleanup = (val) => {
        backdrop.classList.add("hidden");
        okBtn.removeEventListener("click", onOk);
        cancelBtn.removeEventListener("click", onCancel);
        inputEl.removeEventListener("keydown", onKey);
        backdrop.removeEventListener("click", onBack);
        resolve(val);
      };
      const onOk = () => {
        if (mode === "prompt") {
          const v = inputEl.value.trim();
          if (!v) { errEl.textContent = "Please enter a value."; errEl.classList.remove("hidden"); return; }
          cleanup(v);
        } else {
          cleanup(true);
        }
      };
      const onCancel = () => cleanup(mode === "prompt" ? null : false);
      const onKey = (e) => {
        if (e.key === "Enter") { e.preventDefault(); onOk(); }
        else if (e.key === "Escape") { e.preventDefault(); onCancel(); }
      };
      const onBack = (e) => { if (e.target === backdrop) onCancel(); };

      okBtn.addEventListener("click", onOk);
      cancelBtn.addEventListener("click", onCancel);
      inputEl.addEventListener("keydown", onKey);
      backdrop.addEventListener("click", onBack);
    });
  }
  const uiPrompt = (title, defaultValue = "", message = "") =>
    showDialog({ title, message, mode: "prompt", defaultValue, okText: "Confirm" });
  const uiConfirm = (title, message = "", okText = "Confirm") =>
    showDialog({ title, message, mode: "confirm", okText });

  const homeView = $("homeView");
  const editorShell = $("editorShell");
  const projectGrid = $("projectGrid");
  const quickTemplateRow = $("quickTemplateRow");
  const templateGrid = $("templateGrid");
  const tplCategoryChips = $("tplCategoryChips");
  const homeSearch = $("homeSearch");
  const homeSort = $("homeSort");
  const newProjTemplate = $("newProjTemplate");
  const modalBackdrop = $("modalBackdrop");

  const projectSelect = $("projectSelect");
  const engineSelect = $("engineSelect");
  const chkShellEscape = $("chkShellEscape");
  const chkAutoCompile = $("chkAutoCompile");
  const btnExport = $("btnExport");
  const btnCleanCache = $("btnCleanCache");
  const btnCompile = $("btnCompile");
  const btnSave = $("btnSave");
  const fileFilter = $("fileFilter");
  const fileTree = $("fileTree");
  const draftBody = $("draftBody");
  const outlineList = $("outlineList");
  const bibFilter = $("bibFilter");
  const bibList = $("bibList");
  const historyList = $("historyList");
  const tabBar = $("tabBar");
  const findBar = $("findBar");
  const findInput = $("findInput");
  const replaceInput = $("replaceInput");
  const editorWrap = $("editorWrap");
  const lineNums = $("lineNums");
  const highlightLayer = $("highlightLayer");
  const editor = $("editor");
  const imagePreview = $("imagePreview");
  const previewImg = $("previewImg");
  const previewDims = $("previewDims");
  const pdfAssetPreview = $("pdfAssetPreview");
  const pdfAssetFrame = $("pdfAssetFrame");
  const csvPreview = $("csvPreview");
  const diagDrawer = $("diagDrawer");
  const btnToggleDiag = $("btnToggleDiag");
  const diagCount = $("diagCount");
  const fixCount = $("fixCount");
  const diagList = $("diagList");
  const fixList = $("fixList");
  const logView = $("logView");
  const pdfFrame = $("pdfFrame");
  const pdfBanner = $("pdfBanner");
  const pdfNote = $("pdfNote");
  const statusDot = $("statusDot");
  const statusText = $("statusText");
  const statusShell = $("statusShell");
  const statusWords = $("statusWords");
  const statusCursor = $("statusCursor");
  const statusSize = $("statusSize");
  const statusBuildTime = $("statusBuildTime");

  function fmtBytes(n) {
    if (!n) return "0 B";
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function thumbClass(kind) {
    const k = (kind || "").toLowerCase();
    if (["article", "report", "thesis", "book", "beamer", "tikzposter", "poster", "cv", "letter", "magazine", "standalone", "tikz_chart"].includes(k)) {
      return `thumb-${k}`;
    }
    return "thumb-default";
  }

  function docThumbHtml(kind, badgeText, pinHtml = "") {
    return `<div class="doc-thumb ${thumbClass(kind)}">
      ${pinHtml}
      <span class="t-badge">${escapeHtml(badgeText || kind || "tex")}</span>
      <div class="t-bar w60"></div>
      <div class="t-bar w85"></div>
      <div class="t-bar w45"></div>
    </div>`;
  }

  function highlightTeX(src) {
    let out = escapeHtml(src);
    out = out.replace(/(^|\n)([^\n]*?)((?:^|[^\\])%[^\n]*)/g, (_, nl, pre, cmt) => `${nl}${pre}<span class="tok-cmt">${cmt}</span>`);
    out = out.replace(/\\(begin|end)\{([^}]+)\}/g, '<span class="tok-env">\\$1{$2}</span>');
    out = out.replace(/\\[A-Za-z@]+/g, '<span class="tok-cmd">$&</span>');
    out = out.replace(/\$([^$\n]{1,120})\$/g, '<span class="tok-math">$$$1$$</span>');
    return out + "\n";
  }

  function syncEditorVisuals() {
    const val = editor.value;
    const count = val.split("\n").length || 1;
    let nums = "";
    for (let i = 1; i <= count; i++) nums += i + "\n";
    lineNums.textContent = nums;

    if (val.length <= HIGHLIGHT_MAX_BYTES && state.activeFile && state.activeFile.endsWith(".tex")) {
      editor.classList.remove("plain-mode");
      highlightLayer.classList.remove("hidden");
      highlightLayer.innerHTML = highlightTeX(val);
    } else {
      editor.classList.add("plain-mode");
      highlightLayer.classList.add("hidden");
    }
    statusSize.textContent = fmtBytes(val.length);
    updateCursor();
  }

  function updateCursor() {
    const pos = editor.selectionStart || 0;
    const lines = editor.value.slice(0, pos).split("\n");
    statusCursor.textContent = `Ln ${lines.length}, Col ${lines[lines.length - 1].length + 1}`;
  }

  function applyFontSize(sz) {
    const px = Number(sz) || 12.5;
    const v = `${px}px`;
    const lh = `${Math.round(px * 1.6)}px`;
    editor.style.fontSize = v;
    highlightLayer.style.fontSize = v;
    lineNums.style.fontSize = v;
    editor.style.lineHeight = lh;
    highlightLayer.style.lineHeight = lh;
    lineNums.style.lineHeight = lh;
    const bg = $("blameGutter");
    if (bg) bg.style.lineHeight = lh;
    $("fontSizeVal").textContent = String(sz);
  }
  const savedFont = localStorage.getItem("texfast_font_size");
  if (savedFont) { $("rngFontSize").value = savedFont; applyFontSize(savedFont); }

  function setStatus(text, cls = "") {
    statusText.textContent = text;
    statusDot.className = "sdot" + (cls ? " " + cls : "");
  }

  function toggleTheme() {
    const html = document.documentElement;
    const next = html.dataset.theme === "dark" ? "light" : "dark";
    html.dataset.theme = next;
    localStorage.setItem("texfast_theme", next);
  }
  const savedTheme = localStorage.getItem("texfast_theme");
  if (savedTheme) document.documentElement.dataset.theme = savedTheme;

  async function api(url, opts = {}) {
    if (state.shareToken) {
      opts.headers = Object.assign({}, opts.headers || {}, { "X-Share-Token": state.shareToken });
    }
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  // Wrap selection or insert snippet
  function replaceRangeUndoable(start, end, replacement) {
    editor.focus();
    editor.setSelectionRange(start, end);
    if (document.execCommand && document.execCommand("insertText", false, replacement)) {
      return;
    }
    editor.setRangeText(replacement, start, end, "end");
  }

  function wrapSelection(prefix, suffix, placeholder = "") {
    if (!state.activeFile || editorWrap.classList.contains("hidden")) return;
    const s = editor.selectionStart;
    const e = editor.selectionEnd;
    const sel = editor.value.slice(s, e) || placeholder;
    replaceRangeUndoable(s, e, prefix + sel + suffix);
    editor.selectionStart = s + prefix.length;
    editor.selectionEnd = s + prefix.length + sel.length;
    state.dirtyFiles.add(state.activeFile);
    renderTabs(); syncEditorVisuals(); editor.focus();
  }

  function toggleComment() {
    if (!state.activeFile || editorWrap.classList.contains("hidden")) return;
    const s = editor.selectionStart;
    const e = editor.selectionEnd;
    const val = editor.value;
    const lineStart = val.lastIndexOf("\n", s - 1) + 1;
    let lineEnd = val.indexOf("\n", e);
    if (lineEnd === -1) lineEnd = val.length;
    const block = val.slice(lineStart, lineEnd).split("\n");
    const allCommented = block.every((l) => l.trimStart().startsWith("%"));
    const next = block.map((l) => {
      if (allCommented) return l.replace(/^(\s*)%\s?/, "$1");
      return "% " + l;
    }).join("\n");
    replaceRangeUndoable(lineStart, lineEnd, next);
    editor.selectionStart = lineStart;
    editor.selectionEnd = lineStart + next.length;
    state.dirtyFiles.add(state.activeFile);
    renderTabs(); syncEditorVisuals(); editor.focus();
  }

  function insertAtCursor(snippet) {
    if (!state.activeFile || editorWrap.classList.contains("hidden")) return;
    const s = editor.selectionStart;
    const e = editor.selectionEnd;
    replaceRangeUndoable(s, e, snippet);
    editor.selectionStart = editor.selectionEnd = s + snippet.length;
    state.dirtyFiles.add(state.activeFile);
    renderTabs(); syncEditorVisuals(); editor.focus();
  }

  // =========================================================
  // HOME DASHBOARD
  // =========================================================
  function showHome() {
    if (state.sse) { state.sse.close(); state.sse = null; }
    editorShell.classList.add("hidden");
    homeView.classList.remove("hidden");
    refreshHome().catch((err) => toast(err.message, "err"));
  }
  function showEditor() {
    homeView.classList.add("hidden");
    editorShell.classList.remove("hidden");
  }

  function switchHomeNav(panel) {
    document.querySelectorAll(".hs-nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.hnav === panel));
    if (panel === "projects" || panel === "pinned" || panel === "archived") {
      state.homeFilter = panel === "pinned" ? "pinned" : (panel === "archived" ? "archived" : "all");
      $("homeHeading").textContent = panel === "pinned" ? "Pinned Projects" : (panel === "archived" ? "Archived Projects" : "All Projects");
      $("hpanelProjects").classList.remove("hidden");
      $("hpanelTemplates").classList.add("hidden");
      $("hpanelTeams").classList.add("hidden");
      if ($("hpanelGuide")) $("hpanelGuide").classList.add("hidden");
      renderHomeProjects();
    } else {
      $("hpanelProjects").classList.add("hidden");
      $("hpanelTemplates").classList.toggle("hidden", panel !== "templates");
      $("hpanelTeams").classList.toggle("hidden", panel !== "teams");
      if ($("hpanelGuide")) $("hpanelGuide").classList.toggle("hidden", panel !== "guide");
    }
  }

  function renderHomeProjects() {
    const q = (homeSearch.value || "").trim().toLowerCase();
    const sortBy = homeSort.value;
    let items = (state.projectDetails || []).filter((p) => {
      if (state.homeFilter === "archived") { if (!p.archived) return false; }
      else { if (p.archived) return false; }
      if (state.homeFilter === "pinned" && !p.pinned) return false;
      if (state.pFilter === "ready" && !p.has_last_good) return false;
      if (state.pFilter === "uncompiled" && p.has_last_good) return false;
      if (state.pFilter === "nonempty" && (p.file_count || 0) === 0) return false;
      return !q || p.name.toLowerCase().includes(q) || (p.doc_class || "").toLowerCase().includes(q);
    });
    if (sortBy === "name") items.sort((a, b) => a.name.localeCompare(b.name));
    else if (sortBy === "size") items.sort((a, b) => (b.size_bytes || 0) - (a.size_bytes || 0));
    else items.sort((a, b) => (b.updated_ts || 0) - (a.updated_ts || 0));

    const isList = state.viewMode === "list";
    const pageCap = isList ? 10 : 9;
    const canCollapse = !q && state.homeFilter === "all" && state.pFilter === "all";
    const limit = (canCollapse && !state.showAllProjects) ? pageCap : items.length;
    const totalFiltered = items.length;
    const visibleItems = items.slice(0, limit);
    const moreWrap = $("projectShowMoreWrap");
    const moreBtn = $("btnShowMoreProjects");
    if (moreWrap && moreBtn) {
      if (canCollapse && totalFiltered > pageCap) {
        moreWrap.classList.remove("hidden");
        moreBtn.textContent = state.showAllProjects ? `Show top ${pageCap} recent` : `Show all ${totalFiltered} projects`;
      } else {
        moreWrap.classList.add("hidden");
      }
    }

    const tableHead = $("projTableHead");
    const tableWrap = projectGrid.closest(".proj-table-wrap");
    if (tableHead) tableHead.classList.toggle("hidden", !isList || !items.length);
    if (tableWrap) tableWrap.classList.toggle("grid-mode", !isList);

    projectGrid.classList.toggle("list-view", isList);
    projectGrid.innerHTML = "";
    if (!items.length) {
      const emptyMsg = state.homeFilter === "archived"
        ? "No archived projects."
        : (state.homeFilter === "pinned" ? "No pinned projects yet. Click ☆ next to any project." : "No projects match this filter.");
      projectGrid.innerHTML = `<div class="empty-card">${escapeHtml(emptyMsg)}</div>`;
      return;
    }

    const openProj = async (name) => { await loadProjects(name); showEditor(); };
    const togglePin = async (p, e) => {
      e.stopPropagation();
      try {
        await api("/api/projects/pin", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: p.name, pinned: !p.pinned }),
        });
        await refreshHome();
      } catch (err) { toast(err.message, "err"); }
    };
    const copyProj = async (p) => {
      const nextName = await uiPrompt("Duplicate Project", `${p.name}_copy`, "Enter a name for the copy:");
      if (!nextName) return;
      try {
        await api("/api/projects/duplicate", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ source: p.name, name: nextName }),
        });
        toast(`Duplicated to ${nextName}`, "ok");
        await refreshHome();
      } catch (err) { toast(err.message, "err"); }
    };
    const toggleArchive = async (p) => {
      try {
        await api("/api/projects/archive", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: p.name, archived: !p.archived }),
        });
        toast(p.archived ? `Restored ${p.name}` : `Archived ${p.name}`, "ok");
        await refreshHome();
      } catch (err) { toast(err.message, "err"); }
    };
    const deleteProj = async (p) => {
      const ok = await uiConfirm("Move Project to Trash?", `"${p.name}" will be moved safely to projects/.trash/.`, "Move to Trash");
      if (!ok) return;
      try {
        await api("/api/projects/delete", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: p.name }),
        });
        toast(`Moved ${p.name} to .trash/`, "ok");
        await refreshHome();
      } catch (err) { toast(err.message, "err"); }
    };

    for (const p of visibleItems) {
      const pinBtn = document.createElement("button");
      pinBtn.type = "button";
      pinBtn.className = "pin-inline" + (p.pinned ? " pinned" : "");
      pinBtn.title = p.pinned ? "Unpin" : "Pin project";
      pinBtn.textContent = p.pinned ? "★" : "☆";
      pinBtn.addEventListener("click", (e) => togglePin(p, e));

      const makeIconBtn = (svgPath, label, cls = "", onClick = null) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "icon-act-btn" + (cls ? " " + cls : "");
        b.title = label;
        b.setAttribute("aria-label", label);
        b.innerHTML = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${svgPath}</svg>`;
        if (onClick) b.addEventListener("click", onClick);
        return b;
      };

      const bOpen = document.createElement("button");
      bOpen.type = "button";
      bOpen.className = isList ? "pr-open-pill" : "btn-compile";
      bOpen.textContent = "Open";
      bOpen.addEventListener("click", () => openProj(p.name));

      const bDup = makeIconBtn(
        '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
        "Duplicate project", "", () => copyProj(p)
      );
      const bExp = makeIconBtn(
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
        "Export ZIP", "", () => { window.location.href = `/api/project/${encodeURIComponent(p.name)}/export`; }
      );
      const bArch = makeIconBtn(
        p.archived
          ? '<polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>'
          : '<rect x="2" y="4" width="20" height="5" rx="1"/><path d="M4 9v9a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9M10 13h4"/>',
        p.archived ? "Restore project" : "Archive project", "", () => toggleArchive(p)
      );
      const bDel = makeIconBtn(
        '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/>',
        "Move to Trash", "danger", () => deleteProj(p)
      );

      const makeStatusBadge = () => {
        const span = document.createElement("span");
        span.className = "pr-status" + (p.has_last_good ? " ready" : "");
        const dot = document.createElement("span");
        dot.className = "pr-status-dot";
        span.append(dot, document.createTextNode(p.has_last_good ? "PDF ready" : "Not compiled"));
        return span;
      };

      const makeDocIcon = () => {
        const ic = document.createElement("span");
        ic.className = "pr-doc-icon";
        ic.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>';
        return ic;
      };

      if (isList) {
        const row = document.createElement("div");
        row.className = "proj-row";

        const titleCell = document.createElement("div");
        titleCell.className = "pr-title-cell";
        const nameBtn = document.createElement("button");
        nameBtn.type = "button"; nameBtn.className = "pr-name-btn";
        nameBtn.textContent = p.name;
        nameBtn.title = `Open ${p.name}`;
        nameBtn.addEventListener("click", () => openProj(p.name));
        titleCell.append(pinBtn, makeDocIcon(), nameBtn);

        const classCell = document.createElement("div");
        classCell.className = "pr-cell pr-cell-hide-sm";
        const classTag = document.createElement("span");
        classTag.className = "pr-class-tag";
        classTag.textContent = p.doc_class || "tex";
        classCell.appendChild(classTag);

        const sizeCell = document.createElement("div");
        sizeCell.className = "pr-cell pr-cell-hide-sm";
        sizeCell.textContent = fmtBytes(p.size_bytes);

        const modCell = document.createElement("div");
        modCell.className = "pr-cell pr-cell-hide-sm";
        modCell.textContent = p.updated_label || "";

        const statusCell = document.createElement("div");
        statusCell.className = "pr-cell pr-cell-hide-sm";
        statusCell.appendChild(makeStatusBadge());

        const actions = document.createElement("div");
        actions.className = "pr-actions";
        actions.append(bOpen, bDup, bExp, bArch, bDel);

        row.addEventListener("click", (ev) => {
          if (ev.target.closest("button")) return;
          openProj(p.name);
        });
        row.append(titleCell, classCell, sizeCell, modCell, statusCell, actions);
        projectGrid.appendChild(row);
      } else {
        const card = document.createElement("div");
        card.className = "proj-card";

        const top = document.createElement("div");
        top.className = "pc-top";
        const titleRow = document.createElement("div");
        titleRow.className = "pc-title-row";
        const nameBtn = document.createElement("button");
        nameBtn.type = "button"; nameBtn.className = "pr-name-btn";
        nameBtn.textContent = p.name;
        nameBtn.title = p.name;
        nameBtn.addEventListener("click", () => openProj(p.name));
        titleRow.append(pinBtn, makeDocIcon(), nameBtn);
        const tag = document.createElement("span");
        tag.className = "pr-class-tag";
        tag.textContent = p.doc_class || "tex";
        top.append(titleRow, tag);

        const meta = document.createElement("div");
        meta.className = "card-meta";
        meta.textContent = `${p.file_count} ${p.file_count === 1 ? "file" : "files"} · ${fmtBytes(p.size_bytes)} · ${p.updated_label || ""}`;

        const st = document.createElement("div");
        st.className = "card-meta";
        st.appendChild(makeStatusBadge());

        const actions = document.createElement("div");
        actions.className = "card-actions";
        actions.append(bOpen, bDup, bExp, bArch, bDel);

        card.append(top, meta, st, actions);
        projectGrid.appendChild(card);
      }
    }
  }

  function makeTplCard(t) {
    const card = document.createElement("div");
    card.className = "tpl-card";

    const top = document.createElement("div");
    top.className = "tpl-top";
    const title = document.createElement("div");
    title.className = "card-title";
    title.textContent = t.title;
    const badge = document.createElement("span");
    badge.className = "tpl-badge";
    badge.textContent = t.badge || t.id;
    top.append(title, badge);

    const desc = document.createElement("div");
    desc.className = "card-desc";
    desc.textContent = t.desc || "";

    const actions = document.createElement("div");
    actions.className = "card-actions";
    const btn = document.createElement("button");
    btn.type = "button"; btn.textContent = "Use template";
    btn.addEventListener("click", async () => {
      const existing = new Set((state.projectDetails || []).map((p) => p.name));
      let suggested = `my_${t.id}`;
      let idx = 2;
      while (existing.has(suggested)) { suggested = `my_${t.id}_${idx}`; idx += 1; }
      const name = await uiPrompt(`New ${t.title}`, suggested, "Choose a project folder name:");
      if (!name) return;
      try {
        const res = await api("/api/projects/create", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, template: t.id }),
        });
        toast(`Created ${res.project}`, "ok");
        await loadProjects(res.project);
        showEditor();
      } catch (err) {
        if (String(err.message || "").includes("already exists")) {
          await refreshHome();
          const openExisting = await uiConfirm(
            "Project already exists",
            `"${name}" already exists on disk. Open it now?`,
            "Open Existing"
          );
          if (openExisting) {
            await loadProjects(name);
            showEditor();
          }
        } else {
          toast(err.message, "err");
        }
      }
    });
    actions.appendChild(btn);
    card.append(top, desc, actions);
    return card;
  }

  function renderTemplates() {
    newProjTemplate.innerHTML = "";
    const cats = ["All", ...new Set((state.templates || []).map((t) => t.category))];
    tplCategoryChips.innerHTML = "";
    for (const c of cats) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip-btn" + (state.tplCategory === c ? " active" : "");
      chip.textContent = c;
      chip.addEventListener("click", () => { state.tplCategory = c; renderTemplates(); });
      tplCategoryChips.appendChild(chip);
    }
    templateGrid.innerHTML = "";
    for (const t of state.templates || []) {
      const opt = document.createElement("option");
      opt.value = t.id; opt.textContent = `${t.title} (${t.badge})`;
      newProjTemplate.appendChild(opt);
      const tq = (state.tplQuery || "").toLowerCase();
      const matchCat = state.tplCategory === "All" || state.tplCategory === t.category;
      const matchQ = !tq || t.title.toLowerCase().includes(tq) || t.desc.toLowerCase().includes(tq) || t.category.toLowerCase().includes(tq) || t.badge.toLowerCase().includes(tq);
      if (matchCat && matchQ) templateGrid.appendChild(makeTplCard(t));
    }
    quickTemplateRow.innerHTML = "";
    for (const t of (state.templates || []).slice(0, 5)) {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "tpl-pill-btn";
      const plus = document.createElement("span");
      plus.className = "tpl-plus";
      plus.textContent = "+";
      pill.append(plus, document.createTextNode(t.title));
      pill.addEventListener("click", async () => {
        const existing = new Set((state.projectDetails || []).map((p) => p.name));
        let suggested = `my_${t.id}`;
        let idx = 2;
        while (existing.has(suggested)) { suggested = `my_${t.id}_${idx}`; idx += 1; }
        const name = await uiPrompt(`New ${t.title}`, suggested, "Choose a project folder name:");
        if (!name) return;
        try {
          const res = await api("/api/projects/create", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, template: t.id }),
          });
          toast(`Created ${res.project}`, "ok");
          await loadProjects(res.project);
          showEditor();
        } catch (err) {
          if (String(err.message || "").includes("already exists")) {
            await refreshHome();
            const openExisting = await uiConfirm("Project already exists", `"${name}" already exists on disk. Open it now?`, "Open Existing");
            if (openExisting) { await loadProjects(name); showEditor(); }
          } else {
            toast(err.message, "err");
          }
        }
      });
      quickTemplateRow.appendChild(pill);
    }
  }

  async function refreshAiStatus() {
    try {
      const data = await api("/api/ai/models");
      const sel = $("aiModelSelect");
      const badge = $("aiBadge");
      if (data.available && data.models.length) {
        $("sysAiDot").className = "sdot ok";
        $("sysAiLabel").textContent = `Ollama Ready (${data.models.length})`;
        badge.textContent = "Ready"; badge.className = "mini-status ok";
        sel.innerHTML = "";
        for (const m of data.models) {
          const opt = document.createElement("option"); opt.value = m; opt.textContent = m;
          sel.appendChild(opt);
        }
      } else {
        $("sysAiDot").className = "sdot";
        $("sysAiLabel").textContent = data.available ? "Ollama (no models)" : "Ollama offline (optional)";
        badge.textContent = "Offline"; badge.className = "mini-status err";
      }
    } catch {
      $("sysAiDot").className = "sdot";
      $("sysAiLabel").textContent = "Ollama offline (optional)";
    }
  }

  async function refreshHome() {
    const [pData, tData] = await Promise.all([api("/api/projects"), api("/api/templates")]);
    state.projectDetails = pData.details || [];
    state.templates = tData.templates || [];
    const activeProjects = state.projectDetails.filter((p) => !p.archived);
    const totalArchived = state.projectDetails.filter((p) => p.archived).length;
    const totalCompiled = activeProjects.filter((p) => p.has_last_good).length;
    const totalPinned = activeProjects.filter((p) => p.pinned).length;
    const totalBytes = activeProjects.reduce((acc, p) => acc + (p.size_bytes || 0), 0);
    $("statProjects").textContent = String(activeProjects.length);
    $("statCompiled").textContent = String(totalCompiled);
    $("statSize").textContent = fmtBytes(totalBytes);
    $("navProjCount").textContent = String(activeProjects.length);
    $("navPinCount").textContent = String(totalPinned);
    if ($("navCountArchived")) $("navCountArchived").textContent = String(totalArchived);
    $("navTplCount").textContent = String(state.templates.length);
    $("sysTexDot").className = "sdot " + (pData.latexmk_available ? "ok" : "err");
    $("sysTexLabel").textContent = pData.latexmk_available ? "TeX Live Ready" : "latexmk not found";
    renderHomeProjects();
    renderTemplates();
    refreshAiStatus();
  }

  // =========================================================
  // EDITOR LOGIC
  // =========================================================
  function switchSidebar(target) {
    document.querySelectorAll(".rail-btn[data-side]").forEach((b) => b.classList.toggle("active", b.dataset.side === target));
    document.querySelectorAll(".side-view").forEach((v) => v.classList.toggle("hidden", v.dataset.view !== target));
    if (target === "outline") loadOutline();
    if (target === "cite") loadBib();
    if (target === "history") loadHistory();
    if (target === "ai") refreshAiStatus();
    if (target === "collab") { refreshCollab(); refreshGit(); }
  }

  async function refreshWordCount() {
    if (!state.project) return;
    try {
      const s = await api(`/api/project/${encodeURIComponent(state.project)}/stats`);
      statusWords.textContent = `~${(s.estimated_words || 0).toLocaleString()} words`;
    } catch { /* ignore */ }
  }

  async function loadProjects(selectName = null) {
    const data = await api("/api/projects");
    projectSelect.innerHTML = "";
    if (!data.projects.length) {
      btnCompile.disabled = true; btnExport.disabled = true; btnCleanCache.disabled = true;
      return;
    }
    for (const name of data.projects) {
      const opt = document.createElement("option"); opt.value = name; opt.textContent = name;
      projectSelect.appendChild(opt);
    }
    const target = selectName && data.projects.includes(selectName) ? selectName : data.projects[0];
    projectSelect.value = target;
    await openProject(target);
  }

  function renderTree(nodes, container, query = "", _isRoot = true) {
    container.innerHTML = "";
    const q = query.trim().toLowerCase();
    if (!state.collapsedDirs) state.collapsedDirs = new Set();
    let renderedCount = 0;
    for (const node of nodes) {
      if (node.type === "dir") {
        const childrenWrap = document.createElement("div");
        childrenWrap.className = "tree-children";
        renderTree(node.children || [], childrenWrap, q, false);
        const dirMatches = q && (node.path || node.name || "").toLowerCase().includes(q);
        if (q && !childrenWrap.children.length && !dirMatches) continue;
        const collapsed = !q && state.collapsedDirs.has(node.path);
        if (collapsed) childrenWrap.classList.add("hidden");
        const header = document.createElement("div");
        header.className = "tree-item tree-dir";
        header.innerHTML = `<span class="tree-name">${collapsed ? "▸" : "▾"} ${escapeHtml(node.name)}</span>`;
        header.addEventListener("click", () => {
          const hidden = childrenWrap.classList.toggle("hidden");
          if (hidden) state.collapsedDirs.add(node.path);
          else state.collapsedDirs.delete(node.path);
          header.innerHTML = `<span class="tree-name">${hidden ? "▸" : "▾"} ${escapeHtml(node.name)}</span>`;
        });
        container.append(header, childrenWrap);
        renderedCount++;
      } else {
        if (q && !(node.path || "").toLowerCase().includes(q)) continue;
        const item = document.createElement("div");
        item.className = "tree-item" + (state.activeFile === node.path ? " active" : "");
        item.innerHTML = `<span class="tree-name">${escapeHtml(node.name)}</span><span class="tree-size">${fmtBytes(node.size)}</span>`;
        item.addEventListener("click", () => openFile(node.path, node.ext || ""));
        container.appendChild(item);
        renderedCount++;
      }
    }
    if (_isRoot && q && renderedCount === 0) {
      const empty = document.createElement("div");
      empty.className = "muted";
      empty.style.cssText = "padding:10px 8px;font-size:12px;";
      empty.textContent = `No files match "${query.trim()}"`;
      container.appendChild(empty);
    }
  }

  function renderTabs() {
    tabBar.innerHTML = "";
    for (const rel of state.openTabs) {
      const tab = document.createElement("div");
      tab.className = "etab" + (state.activeFile === rel ? " active" : "");
      const span = document.createElement("span");
      span.textContent = rel.split("/").pop() + (state.dirtyFiles.has(rel) ? " •" : "");
      tab.addEventListener("click", () => openFile(rel));
      const close = document.createElement("span");
      close.className = "x"; close.textContent = "×";
      close.addEventListener("click", (e) => {
        e.stopPropagation();
        if (state.dirtyFiles.has(rel) && !confirm(`Discard unsaved changes in ${rel.split("/").pop()}?`)) return;
        state.openTabs = state.openTabs.filter((t) => t !== rel);
        state.dirtyFiles.delete(rel);
        delete state.tabBuffers[bufKey(state.project, rel)];
        if (state.activeFile === rel) {
          state.activeFile = state.openTabs[state.openTabs.length - 1] || null;
          if (state.activeFile) openFile(state.activeFile);
          else { editor.value = ""; syncEditorVisuals(); }
        }
        renderTabs();
      });
      tab.append(span, close);
      tabBar.appendChild(tab);
    }
  }

  function renderDraftControls(includes, inputs) {
    state.includes = includes || [];
    state.inputs = inputs || [];
    draftBody.innerHTML = "";
    if (state.includes.length) {
      for (const ch of state.includes) {
        const lbl = document.createElement("label");
        const cb = document.createElement("input");
        cb.type = "checkbox"; cb.checked = state.selectedIncludeOnly.has(ch);
        cb.addEventListener("change", () => cb.checked ? state.selectedIncludeOnly.add(ch) : state.selectedIncludeOnly.delete(ch));
        const span = document.createElement("span"); span.textContent = ch;
        lbl.append(cb, span);
        draftBody.appendChild(lbl);
      }
      const note = document.createElement("div"); note.className = "draft-note";
      note.textContent = "Uses latexmk -usepretex (never modifies main.tex).";
      draftBody.appendChild(note);
    } else {
      const note = document.createElement("div"); note.className = "draft-note";
      note.textContent = state.inputs.length
        ? `No \\include{} found (${state.inputs.length} \\input{} detected; not rewritten).`
        : "No \\include{} chapters detected.";
      draftBody.appendChild(note);
    }
  }

  async function openProject(name) {
    state.project = name;
    state.activeFile = null;
    state.openTabs = [];
    state.dirtyFiles.clear();
    state.selectedIncludeOnly.clear();
    state.diagsFromCompile = false;
    state.collapsedDirs = new Set();
    state.lastDiags = [];
    state.lastFixes = [];
    state.lastRootCauses = [];
    state.syncTexPage = 1;
    btnCompile.disabled = false; btnExport.disabled = false; btnCleanCache.disabled = false; btnSave.disabled = true;

    const info = await api(`/api/project/${encodeURIComponent(name)}/tree`);
    state.tree = info.tree;
    renderTree(state.tree, fileTree, fileFilter.value);
    renderDraftControls(info.includes.includes, info.includes.inputs);
    pdfBanner.classList.add("hidden"); pdfNote.textContent = "";
    pdfFrame.src = info.has_last_good ? `/api/project/${encodeURIComponent(name)}/pdf?t=${Date.now()}` : "about:blank";
    const pdfEmpty = $("pdfEmpty");
    if (pdfEmpty) pdfEmpty.classList.toggle("hidden", Boolean(info.has_last_good));
    if (info.main) await openFile(info.main, ".tex");
    refreshWordCount();
    connectCollabStream();
    setStatus("Ready");
  }

  function showOnlyPane(kind) {
    editorWrap.classList.toggle("hidden", kind !== "editor");
    imagePreview.classList.toggle("hidden", kind !== "image");
    pdfAssetPreview.classList.toggle("hidden", kind !== "pdf");
    csvPreview.classList.toggle("hidden", kind !== "csv");
  }

  function renderCsvTable(text) {
    const rows = text.trim().split(/\r?\n/).slice(0, 120).map((r) => r.split(","));
    if (!rows.length) { csvPreview.textContent = "Empty CSV"; return; }
    let html = "<table><thead><tr>" + rows[0].map((c) => `<th>${escapeHtml(c)}</th>`).join("") + "</tr></thead><tbody>";
    for (let i = 1; i < rows.length; i++) html += "<tr>" + rows[i].map((c) => `<td>${escapeHtml(c)}</td>`).join("") + "</tr>";
    csvPreview.innerHTML = html + "</tbody></table>";
  }

  async function openFile(relPath, ext = "", jumpLine = null) {
    if (!state.project) return;
    relPath = String(relPath || "").replace(/^\.\//, "");
    if (!relPath) return;
    if (/\.(synctex\.gz|gz|zip|pdf|aux|fls|fdb_latexmk)$/i.test(relPath) && !ext.startsWith(".pdf")) { toast(`Cannot edit binary/build file: ${relPath}`, "err"); return; }
    const prevFile = state.activeFile;
    if (prevFile === relPath && !jumpLine && !editorWrap.classList.contains("hidden")) {
      return; // Do not reload/revert the already-active file
    }
    if (prevFile && state.dirtyFiles.has(prevFile) && prevFile !== relPath) {
      state.tabBuffers[bufKey(state.project, prevFile)] = editor.value;
    }
    state.activeFile = relPath;
    if (!state.openTabs.includes(relPath)) state.openTabs.push(relPath);
    renderTabs(); renderTree(state.tree, fileTree, fileFilter.value);

    const lowerExt = (ext || relPath.slice(relPath.lastIndexOf("."))).toLowerCase();
    if (IMAGE_EXTS.has(lowerExt)) {
      showOnlyPane("image"); btnSave.disabled = true; previewDims.textContent = "Loading...";
      previewImg.onload = () => { previewDims.textContent = `${previewImg.naturalWidth} × ${previewImg.naturalHeight} px`; };
      previewImg.src = `/api/project/${encodeURIComponent(state.project)}/raw?path=${encodeURIComponent(relPath)}&t=${Date.now()}`;
      return;
    }
    if (lowerExt === ".pdf") {
      showOnlyPane("pdf"); btnSave.disabled = true;
      pdfAssetFrame.src = `/api/project/${encodeURIComponent(state.project)}/raw?path=${encodeURIComponent(relPath)}&t=${Date.now()}`;
      return;
    }

    const bKey = bufKey(state.project, relPath);
    if (Object.prototype.hasOwnProperty.call(state.tabBuffers, bKey) && state.dirtyFiles.has(relPath)) {
      showOnlyPane("editor");
      btnSave.disabled = false;
      editor.value = state.tabBuffers[bKey];
      delete state.tabBuffers[bKey];
      syncEditorVisuals();
      if (jumpLine && jumpLine > 0) {
        const lines = editor.value.split("\n");
        let offset = 0;
        for (let i = 0; i < Math.min(jumpLine - 1, lines.length); i++) offset += lines[i].length + 1;
        editor.focus();
        editor.setSelectionRange(offset, offset + (lines[jumpLine - 1] || "").length);
        const _lh = parseFloat(getComputedStyle(editor).lineHeight) || 20;
        editor.scrollTop = Math.max(0, (jumpLine - 6) * _lh);
        highlightLayer.scrollTop = editor.scrollTop;
        lineNums.scrollTop = editor.scrollTop;
        updateCursor();
      }
      return;
    }
    const data = await api(`/api/project/${encodeURIComponent(state.project)}/file?path=${encodeURIComponent(relPath)}`);
    if (data && data.version) state.fileVersions[bKey] = data.version;
    if (lowerExt === ".csv") { showOnlyPane("csv"); renderCsvTable(data.content); btnSave.disabled = true; return; }

    showOnlyPane("editor");
    editor.value = data.content;
    btnSave.disabled = false;
    syncEditorVisuals();
    if (!jumpLine && !state.diagsFromCompile) renderDiagnostics(data.diagnostics || [], state.lastFixes);

    if (jumpLine && jumpLine > 0) {
      const lines = editor.value.split("\n");
      let offset = 0;
      for (let i = 0; i < Math.min(jumpLine - 1, lines.length); i++) offset += lines[i].length + 1;
      editor.focus();
      editor.setSelectionRange(offset, offset + (lines[jumpLine - 1] || "").length);
      const _lh = parseFloat(getComputedStyle(editor).lineHeight) || 20;
        editor.scrollTop = Math.max(0, (jumpLine - 6) * _lh);
        highlightLayer.scrollTop = editor.scrollTop;
        lineNums.scrollTop = editor.scrollTop;
      updateCursor();
    }
  }

  async function saveActiveFile() {
    if (!state.project || !state.activeFile || editorWrap.classList.contains("hidden")) return;
    const rel = state.activeFile;
    const key = bufKey(state.project, rel);
    const payload = {
      path: rel,
      content: editor.value,
      author: state.userName,
      color: state.userColor,
      client_id: state.clientId,
    };
    if (state.fileVersions[key]) payload.base_version = state.fileVersions[key];
    let data;
    try {
      data = await api(`/api/project/${encodeURIComponent(state.project)}/file`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (err) {
      if (String(err.message || "").includes("changed on disk") || String(err.message || "").includes("409")) {
        toast("Conflict: someone else changed this file. Copy your edits, then reload the file.", "err");
        setStatus("Save conflict", "err");
        return;
      }
      throw err;
    }
    if (data && data.version) state.fileVersions[key] = data.version;
    const editedDuringSave = (state.activeFile === rel && editor.value !== payload.content);
    if (editedDuringSave) {
      state.tabBuffers[key] = editor.value;
      state.dirtyFiles.add(rel);
    } else {
      delete state.tabBuffers[key];
      state.dirtyFiles.delete(rel);
    }
    renderTabs();
    setStatus("Saved", "ok");
    if (!state.diagsFromCompile || (data.diagnostics && data.diagnostics.length)) renderDiagnostics(data.diagnostics || [], state.lastFixes);
    refreshWordCount();
    if (chkAutoCompile.checked) await compileNow();
  }

  function renderDiffHtml(diffText) {
    return diffText.split("\n").map((line) => {
      const esc = escapeHtml(line);
      if (line.startsWith("+") && !line.startsWith("+++")) return `<span class="diff-add">${esc}</span>`;
      if (line.startsWith("-") && !line.startsWith("---")) return `<span class="diff-del">${esc}</span>`;
      if (line.startsWith("@@")) return `<span class="diff-hunk">${esc}</span>`;
      return esc + "\n";
    }).join("");
  }

  function renderDiagnostics(diags, fixes, rootCauses = null) {
    state.lastDiags = diags || [];
    state.lastFixes = fixes || [];
    if (rootCauses !== null) state.lastRootCauses = rootCauses;
    diagCount.textContent = String(state.lastDiags.length);
    fixCount.textContent = String(state.lastFixes.length);

    diagList.innerHTML = state.lastDiags.length ? "" : `<div class="draft-note">No diagnostics.</div>`;
    if (state.lastRootCauses && state.lastRootCauses.length) {
      const frag = document.createDocumentFragment();
      state.lastRootCauses.forEach((rc) => {
        const b = document.createElement("div");
        b.className = "root-cause-banner";
        b.innerHTML = `<strong>Root cause detected:</strong> ${escapeHtml(rc.summary)} — open <strong>Quick Fixes</strong> to apply safely.`;
        frag.appendChild(b);
      });
      diagList.prepend(frag);
    }
    for (const d of state.lastDiags) {
      const el = document.createElement("div");
      el.className = `diag-item ${d.severity || "info"}`;
      el.innerHTML = `<div class="diag-meta">[${escapeHtml(d.severity || "info")}] ${escapeHtml(d.file || "")}${d.line ? ":" + d.line : ""} · ${escapeHtml(d.code || "")}</div>` +
        `<div>${escapeHtml(d.message || "")}</div>` +
        (d.explanation ? `<div class="draft-note">${escapeHtml(d.explanation)}</div>` : "");
      el.addEventListener("click", () => { if (d.file) openFile(d.file, "", d.line || null); });
      if (d.severity === "error") {
        const aiBtn = document.createElement("button");
        aiBtn.type = "button";
        aiBtn.className = "btn-ai-fix";
        aiBtn.textContent = "Auto-Diagnose & Fix with AI";
        aiBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          aiBtn.disabled = true; aiBtn.textContent = "Analyzing code...";
          try {
            const cfg = getAiConfig();
            const res = await api(`/api/project/${encodeURIComponent(state.project)}/ai-fix`, {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ diag: d, log_tail: state.lastLogTail, ...cfg }),
            });
            if (res.patch_ready) {
              state.lastFixes = [{
                code: "AI_PATCH",
                title: `AI Fix: ${res.explanation.slice(0, 68)}`,
                file: res.file,
                diff: res.diff,
                new_text: res.new_text,
                raw_diff: res.raw_diff || res.diff,
                raw_new_text: res.raw_new_text || res.new_text,
              }, ...state.lastFixes];
              renderDiagnostics(state.lastDiags, state.lastFixes);
              document.querySelector('.dtab[data-dtab="fixes"]').click();
              toast(`AI prepared a diff patch in ${(res.elapsed_ms / 1000).toFixed(1)}s`, "ok");
            } else {
              switchSidebar("ai");
              $("aiOutput").textContent = res.explanation || "No patch proposed.";
              $("aiOutputWrap").classList.remove("hidden");
              toast("AI explained the error (review manually)", "info");
            }
          } catch (err) {
            toast(err.message, "err");
          } finally {
            aiBtn.disabled = false; aiBtn.textContent = "Auto-Diagnose & Fix with AI";
          }
        });
        el.appendChild(aiBtn);
      }
      diagList.appendChild(el);
    }

    fixList.innerHTML = "";
    if (state.lastFix) {
      const bar = document.createElement("div");
      bar.className = "last-fix-bar";
      bar.innerHTML = `<span>Last fix: <strong>${escapeHtml(state.lastFix.title || "")}</strong> (${escapeHtml(state.lastFix.file || "")})</span>`;
      const revBtn = document.createElement("button");
      revBtn.type = "button"; revBtn.className = "btn-revert-fix"; revBtn.textContent = "Revert Last Fix";
      revBtn.addEventListener("click", revertLastFixAction);
      bar.appendChild(revBtn);
      fixList.appendChild(bar);
    }
    if (!state.lastFixes.length) {
      const empty = document.createElement("div");
      empty.className = "draft-note";
      empty.textContent = "No deterministic quick fixes proposed.";
      fixList.appendChild(empty);
    }
    for (const fix of state.lastFixes) {
      const card = document.createElement("div");
      card.className = "fix-card";
      const hasAlt = Boolean(fix.raw_new_text && fix.raw_new_text !== fix.new_text);

      const header = document.createElement("div");
      header.innerHTML = `<strong>${escapeHtml(fix.title)}</strong> <span class="diag-meta">(${escapeHtml(fix.file)})</span>`;
      card.appendChild(header);

      const safeLbl = document.createElement("label");
      safeLbl.className = "fix-safe-row";
      const safeChk = document.createElement("input");
      safeChk.type = "checkbox";
      safeChk.checked = true;
      safeLbl.appendChild(safeChk);
      const safeTxt = document.createElement("span");
      safeTxt.textContent = hasAlt
        ? "Safe Mode: Comment out original lines (% [TeXFast original])"
        : "Safe Mode: Pure insertion (no existing lines removed)";
      safeLbl.appendChild(safeTxt);
      if (!hasAlt) safeChk.disabled = true;
      card.appendChild(safeLbl);

      const diffBox = document.createElement("div");
      diffBox.className = "fix-diff";
      diffBox.innerHTML = renderDiffHtml(fix.diff || "");
      card.appendChild(diffBox);

      const currentPayload = () => ({
        new_text: (safeChk.checked || !hasAlt) ? fix.new_text : fix.raw_new_text,
        diff: (safeChk.checked || !hasAlt) ? fix.diff : fix.raw_diff,
      });

      safeChk.addEventListener("change", () => {
        diffBox.innerHTML = renderDiffHtml(currentPayload().diff || "");
      });

      const actions = document.createElement("div");
      actions.className = "fix-actions";

      const verifyBtn = document.createElement("button");
      verifyBtn.type = "button";
      verifyBtn.className = "btn-verify-fix";
      verifyBtn.textContent = "Test Fix (Temp Copy)";
      const badge = document.createElement("span");
      badge.className = "verify-badge hidden";
      verifyBtn.addEventListener("click", async () => {
        verifyBtn.disabled = true;
        verifyBtn.textContent = "Testing...";
        badge.className = "verify-badge hidden";
        try {
          const v = await api(`/api/project/${encodeURIComponent(state.project)}/verify-fix`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ file: fix.file, new_text: currentPayload().new_text }),
          });
          if (v.ok && v.error_count === 0) {
            badge.className = "verify-badge ok";
            badge.textContent = `Verified: 0 errors (${(v.elapsed_ms / 1000).toFixed(1)}s)`;
          } else {
            badge.className = "verify-badge warn";
            badge.textContent = `${v.error_count} error(s) remain`;
          }
        } catch (err) {
          badge.className = "verify-badge warn";
          badge.textContent = "Test failed";
          toast(err.message, "err");
        } finally {
          verifyBtn.disabled = false;
          verifyBtn.textContent = "Test Fix (Temp Copy)";
        }
      });

      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = "Approve & Apply (backup to .trash/)";
      btn.addEventListener("click", async () => {
        const modeNote = (safeChk.checked && hasAlt)
          ? "Original lines will be commented out (never deleted) and a backup will be saved in .trash/."
          : "A backup will be saved in .trash/.";
        const ok = await uiConfirm("Apply Quick Fix?", `Apply "${fix.title}" to ${fix.file}? ${modeNote}`, "Apply Fix");
        if (!ok) return;
        const r = await api(`/api/project/${encodeURIComponent(state.project)}/apply-fix`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ file: fix.file, new_text: currentPayload().new_text, title: fix.title }),
        });
        state.lastFix = r.last_fix || null;
        state.dirtyFiles.delete(fix.file);
        toast("Quick fix applied", "ok", "Revert Fix", revertLastFixAction);
        await openFile(fix.file);
        await compileNow();
      });

      actions.appendChild(verifyBtn);
      actions.appendChild(btn);
      actions.appendChild(badge);
      card.appendChild(actions);
      fixList.appendChild(card);
    }
  }

  async function compileNow() {
    if (!state.project) return;
    if (state.activeFile && state.dirtyFiles.has(state.activeFile)) await saveActiveFile();
    setStatus("Compiling...", "busy");
    btnCompile.disabled = true;
    try {
      const res = await api(`/api/project/${encodeURIComponent(state.project)}/compile`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          engine: engineSelect.value === "auto" ? null : engineSelect.value,
          includeonly: Array.from(state.selectedIncludeOnly),
          allow_shell_escape: chkShellEscape.checked,
        }),
      });
      state.lastLogTail = res.log_tail || "";
      state.diagsFromCompile = true;
      renderDiagnostics(res.diagnostics || [], res.fixes || [], res.root_causes || []);
      if (state.syncTexMode) refreshSyncTexPage();
      logView.textContent = state.lastLogTail || "No log output.";
      if (res.includes) renderDraftControls(res.includes.includes, res.includes.inputs);
      if (res.ok) {
        setStatus(`Compiled (${res.engine})`, "ok");
        statusBuildTime.textContent = `${(res.elapsed_ms / 1000).toFixed(2)}s`;
        pdfBanner.classList.add("hidden");
        pdfNote.textContent = res.is_draft ? "DRAFT (\\includeonly)" : "FULL PDF";
        if (res.pdf_url) { pdfFrame.src = res.pdf_url; const pe = $("pdfEmpty"); if (pe) pe.classList.add("hidden"); }
      } else {
        setStatus("Build failed", "err");
        pdfBanner.classList.remove("hidden");
        pdfBanner.textContent = res.has_last_good
          ? "Latest compile failed — showing last_good.pdf. Check Diagnostics or Quick Fixes below."
          : (res.error || "Compile failed and no previous PDF exists.");
        if ((res.fixes || []).length) document.querySelector('.dtab[data-dtab="fixes"]').click();
      }
    } catch (err) {
      setStatus("Error", "err"); pdfBanner.classList.remove("hidden"); pdfBanner.textContent = err.message;
      toast(err.message, "err");
    } finally { btnCompile.disabled = false; }
  }

  async function loadOutline() {
    if (!state.project) return;
    const data = await api(`/api/project/${encodeURIComponent(state.project)}/outline`);
    outlineList.innerHTML = data.outline.length ? "" : `<div class="draft-note">No sections found.</div>`;
    for (const item of data.outline) {
      const card = document.createElement("div"); card.className = "list-card";
      const pad = item.level === "chapter" ? 0 : item.level === "section" ? 8 : 18;
      card.style.paddingLeft = `${8 + pad}px`;
      card.innerHTML = `<div class="title">${escapeHtml(item.title)}</div><div class="meta">${escapeHtml(item.file)}:${item.line}</div>`;
      card.addEventListener("click", () => openFile(item.file, ".tex", item.line));
      outlineList.appendChild(card);
    }
  }

  function renderBib(query = "") {
    const q = query.trim().toLowerCase();
    const filtered = state.bibCache.filter((b) => !q || b.key.toLowerCase().includes(q) || b.title.toLowerCase().includes(q) || b.author.toLowerCase().includes(q));
    bibList.innerHTML = filtered.length ? "" : `<div class="draft-note">No matching citations.</div>`;
    for (const b of filtered) {
      const card = document.createElement("div"); card.className = "list-card";
      card.innerHTML = `<div class="meta">\\cite{${escapeHtml(b.key)}} · ${escapeHtml(b.year || "")}</div>` +
        `<div class="title">${escapeHtml(b.title || b.key)}</div>` +
        `<div class="meta">${escapeHtml(b.author || "")}</div>`;
      card.addEventListener("click", () => insertAtCursor(`\\cite{${b.key}}`));
      bibList.appendChild(card);
    }
  }

  async function loadBib() {
    if (!state.project) return;
    const data = await api(`/api/project/${encodeURIComponent(state.project)}/bib`);
    state.bibCache = data.entries || [];
    renderBib(bibFilter.value);
  }

  async function revertLastFixAction() {
    if (!state.project) return;
    try {
      const r = await api(`/api/project/${encodeURIComponent(state.project)}/revert-fix`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      state.lastFix = null;
      toast(`Reverted fix on ${r.file}`, "ok");
      await openFile(r.file);
      await compileNow();
    } catch (err) {
      toast(err.message, "err");
    }
  }

  async function loadTrash() {
    const trashList = $("trashList");
    if (!trashList || !state.project) return;
    try {
      const data = await api(`/api/project/${encodeURIComponent(state.project)}/trash`);
      const items = data.items || [];
      trashList.innerHTML = items.length ? "" : `<div class="draft-note">Trash is empty.</div>`;
      for (const item of items) {
        const card = document.createElement("div");
        card.className = "list-card";
        const kind = item.is_backup ? "Backup" : (item.is_dir ? "Folder" : "Deleted");
        card.innerHTML = `<div class="title">${escapeHtml(item.name)}</div><div class="meta">${kind} · ${escapeHtml(item.modified)} · Click to restore</div>`;
        card.addEventListener("click", async () => {
          const ok = await uiConfirm("Restore from Trash?", `Restore "${item.name}" back into the project?`, "Restore");
          if (!ok) return;
          const r = await api(`/api/project/${encodeURIComponent(state.project)}/trash-restore`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: item.id }),
          });
          toast(`Restored as ${r.restored_as}`, "ok");
          await openProject(state.project);
          await loadTrash();
        });
        trashList.appendChild(card);
      }
    } catch (err) {
      trashList.innerHTML = `<div class="draft-note">${escapeHtml(err.message)}</div>`;
    }
  }

  async function loadHistory() {
    if (!state.project) return;
    if (!state.activeFile) {
      historyList.innerHTML = `<div class="draft-note">Open a file to view snapshots.</div>`;
    } else {
      const data = await api(`/api/project/${encodeURIComponent(state.project)}/history?path=${encodeURIComponent(state.activeFile)}`);
      historyList.innerHTML = data.items.length ? "" : `<div class="draft-note">No snapshots yet for this file.</div>`;
      for (const item of data.items) {
        const card = document.createElement("div"); card.className = "list-card";
        card.innerHTML = `<div class="title">${escapeHtml(item.label)}</div><div class="meta">${fmtBytes(item.size)} · Click to restore</div>`;
        card.addEventListener("click", async () => {
          const ok = await uiConfirm("Restore Snapshot?", `Restore ${state.activeFile} to ${item.label}? Current version will be backed up to .trash/.`, "Restore");
          if (!ok) return;
          const r = await api(`/api/project/${encodeURIComponent(state.project)}/restore`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: state.activeFile, id: item.id }),
          });
          editor.value = r.content; state.dirtyFiles.delete(state.activeFile); syncEditorVisuals();
          toast("Snapshot restored", "ok");
        });
        historyList.appendChild(card);
      }
    }
    await loadTrash();
  }

  // AI Assist execution (local Ollama only)
  async function runAiAssist(customPrompt = null) {
    const prompt = (customPrompt || $("aiPrompt").value).trim();
    if (!prompt) { toast("Enter a prompt for local AI first.", "err"); return; }
    const ctxMode = $("aiContextMode").value;
    let context = "";
    if (ctxMode === "error_smart") {
      const rcTxt = (state.lastRootCauses || []).map((r) => `- ROOT CAUSE: ${r.summary}`).join("\n");
      const diagTxt = (state.lastDiags || []).slice(0, 18).map((d) => `[${d.severity}] ${d.file || "main.tex"}:${d.line || "?"} ${d.message}`).join("\n");
      const preLines = editor.value.split("\n").filter((l) => /\\usepackage|\\documentclass|\\newcommand|\\usetikzlibrary|\\pgfplotsset/.test(l)).slice(0, 45).join("\n");
      const sel = editor.value.slice(editor.selectionStart, editor.selectionEnd).trim();
      context = [
        rcTxt ? "DETERMINISTIC ROOT CAUSES:\n" + rcTxt : "",
        diagTxt ? "TOP COMPILER DIAGNOSTICS:\n" + diagTxt : "",
        preLines ? "ACTIVE FILE PREAMBLE:\n" + preLines : "",
        sel ? "SELECTED CODE:\n" + sel.slice(0, 1500) : "",
        state.lastLogTail ? "LOG TAIL:\n" + state.lastLogTail.slice(-1800) : "",
      ].filter(Boolean).join("\n\n");
    }
    else if (ctxMode === "selection") context = editor.value.slice(editor.selectionStart, editor.selectionEnd);
    else if (ctxMode === "file") context = editor.value.slice(0, 10000);
    else if (ctxMode === "error") context = state.lastDiags.map((d) => `[${d.severity}] ${d.file}:${d.line || ""} ${d.message}`).join("\n") + "\n" + state.lastLogTail.slice(-2000);

    const btn = $("btnAiRun");
    const _aiCfgLabel = getAiConfig(); const _isLocal = _aiCfgLabel.provider === "ollama"; btn.disabled = true; btn.textContent = _isLocal ? "Thinking locally..." : "Thinking...";
    try {
      const res = await api("/api/ai/assist", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...getAiConfig(),
          task: ctxMode,
          prompt,
          context,
        }),
      });
      $("aiOutput").textContent = res.response || "(Empty response)";
      $("aiOutputWrap").classList.remove("hidden");
      toast(`${_isLocal ? "Local AI" : "AI"} replied in ${(res.elapsed_ms / 1000).toFixed(1)}s`, "ok");
    } catch (err) {
      toast(err.message, "err");
    } finally {
      btn.disabled = false; if (typeof syncAiPanelUi === "function") syncAiPanelUi(); else btn.textContent = "Ask Local AI";
    }
  }

  // Project-wide search
  let searchTimer = null;
  $("projSearchInput").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      const q = $("projSearchInput").value.trim();
      const box = $("projSearchResults");
      if (!state.project || !q) { box.innerHTML = `<div class="draft-note">Type to search project files.</div>`; return; }
      try {
        const data = await api(`/api/project/${encodeURIComponent(state.project)}/search?q=${encodeURIComponent(q)}`);
        box.innerHTML = data.results.length ? "" : `<div class="draft-note">No matches found.</div>`;
        for (const h of data.results) {
          const card = document.createElement("div"); card.className = "list-card";
          card.innerHTML = `<div class="meta">${escapeHtml(h.file)}:${h.line}</div><div class="title" style="font-weight:400;">${escapeHtml(h.preview)}</div>`;
          card.addEventListener("click", () => openFile(h.file, "", h.line));
          box.appendChild(card);
        }
      } catch (err) { toast(err.message, "err"); }
    }, 180);
  });

  // Wire Home events
  document.querySelectorAll(".hs-nav-btn").forEach((b) => b.addEventListener("click", () => switchHomeNav(b.dataset.hnav)));
  $("btnSeeAllTpls").addEventListener("click", () => switchHomeNav("templates"));
  $("btnHomeNewProj").addEventListener("click", () => { modalBackdrop.classList.remove("hidden"); $("newProjName").focus(); });
  $("btnHomeTheme").addEventListener("click", toggleTheme);
  $("btnTheme").addEventListener("click", toggleTheme);
  $("btnSettingsTheme").addEventListener("click", toggleTheme);
  $("rngFontSize").addEventListener("input", (e) => { applyFontSize(e.target.value); localStorage.setItem("texfast_font_size", e.target.value); });
  homeSearch.addEventListener("input", renderHomeProjects);
  homeSort.addEventListener("change", renderHomeProjects);
  $("btnViewGrid").addEventListener("click", () => { state.viewMode = "grid"; $("btnViewGrid").classList.add("active"); $("btnViewList").classList.remove("active"); renderHomeProjects(); });
  $("btnViewList").addEventListener("click", () => { state.viewMode = "list"; $("btnViewList").classList.add("active"); $("btnViewGrid").classList.remove("active"); renderHomeProjects(); });

  // Home return buttons
  $("btnBackHome").addEventListener("click", showHome);
  $("btnBrandHome").addEventListener("click", showHome);
  $("btnRailHome").addEventListener("click", showHome);

  // Dedicated AI Assist button in top bar
  $("btnAiTop").addEventListener("click", () => switchSidebar("ai"));
  $("btnAiRun").addEventListener("click", () => runAiAssist());
  document.querySelectorAll("[data-ai-task]").forEach((b) => b.addEventListener("click", () => {
    $("aiPrompt").value = b.dataset.aiTask;
    runAiAssist(b.dataset.aiTask);
  }));
  $("btnAiInsert").addEventListener("click", () => insertAtCursor($("aiOutput").textContent));
  $("btnAiCopy").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("aiOutput").textContent);
    toast("Copied AI output", "ok");
  });

  // New Project Modal
  $("btnCancelModal").addEventListener("click", () => modalBackdrop.classList.add("hidden"));
  $("btnConfirmNewProj").addEventListener("click", async () => {
    const name = $("newProjName").value.trim() || "my_project";
    const template = newProjTemplate.value || "article";
    try {
      const res = await api("/api/projects/create", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, template }),
      });
      modalBackdrop.classList.add("hidden");
      $("newProjName").value = "";
      toast(`Created ${res.project}`, "ok");
      await loadProjects(res.project);
      showEditor();
    } catch (err) { toast(err.message, "err"); }
  });

  async function handleZipImport(inputEl) {
    const file = inputEl.files[0];
    if (!file) return;
    const baseName = file.name.replace(/\.zip$/i, "");
    const name = await uiPrompt("Import Overleaf ZIP", baseName, "Project folder name:");
    if (!name) { inputEl.value = ""; return; }
    try {
      setStatus("Importing ZIP...", "busy");
      const res = await api(`/api/projects/import-zip?name=${encodeURIComponent(name)}`, {
        method: "POST", headers: { "Content-Type": "application/zip" }, body: file,
      });
      toast(`Imported ${res.files} files`, "ok");
      await loadProjects(res.project);
      showEditor();
    } catch (err) { toast(err.message, "err"); setStatus("Import failed", "err"); }
    finally { inputEl.value = ""; }
  }
  $("homeZipInput").addEventListener("change", (e) => handleZipImport(e.target));
  $("zipInput").addEventListener("change", (e) => handleZipImport(e.target));

  document.querySelectorAll(".rail-btn[data-side]").forEach((btn) => btn.addEventListener("click", () => switchSidebar(btn.dataset.side)));
  document.querySelectorAll(".dtab").forEach((btn) => btn.addEventListener("click", () => {
    document.querySelectorAll(".dtab").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const t = btn.dataset.dtab;
    diagList.classList.toggle("hidden", t !== "diags");
    fixList.classList.toggle("hidden", t !== "fixes");
    logView.classList.toggle("hidden", t !== "log");
  }));
  btnToggleDiag.addEventListener("click", () => {
    const collapsed = diagDrawer.classList.toggle("collapsed");
    btnToggleDiag.textContent = collapsed ? "Show" : "Hide";
  });

  projectSelect.addEventListener("change", () => { if (projectSelect.value) openProject(projectSelect.value); });
  chkShellEscape.addEventListener("change", () => {
    statusShell.textContent = chkShellEscape.checked ? "shell-escape ON (trusted only)" : "-no-shell-escape ON";
    statusShell.style.color = chkShellEscape.checked ? "var(--warn)" : "";
  });
  fileFilter.addEventListener("input", () => renderTree(state.tree, fileTree, fileFilter.value));
  bibFilter.addEventListener("input", () => renderBib(bibFilter.value));
  $("btnRefreshOutline").addEventListener("click", loadOutline);
  $("btnRefreshBib").addEventListener("click", loadBib);
  $("btnRefreshHistory").addEventListener("click", loadHistory);

  document.querySelectorAll("[data-snippet]").forEach((btn) => btn.addEventListener("click", () => insertAtCursor(SNIPPETS[btn.dataset.snippet] || "")));
  document.querySelectorAll("[data-fmt]").forEach((btn) => btn.addEventListener("click", () => {
    const f = btn.dataset.fmt;
    if (f === "bold") wrapSelection("\\textbf{", "}", "text");
    else if (f === "italic") wrapSelection("\\textit{", "}", "text");
    else if (f === "underline") wrapSelection("\\underline{", "}", "text");
    else if (f === "math") wrapSelection("$", "$", "x");
    else if (f === "comment") toggleComment();
  }));
  $("btnUndo").addEventListener("click", () => { editor.focus(); document.execCommand("undo"); });
  $("btnRedo").addEventListener("click", () => { editor.focus(); document.execCommand("redo"); });

  $("uploadInput").addEventListener("change", async () => {
    const input = $("uploadInput");
    if (!state.project || !input.files.length) return;
    const folder = await uiPrompt("Upload Files", "figures", "Target folder inside project:");
    if (folder === null) { input.value = ""; return; }
    try {
      setStatus("Uploading...", "busy");
      for (const file of input.files) {
        const rel = folder.trim() ? `${folder.trim().replace(/^\/|\/$/g, "")}/${file.name}` : file.name;
        await api(`/api/project/${encodeURIComponent(state.project)}/upload?path=${encodeURIComponent(rel)}`, { method: "POST", body: file });
      }
      toast("Upload complete", "ok");
      await openProject(state.project);
    } catch (err) { toast(err.message, "err"); setStatus("Upload failed", "err"); }
    finally { input.value = ""; }
  });

  btnExport.addEventListener("click", () => { if (state.project) window.location.href = `/api/project/${encodeURIComponent(state.project)}/export`; });
  btnCleanCache.addEventListener("click", async () => {
    if (!state.project) return;
    const res = await api(`/api/project/${encodeURIComponent(state.project)}/clean-cache`, { method: "POST" });
    toast(`Cleared ${res.removed} cache files`, "ok");
  });
  btnCompile.addEventListener("click", compileNow);
  btnSave.addEventListener("click", saveActiveFile);

  $("btnNewFile").addEventListener("click", async () => {
    if (!state.project) return;
    const rel = await uiPrompt("New File", "sections/new_section.tex", "Path relative to project root:");
    if (!rel) return;
    await api(`/api/project/${encodeURIComponent(state.project)}/file`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: rel, content: "" }),
    });
    await openProject(state.project); await openFile(rel);
  });
  $("btnNewDir").addEventListener("click", async () => {
    if (!state.project) return;
    const rel = await uiPrompt("New Folder", "figures", "Folder path:");
    if (!rel) return;
    await api(`/api/project/${encodeURIComponent(state.project)}/mkdir`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: rel }),
    });
    await openProject(state.project);
  });
  $("btnRenameFile").addEventListener("click", async () => {
    if (!state.project || !state.activeFile) return;
    const to = await uiPrompt("Rename / Move File", state.activeFile, "New path:");
    if (!to || to === state.activeFile) return;
    await api(`/api/project/${encodeURIComponent(state.project)}/rename`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ from: state.activeFile, to }),
    });
    await openProject(state.project); await openFile(to);
  });
  $("btnDelFile").addEventListener("click", async () => {
    if (!state.project || !state.activeFile) return;
    const ok = await uiConfirm("Move File to Trash?", `Move "${state.activeFile}" safely to .trash/?`, "Delete");
    if (!ok) return;
    await api(`/api/project/${encodeURIComponent(state.project)}/delete`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: state.activeFile }),
    });
    state.activeFile = null; toast("Moved to .trash/", "ok");
    await openProject(state.project);
  });

  $("btnCopyInclude").addEventListener("click", async () => {
    if (!state.activeFile) return;
    await navigator.clipboard.writeText(`\\includegraphics[width=0.85\\linewidth]{${state.activeFile}}`);
    toast("Copied \\includegraphics", "ok");
  });
  $("btnCopyPdfInclude").addEventListener("click", async () => {
    if (!state.activeFile) return;
    await navigator.clipboard.writeText(`\\includegraphics[width=0.85\\linewidth]{${state.activeFile}}`);
    toast("Copied \\includegraphics", "ok");
  });

  editor.addEventListener("input", () => {
    if (state.activeFile) state.dirtyFiles.add(state.activeFile);
    renderTabs(); syncEditorVisuals();
  });
  editor.addEventListener("scroll", () => {
    lineNums.scrollTop = editor.scrollTop;
    highlightLayer.scrollTop = editor.scrollTop;
    highlightLayer.scrollLeft = editor.scrollLeft;
  });
  editor.addEventListener("click", updateCursor);
  editor.addEventListener("keyup", updateCursor);
  editor.addEventListener("keydown", (e) => {
    if (e.key === "Tab") {
      e.preventDefault();
      const tabSz = Math.min(8, Math.max(2, parseInt(localStorage.getItem("texfast_tab_size") || "2", 10) || 2));
      const pad = " ".repeat(tabSz);
      const s = editor.selectionStart;
      const en = editor.selectionEnd;
      const val = editor.value;
      const sel = val.slice(s, en);
      if (!sel.includes("\n") && !e.shiftKey) {
        insertAtCursor(pad);
      } else {
        const lineStart = val.lastIndexOf("\n", s - 1) + 1;
        const lineEndRaw = val.indexOf("\n", en);
        const lineEnd = lineEndRaw === -1 ? val.length : lineEndRaw;
        const lines = val.slice(lineStart, lineEnd).split("\n");
        const nextLines = e.shiftKey
          ? lines.map((ln) => ln.startsWith(pad) ? ln.slice(tabSz) : ln.replace(/^ {1,4}/, ""))
          : lines.map((ln) => pad + ln);
        const next = nextLines.join("\n");
        replaceRangeUndoable(lineStart, lineEnd, next);
        editor.selectionStart = lineStart;
        editor.selectionEnd = lineStart + next.length;
        state.dirtyFiles.add(state.activeFile);
        renderTabs(); syncEditorVisuals();
      }
    }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveActiveFile(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") { e.preventDefault(); findBar.classList.remove("hidden"); findInput.focus(); }
    else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); compileNow(); }
    else if ((e.ctrlKey || e.metaKey) && e.key === "/") { e.preventDefault(); toggleComment(); }
  });

  $("btnFind").addEventListener("click", () => { findBar.classList.remove("hidden"); findInput.focus(); });
  $("btnFindClose").addEventListener("click", () => findBar.classList.add("hidden"));
  $("btnFindNext").addEventListener("click", () => {
    const q = findInput.value;
    if (!q) return;
    let idx = editor.value.indexOf(q, editor.selectionEnd || 0);
    if (idx === -1) idx = editor.value.indexOf(q, 0);
    if (idx !== -1) { editor.focus(); editor.setSelectionRange(idx, idx + q.length); updateCursor(); }
  });
  $("btnReplaceOne").addEventListener("click", () => {
    const q = findInput.value;
    if (!q) return;
    const sel = editor.value.slice(editor.selectionStart, editor.selectionEnd);
    if (sel === q) insertAtCursor(replaceInput.value);
    else $("btnFindNext").click();
  });

  document.querySelectorAll(".resizer").forEach((bar) => {
    bar.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const side = bar.dataset.resize;
      const startX = e.clientX;
      const target = side === "left" ? $("paneLeft") : $("paneRight");
      const startW = target.getBoundingClientRect().width;
      const pdf = $("pdfFrame");
      const prevPdfPE = pdf ? pdf.style.pointerEvents : "";
      const prevCursor = document.body.style.cursor;
      const prevSelect = document.body.style.userSelect;
      if (pdf) pdf.style.pointerEvents = "none";
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";
      const onUp = () => {
        if (pdf) pdf.style.pointerEvents = prevPdfPE;
        document.body.style.cursor = prevCursor;
        document.body.style.userSelect = prevSelect;
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        window.removeEventListener("blur", onUp);
        window.removeEventListener("pointercancel", onUp);
      };
      const onMove = (ev) => {
        if ((ev.buttons & 1) === 0) { onUp(); return; }
        const dx = ev.clientX - startX;
        target.style.width = Math.max(180, Math.min(760, side === "left" ? startW + dx : startW - dx)) + "px";
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
      window.addEventListener("blur", onUp);
      window.addEventListener("pointercancel", onUp);
    });
  });


  function getAiConfig() {
    const provider = ($("aiProviderSelect") && $("aiProviderSelect").value) || "ollama";
    if (provider === "openai_compat") {
      return {
        provider: "openai_compat",
        model: ($("byokModel").value || "gpt-4o-mini").trim(),
        api_url: ($("byokUrl").value || "https://api.openai.com/v1").trim(),
        api_key: ($("byokKey").value || "").trim(),
      };
    }
    if (provider === "team_proxy") {
      return { provider: "team_proxy", model: "", api_url: "", api_key: "" };
    }
    return { provider: "ollama", model: $("aiModelSelect").value || "qwen2.5:3b", api_url: "", api_key: "" };
  }
  const aiProvSel = $("aiProviderSelect");
  const savedProv = localStorage.getItem("texfast_ai_provider");
  if (savedProv) aiProvSel.value = savedProv;
  $("byokUrl").value = localStorage.getItem("texfast_byok_url") || "";
  $("byokModel").value = localStorage.getItem("texfast_byok_model") || "";
  $("byokKey").value = localStorage.getItem("texfast_byok_key") || "";
  function syncAiPanelUi() {
    const prov = aiProvSel.value;
    const lbl = $("aiModelLabel");
    const sel = $("aiModelSelect");
    const pill = $("aiActiveModelPill");
    const runBtn = $("btnAiRun");
    if (prov === "openai_compat") {
      const m = ($("byokModel").value || "gpt-4o-mini").trim();
      if (lbl) lbl.textContent = "Active Model (BYOK API)";
      if (sel) sel.classList.add("hidden");
      if (pill) { pill.textContent = m; pill.classList.remove("hidden"); }
      if (runBtn && !runBtn.disabled) runBtn.textContent = "Ask AI";
    } else if (prov === "team_proxy") {
      if (lbl) lbl.textContent = "Active Model (Team AI Proxy)";
      if (sel) sel.classList.add("hidden");
      if (pill) { pill.textContent = "Server-configured model"; pill.classList.remove("hidden"); }
      if (runBtn && !runBtn.disabled) runBtn.textContent = "Ask Team AI";
    } else {
      if (lbl) lbl.textContent = "Model (Ollama)";
      if (sel) sel.classList.remove("hidden");
      if (pill) pill.classList.add("hidden");
      if (runBtn && !runBtn.disabled) runBtn.textContent = "Ask Local AI";
    }
  }
  const syncByokVis = () => {
    $("byokFields").classList.toggle("hidden", aiProvSel.value !== "openai_compat");
    syncAiPanelUi();
  };
  syncByokVis();
  if ($("btnAiOpenSettings")) $("btnAiOpenSettings").addEventListener("click", () => switchSidebar("settings"));
  aiProvSel.addEventListener("change", () => { localStorage.setItem("texfast_ai_provider", aiProvSel.value); syncByokVis(); });
  $("byokUrl").addEventListener("input", (e) => localStorage.setItem("texfast_byok_url", e.target.value));
  $("byokModel").addEventListener("input", (e) => { localStorage.setItem("texfast_byok_model", e.target.value); syncAiPanelUi(); });
  $("byokKey").addEventListener("input", (e) => localStorage.setItem("texfast_byok_key", e.target.value));

  showHome();

  // ---------------- v0.8 Collaboration: Presence, SSE, Share, Locks, Blame, Comments ----------------
  function renderPresence() {
    const strip = $("presenceStrip");
    const onlineList = $("onlineList");
    const onlineCount = $("onlineCount");
    const users = state.presence || [];
    if (onlineCount) onlineCount.textContent = String(users.length);
    if (strip) {
      strip.innerHTML = "";
      for (const u of users.slice(0, 6)) {
        const dot = document.createElement("span");
        dot.className = "presence-dot";
        dot.style.background = u.color || "#3b82f6";
        dot.textContent = (u.author || u.name || "?").slice(0, 1).toUpperCase();
        dot.title = `${u.author || u.name || "Guest"}${u.file ? " — " + u.file : ""}`;
        strip.appendChild(dot);
      }
    }
    if (onlineList) {
      onlineList.innerHTML = users.length ? "" : `<div class="draft-note">Only you right now.</div>`;
      for (const u of users) {
        const row = document.createElement("div");
        row.className = "share-card";
        row.innerHTML = `<div class="share-card-top"><span><span style="display:inline-block;width:8px;height:8px;border-radius:999px;background:${escapeHtml(u.color || "#3b82f6")};margin-right:6px;"></span><strong>${escapeHtml(u.author || u.name || "Guest")}</strong></span><span class="diag-meta">${escapeHtml(u.file || "")}</span></div>`;
        onlineList.appendChild(row);
      }
    }
  }

  function renderBlameGutter() {
    const bg = $("blameGutter");
    if (!bg) return;
    if (!state.blameVisible) { bg.classList.add("hidden"); return; }
    bg.classList.remove("hidden");
    const total = Math.max(1, editor.value.split("\n").length);
    const out = [];
    for (let i = 0; i < total; i++) {
      const b = state.blameLines[i];
      out.push(b ? `${String(b.author || "").slice(0, 8).padEnd(8)} ${String(b.ts || "").slice(-5)}` : "");
    }
    bg.textContent = out.join("\n");
    bg.scrollTop = editor.scrollTop;
  }

  function updateLockButton() {
    const btn = $("btnLockFile");
    if (!btn) return;
    const info = state.activeFile ? state.locks[state.activeFile] : null;
    if (info) {
      btn.textContent = info.author === state.userName ? "Unlock" : `Locked (${info.author})`;
      btn.classList.add("btn-active-toggle");
    } else {
      btn.textContent = "Lock";
      btn.classList.remove("btn-active-toggle");
    }
  }

  function renderShares() {
    const sec = $("shareSection");
    const list = $("shareList");
    if (!sec || !list) return;
    if (state.role !== "owner") { sec.classList.add("hidden"); return; }
    sec.classList.remove("hidden");
    list.innerHTML = state.shares.length ? "" : `<div class="draft-note">No share links yet.</div>`;
    for (const s of state.shares) {
      const url = `${window.location.origin}/?share=${encodeURIComponent(s.token)}`;
      const card = document.createElement("div");
      card.className = "share-card";
      card.innerHTML = `<div class="share-card-top"><strong>${escapeHtml(s.role.toUpperCase())}</strong><span class="diag-meta">${escapeHtml(s.created || "")}</span></div>`;
      const acts = document.createElement("div");
      acts.className = "share-card-actions";
      const copyBtn = document.createElement("button"); copyBtn.type = "button"; copyBtn.textContent = "Copy Link";
      copyBtn.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(url); toast("Share link copied", "ok"); }
        catch { toast(url, "info"); }
      });
      const revBtn = document.createElement("button"); revBtn.type = "button"; revBtn.textContent = "Revoke";
      revBtn.addEventListener("click", async () => {
        await api(`/api/project/${encodeURIComponent(state.project)}/share-revoke`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: s.token }),
        });
        toast("Share link revoked", "ok");
        await refreshCollab();
      });
      acts.appendChild(copyBtn); acts.appendChild(revBtn);
      card.appendChild(acts);
      list.appendChild(card);
    }
  }

  function renderComments() {
    const list = $("commentList");
    if (!list) return;
    list.innerHTML = state.comments.length ? "" : `<div class="draft-note">No review comments yet.</div>`;
    for (const c of state.comments) {
      const card = document.createElement("div");
      card.className = `comment-card${c.resolved ? " resolved" : ""}`;
      card.innerHTML = `<div class="comment-card-top"><strong>${escapeHtml(c.author || "Guest")}</strong><span class="diag-meta">${escapeHtml(c.file)}:${c.line}</span></div><div class="comment-text">${escapeHtml(c.text)}</div>`;
      const acts = document.createElement("div");
      acts.className = "share-card-actions";
      const jumpBtn = document.createElement("button"); jumpBtn.type = "button"; jumpBtn.textContent = "Go";
      jumpBtn.addEventListener("click", () => openFile(c.file, "", c.line));
      const resBtn = document.createElement("button"); resBtn.type = "button"; resBtn.textContent = c.resolved ? "Reopen" : "Resolve";
      resBtn.addEventListener("click", async () => {
        await api(`/api/project/${encodeURIComponent(state.project)}/comment-resolve`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: c.id, resolved: !c.resolved }),
        });
        await refreshCollab();
      });
      acts.appendChild(jumpBtn); acts.appendChild(resBtn);
      card.appendChild(acts);
      list.appendChild(card);
    }
  }

  async function refreshCollab() {
    if (!state.project) return;
    try {
      const d = await api(`/api/project/${encodeURIComponent(state.project)}/collab?path=${encodeURIComponent(state.activeFile || "")}`);
      state.role = d.role || "owner";
      state.shares = d.shares || [];
      state.locks = d.locks || {};
      state.comments = d.comments || [];
      state.presence = d.presence || [];
      state.blameLines = d.blame || [];
      const rb = $("roleBadge"); if (rb) rb.textContent = state.role[0].toUpperCase() + state.role.slice(1);
      renderPresence(); renderShares(); renderComments(); renderBlameGutter(); updateLockButton();
    } catch { /* ignore when not in project */ }
  }

  async function sendPresence() {
    if (!state.project) return;
    try {
      const d = await api(`/api/project/${encodeURIComponent(state.project)}/presence`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: state.clientId, name: state.userName, color: state.userColor, file: state.activeFile || "" }),
      });
      state.presence = d.users || [];
      renderPresence();
    } catch { /* ignore */ }
  }

  function connectCollabStream() {
    if (state.sse) { state.sse.close(); state.sse = null; }
    if (!state.project) return;
    const qs = state.shareToken ? `?share=${encodeURIComponent(state.shareToken)}` : "";
    const es = new EventSource(`/api/project/${encodeURIComponent(state.project)}/events${qs}`);
    es.onmessage = async (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "presence") { state.presence = msg.data.users || []; renderPresence(); }
        else if (msg.type === "lock") { state.locks = msg.data.locks || {}; updateLockButton(); }
        else if (msg.type === "comment" || msg.type === "comment_resolved") { await refreshCollab(); }
        else if (msg.type === "file_saved" && msg.data.client_id !== state.clientId) {
          const f = msg.data.file;
          if (f === state.activeFile) {
            if (!state.dirtyFiles.has(f)) {
              await openFile(f);
              toast(`${msg.data.author} updated ${f}`, "info");
            } else {
              toast(`${msg.data.author} saved ${f} — click to reload`, "info", "Reload", () => openFile(f));
            }
          }
          await refreshCollab();
        }
      } catch { /* ignore */ }
    };
    state.sse = es;
    sendPresence();
    refreshCollab();
  }

  // Wire collaboration controls
  const _cname = $("collabName"), _ccolor = $("collabColor");
  if (_cname) {
    _cname.value = state.userName;
    _cname.addEventListener("change", () => {
      state.userName = _cname.value.trim() || "Editor";
      localStorage.setItem("tf_user_name", state.userName);
      sendPresence();
    });
  }
  if (_ccolor) {
    _ccolor.value = state.userColor;
    _ccolor.addEventListener("input", () => {
      state.userColor = _ccolor.value;
      localStorage.setItem("tf_user_color", state.userColor);
      sendPresence();
    });
  }
  if ($("btnCreateShare")) {
    $("btnCreateShare").addEventListener("click", async () => {
      if (!state.project) return;
      const role = $("shareRole").value;
      await api(`/api/project/${encodeURIComponent(state.project)}/share-create`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role }),
      });
      toast(`Created ${role} share link`, "ok");
      await refreshCollab();
    });
  }
  if ($("btnAddComment")) {
    $("btnAddComment").addEventListener("click", async () => {
      if (!state.project || !state.activeFile) return;
      const text = ($("commentText").value || "").trim();
      if (!text) return;
      const line = editor.value.slice(0, editor.selectionStart).split("\n").length;
      await api(`/api/project/${encodeURIComponent(state.project)}/comment`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file: state.activeFile, line, text, author: state.userName, color: state.userColor }),
      });
      $("commentText").value = "";
      toast(`Comment added on line ${line}`, "ok");
      await refreshCollab();
    });
  }
  if ($("btnBlame")) {
    $("btnBlame").addEventListener("click", async () => {
      state.blameVisible = !state.blameVisible;
      $("btnBlame").classList.toggle("btn-active-toggle", state.blameVisible);
      if (state.blameVisible) await refreshCollab();
      renderBlameGutter();
    });
  }
  if ($("btnLockFile")) {
    $("btnLockFile").addEventListener("click", async () => {
      if (!state.project || !state.activeFile) return;
      try {
        const r = await api(`/api/project/${encodeURIComponent(state.project)}/lock`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ file: state.activeFile, author: state.userName, color: state.userColor }),
        });
        toast(r.locked ? `Locked ${state.activeFile}` : `Unlocked ${state.activeFile}`, "ok");
        await refreshCollab();
      } catch (err) {
        toast(err.message, "err");
      }
    });
  }
  editor.addEventListener("scroll", () => { const bg = $("blameGutter"); if (bg && state.blameVisible) bg.scrollTop = editor.scrollTop; });
  setInterval(() => { if (state.project) sendPresence(); }, 15000);

  if ($("btnPdfEmptyCompile")) $("btnPdfEmptyCompile").addEventListener("click", compileNow);

  // ---------------- v1.9.2 Git & GitHub Sync ----------------
  async function refreshGit() {
    if (!state.project || !$("gitStatusLine")) return;
    try {
      const [st, hist, auth] = await Promise.all([
        api(`/api/project/${encodeURIComponent(state.project)}/git-status`),
        api(`/api/project/${encodeURIComponent(state.project)}/git-history`),
        api(`/api/git/auth-status`),
      ]);
      const ab = $("gitAuthBadge");
      const bc = $("btnGitConnect");
      if (ab) ab.textContent = auth.connected ? (auth.method === "gh_cli" ? "GitHub: Connected (CLI)" : "GitHub: Connected") : "GitHub: Not connected";
      if (bc) bc.textContent = auth.connected ? "Switch / Sign Out" : "Connect GitHub";
      const sl = $("gitStatusLine");
      const ri = $("gitRemoteInput");
      if (!st.available) { sl.textContent = "Git is not installed on this system."; return; }
      if (!st.is_repo) {
        sl.textContent = "Not a Git repo yet. Click Init Git to start syncing.";
        if ($("btnGitInit")) $("btnGitInit").classList.remove("hidden");
      } else {
        sl.textContent = `${st.branch} · ${st.changed_count || 0} changed file(s)`;
        if (ri && !ri.value && st.remote) ri.value = st.remote;
        if ($("btnGitInit")) $("btnGitInit").classList.add("hidden");
      }
      const cb = $("gitConflictsBox");
      if (cb) {
        const cfiles = st.conflict_files || [];
        if (!cfiles.length) {
          cb.classList.add("hidden");
          cb.innerHTML = "";
        } else {
          cb.classList.remove("hidden");
          cb.innerHTML = `<div class="draft-note" style="color:#f87171;font-weight:600;margin-bottom:4px;">Merge conflicts (${cfiles.length}) — pick a version:</div>`;
          for (const cf of cfiles) {
            const card = document.createElement("div");
            card.className = "comment-card";
            card.innerHTML = `<div class="comment-card-top"><strong>${escapeHtml(cf.path)}</strong><span class="diag-meta">${cf.blocks} block(s)</span></div>`
              + (cf.preview ? `<div class="comment-text" style="font-size:11px;opacity:.85;">${escapeHtml(cf.preview)}</div>` : "")
              + `<div class="collab-share-row" style="margin-top:5px;">`
              + `<button type="button" data-gfix="ours">Keep Mine</button>`
              + `<button type="button" data-gfix="theirs">Keep Theirs</button>`
              + `<button type="button" data-gfix="both">Keep Both</button>`
              + `</div>`;
            card.querySelectorAll("[data-gfix]").forEach((btn) => {
              btn.addEventListener("click", async () => {
                const strategy = btn.getAttribute("data-gfix");
                try {
                  const res = await api(`/api/project/${encodeURIComponent(state.project)}/git-resolve`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ path: cf.path, strategy }),
                  });
                  toast(res.remaining_conflicts ? `Resolved ${cf.path} (${res.remaining_conflicts} left)` : `All conflicts resolved! Click Push to save.`, "ok");
                  await openProject(state.project);
                  await refreshGit();
                } catch (err) { toast(err.message, "err"); }
              });
            });
            cb.appendChild(card);
          }
        }
      }
      const gl = $("gitHistoryList");
      if (gl) {
        const items = hist.items || [];
        gl.innerHTML = items.length ? "" : `<div class="draft-note">No commits yet.</div>`;
        for (const c of items.slice(0, 8)) {
          const row = document.createElement("div");
          row.className = "comment-card";
          row.innerHTML = `<div class="comment-card-top"><strong>${escapeHtml(c.author)}</strong><span class="diag-meta">${escapeHtml(c.when)}</span></div><div class="comment-text">${escapeHtml(c.message)}</div>`;
          gl.appendChild(row);
        }
      }
    } catch { /* ignore */ }
  }
  if ($("btnGitInit")) $("btnGitInit").addEventListener("click", async () => {
    try { await api(`/api/project/${encodeURIComponent(state.project)}/git-init`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); toast("Git initialized with clean .gitignore", "ok"); await refreshGit(); }
    catch (err) { toast(err.message, "err"); }
  });
  if ($("btnGitSaveRemote")) $("btnGitSaveRemote").addEventListener("click", async () => {
    const url = ($("gitRemoteInput").value || "").trim();
    try { await api(`/api/project/${encodeURIComponent(state.project)}/git-remote`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) }); toast("GitHub remote saved", "ok"); await refreshGit(); }
    catch (err) { toast(err.message, "err"); }
  });
  if ($("btnGitPull")) $("btnGitPull").addEventListener("click", async () => {
    try { const r = await api(`/api/project/${encodeURIComponent(state.project)}/git-pull`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); toast(r.output || "Pulled latest changes", "ok"); await openProject(state.project); await refreshGit(); }
    catch (err) { toast(err.message, "err"); }
  });
  if ($("btnGitPush")) $("btnGitPush").addEventListener("click", async () => {
    const message = ($("gitCommitMsg").value || "Update project").trim();
    try {
      const r = await api(`/api/project/${encodeURIComponent(state.project)}/git-push`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, author: state.userName, push: true }),
      });
      toast(r.note || "Synced to GitHub", "ok");
      await refreshGit();
    } catch (err) { toast(err.message, "err"); }
  });

  if ($("btnHomeCloneGit")) $("btnHomeCloneGit").addEventListener("click", async () => {
    const url = await uiPrompt("Clone from GitHub", "", "Paste your Private GitHub https:// or git@ repo URL:");
    if (!url || !url.trim()) return;
    const guessed = url.trim().replace(/\/+$/, "").split("/").pop().split(":").pop().replace(/\.git$/, "") || "team_project";
    const name = await uiPrompt("Project Folder Name", guessed, "Local folder name inside ~/TeXFastProjects/:");
    if (!name || !name.trim()) return;
    try {
      toast("Cloning repository...", "info");
      const res = await api("/api/projects/clone-git", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: url.trim(), name: name.trim() }),
      });
      toast(`Cloned ${res.name || name}`, "ok");
      await loadProjects();
      if (res.name) await openProject(res.name);
    } catch (err) { toast(err.message, "err"); }
  });

  if ($("btnGitConnect")) $("btnGitConnect").addEventListener("click", async () => {
    try {
      const auth = await api("/api/git/auth-status");
      if (auth.connected && auth.method === "saved_token") {
        await api("/api/git/auth-logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        toast("Signed out of saved GitHub token", "ok");
        await refreshGit();
        return;
      }
      const token = await uiPrompt(
        "Connect GitHub (No Terminal)",
        "",
        "Open github.com/settings/tokens/new?scopes=repo → click Generate token → paste it here (stored privately on your laptop only):"
      );
      if (!token || !token.trim()) return;
      await api("/api/git/auth-token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: token.trim() }),
      });
      toast("GitHub connected! You can now Clone, Pull, and Push.", "ok");
      await refreshGit();
    } catch (err) { toast(err.message, "err"); }
  });


  // ---------------- v1.9.2 Project Organization, Template Search & Rich Settings ----------------
  document.querySelectorAll("#homeStatusChips [data-pfilter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.pFilter = btn.dataset.pfilter;
      document.querySelectorAll("#homeStatusChips [data-pfilter]").forEach((b) => b.classList.toggle("active", b === btn));
      renderHomeProjects();
    });
  });
  if ($("btnShowMoreProjects")) $("btnShowMoreProjects").addEventListener("click", () => {
    state.showAllProjects = !state.showAllProjects;
    renderHomeProjects();
  });
  if ($("tplSearch")) $("tplSearch").addEventListener("input", (e) => {
    state.tplQuery = e.target.value || "";
    renderTemplates();
  });

  // Rich Editor Settings (persisted in localStorage)
  let autoSaveTimer = null;
  function applyEditorPrefs() {
    const tabSize = Number(localStorage.getItem("texfast_tab_size") || "2");
    const wordWrap = (localStorage.getItem("texfast_word_wrap") ?? "0") === "1";
    const spell = localStorage.getItem("texfast_spellcheck") === "1";
    const autoSec = Number(localStorage.getItem("texfast_autosave_s") || "0");
    const defEng = localStorage.getItem("texfast_default_engine") || "auto";

    if ($("selTabSize")) $("selTabSize").value = String(tabSize);
    if ($("chkWordWrap")) $("chkWordWrap").checked = wordWrap;
    if ($("chkSpellCheck")) $("chkSpellCheck").checked = spell;
    if ($("selAutoSave")) $("selAutoSave").value = String(autoSec);
    if ($("selDefaultEngine")) $("selDefaultEngine").value = defEng;
    if ($("engineSelect") && !state.project) $("engineSelect").value = defEng;

    const ed = $("editor");
    const hl = document.querySelector(".highlight-layer");
    const ws = wordWrap ? "pre-wrap" : "pre";
    const ow = wordWrap ? "break-word" : "normal";
    if (ed) {
      ed.style.tabSize = String(tabSize);
      ed.style.whiteSpace = ws;
      ed.style.overflowWrap = ow;
      ed.style.wordBreak = wordWrap ? "break-word" : "normal";
      ed.spellcheck = spell;
    }
    if (hl) {
      hl.style.tabSize = String(tabSize);
      hl.style.whiteSpace = ws;
      hl.style.overflowWrap = ow;
      hl.style.wordBreak = wordWrap ? "break-word" : "normal";
    }
    if (autoSaveTimer) { clearInterval(autoSaveTimer); autoSaveTimer = null; }
    if (autoSec > 0) {
      autoSaveTimer = setInterval(() => {
        if (state.project && state.dirtyFiles && state.dirtyFiles.size > 0) {
          for (const rel of Array.from(state.dirtyFiles)) {
            if (rel === state.activeFile) {
              saveActiveFile().catch(() => {});
            } else {
              const key = bufKey(state.project, rel);
              if (Object.prototype.hasOwnProperty.call(state.tabBuffers, key)) {
                const payload = { path: rel, content: state.tabBuffers[key], author: state.userName, color: state.userColor, client_id: state.clientId };
                if (state.fileVersions[key]) payload.base_version = state.fileVersions[key];
                api(`/api/project/${encodeURIComponent(state.project)}/file`, {
                  method: "POST", headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(payload),
                }).then((res) => {
                  if (res && res.version) state.fileVersions[key] = res.version;
                  delete state.tabBuffers[key];
                  state.dirtyFiles.delete(rel);
                  renderTabs();
                }).catch(() => {});
              }
            }
          }
        }
      }, autoSec * 1000);
    }
  }
  applyEditorPrefs();
  if ($("selTabSize")) $("selTabSize").addEventListener("change", (e) => { localStorage.setItem("texfast_tab_size", e.target.value); applyEditorPrefs(); });
  if ($("chkWordWrap")) $("chkWordWrap").addEventListener("change", (e) => { localStorage.setItem("texfast_word_wrap", e.target.checked ? "1" : "0"); applyEditorPrefs(); });
  if ($("chkSpellCheck")) $("chkSpellCheck").addEventListener("change", (e) => { localStorage.setItem("texfast_spellcheck", e.target.checked ? "1" : "0"); applyEditorPrefs(); });
  if ($("selAutoSave")) $("selAutoSave").addEventListener("change", (e) => { localStorage.setItem("texfast_autosave_s", e.target.value); applyEditorPrefs(); toast(Number(e.target.value) > 0 ? `Auto-save every ${e.target.value}s` : "Auto-save turned off", "ok"); });
  if ($("selDefaultEngine")) $("selDefaultEngine").addEventListener("change", (e) => { localStorage.setItem("texfast_default_engine", e.target.value); if ($("engineSelect")) $("engineSelect").value = e.target.value; toast(`Default engine: ${e.target.value}`, "ok"); });
  if ($("btnResetSettings")) $("btnResetSettings").addEventListener("click", () => {
    ["texfast_font_size", "texfast_tab_size", "texfast_word_wrap", "texfast_spellcheck", "texfast_autosave_s", "texfast_default_engine"].forEach((k) => localStorage.removeItem(k));
    if ($("rngFontSize")) { $("rngFontSize").value = "12.5"; applyFontSize("12.5"); }
    applyEditorPrefs();
    toast("Editor settings reset to defaults", "ok");
  });


  // Prevent external PDF hyperlinks (e.g. inside Chrome's PDF viewer in --app mode)
  // from silently replacing the entire TeXFast Studio window with no Back button.
  window.addEventListener("beforeunload", (e) => {
    const inPdfFrame = document.activeElement === pdfFrame;
    if ((state.dirtyFiles && state.dirtyFiles.size > 0) || inPdfFrame) {
      e.preventDefault();
      e.returnValue = inPdfFrame
        ? "A link inside the PDF tried to leave TeXFast Studio. Click Cancel to stay in your editor."
        : "You have unsaved changes in TeXFast Studio.";
    }
  });
  if ($("btnReloadPdf")) {
    $("btnReloadPdf").addEventListener("click", () => {
      if (!state.project) return;
      pdfFrame.src = `/api/project/${encodeURIComponent(state.project)}/pdf?t=${Date.now()}`;
      toast("PDF preview reloaded", "ok");
    });
  }


  // ---------------- v1.9.2 SyncTeX (PDF <-> Code Click-to-Jump) ----------------
  state.syncTexMode = false;
  state.syncTexPage = 1;
  state.syncTexPages = 1;
  state.syncTexPageW = 595.28;
  state.syncTexPageH = 841.89;

  async function refreshSyncTexPage(targetPage = null) {
    if (!state.project) return;
    if (targetPage) state.syncTexPage = targetPage;
    try {
      const st = await api(`/api/project/${encodeURIComponent(state.project)}/synctex-status`);
      if (!st.pdftoppm_available) {
        toast("Install poppler-utils (pdftoppm) for clickable SyncTeX view.", "err");
        return;
      }
      if (!st.pdf_exists) {
        toast("Compile your project first.", "err");
        return;
      }
      state.syncTexPages = Math.max(1, st.pages || 1);
      state.syncTexPage = Math.min(Math.max(1, state.syncTexPage), state.syncTexPages);
      state.syncTexPageW = st.page_w_pt || 595.28;
      state.syncTexPageH = st.page_h_pt || 841.89;
      if ($("syncPageInput")) { $("syncPageInput").value = String(state.syncTexPage); $("syncPageInput").max = String(state.syncTexPages); }
      if ($("syncPageTotal")) $("syncPageTotal").textContent = `/ ${state.syncTexPages}`;
      if (!st.synctex_exists) toast("Click Recompile once to generate SyncTeX data for click-to-jump.", "err");
      const tok = state.shareToken ? `&share=${encodeURIComponent(state.shareToken)}` : "";
      $("pdfSyncImg").src = `/api/project/${encodeURIComponent(state.project)}/pdf-page-png?page=${state.syncTexPage}&dpi=144&t=${Date.now()}${tok}`;
      if ($("pdfSyncMarker")) $("pdfSyncMarker").classList.add("hidden");
    } catch (err) {
      toast(err.message || "Could not load SyncTeX page", "err");
    }
  }

  function setSyncTexMode(enabled) {
    state.syncTexMode = !!enabled;
    const btn = $("btnSyncTexMode");
    if (btn) btn.classList.toggle("btn-active-toggle", state.syncTexMode);
    if ($("pdfSyncNav")) $("pdfSyncNav").classList.toggle("hidden", !state.syncTexMode);
    if ($("pdfFrame")) $("pdfFrame").classList.toggle("hidden", state.syncTexMode);
    if ($("pdfSyncStage")) $("pdfSyncStage").classList.toggle("hidden", !state.syncTexMode);
    if (state.syncTexMode) refreshSyncTexPage();
  }

  if ($("btnSyncTexMode")) $("btnSyncTexMode").addEventListener("click", () => setSyncTexMode(!state.syncTexMode));
  if ($("btnSyncPrev")) $("btnSyncPrev").addEventListener("click", () => { if (state.syncTexPage > 1) refreshSyncTexPage(state.syncTexPage - 1); });
  if ($("btnSyncNext")) $("btnSyncNext").addEventListener("click", () => { if (state.syncTexPage < state.syncTexPages) refreshSyncTexPage(state.syncTexPage + 1); });
  document.addEventListener("keydown", (e) => {
    if (!state.syncTexMode) return;
    const tag = (document.activeElement && document.activeElement.tagName || "").toUpperCase();
    if (tag === "TEXTAREA" || tag === "INPUT" || tag === "SELECT") return;
    if ((e.key === "PageDown" || e.key === "ArrowRight") && state.syncTexPage < state.syncTexPages) {
      e.preventDefault(); refreshSyncTexPage(state.syncTexPage + 1);
    } else if ((e.key === "PageUp" || e.key === "ArrowLeft") && state.syncTexPage > 1) {
      e.preventDefault(); refreshSyncTexPage(state.syncTexPage - 1);
    }
  });
  if ($("syncPageInput")) {
    const _goSyncPage = (val) => {
      const n = Math.min(Math.max(1, parseInt(val, 10) || 1), state.syncTexPages);
      refreshSyncTexPage(n);
    };
    $("syncPageInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); _goSyncPage(e.target.value); }
    });
    $("syncPageInput").addEventListener("change", (e) => _goSyncPage(e.target.value));
  }

  if ($("pdfSyncImg")) $("pdfSyncImg").addEventListener("click", async (e) => {
    if (!state.project) return;
    const rect = e.target.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const xPt = ((e.clientX - rect.left) / rect.width) * state.syncTexPageW;
    const yPt = ((e.clientY - rect.top) / rect.height) * state.syncTexPageH;
    try {
      const res = await api(`/api/project/${encodeURIComponent(state.project)}/synctex-inverse?page=${state.syncTexPage}&x=${xPt.toFixed(1)}&y=${yPt.toFixed(1)}`);
      if (res && res.ok) {
        await openFile(res.file, "", res.line);
        toast(`Jumped to ${res.file}:${res.line}`, "ok");
      }
    } catch (err) {
      toast(err.message || "No source line found there — try Recompile once.", "err");
    }
  });

  if ($("btnJumpPdf")) $("btnJumpPdf").addEventListener("click", async () => {
    if (!state.project || !state.activeFile) return;
    const lineNo = editor.value.slice(0, editor.selectionStart || 0).split("\n").length;
    try {
      const res = await api(`/api/project/${encodeURIComponent(state.project)}/synctex-forward?file=${encodeURIComponent(state.activeFile)}&line=${lineNo}`);
      if (res && res.ok) {
        if (!state.syncTexMode) setSyncTexMode(true);
        await refreshSyncTexPage(res.page);
        const marker = $("pdfSyncMarker");
        if (marker && res.page_h_pt) {
          const pct = Math.min(98, Math.max(2, (res.y_pt / res.page_h_pt) * 100));
          marker.style.top = `${pct}%`;
          marker.classList.remove("hidden");
          setTimeout(() => marker.classList.add("hidden"), 3500);
        }
        toast(`PDF page ${res.page}`, "ok");
      }
    } catch (err) {
      toast(err.message || "No SyncTeX match yet — click Recompile once.", "err");
    }
  });


  // ---------------- v1.9.2 Guide & Bug Report ----------------
  async function buildBugReportText(userNote = "") {
    let info = { version: "1.9.2", os: navigator.platform || "unknown", python: "unknown", tools: {} };
    try { info = await api("/api/system-info"); } catch (_) {}
    const toolStr = Object.entries(info.tools || {}).map(([k, v]) => `${k}:${v ? "ok" : "missing"}`).join(", ");
    const projLine = state.project ? `Active project open: yes (diagnostics: ${(state.lastDiags || []).length}, SyncTeX mode: ${!!state.syncTexMode})` : "Active project open: no";
    return [
      `## TeXFast Studio Bug Report (v${info.version})`,
      "",
      "### What happened",
      (userNote || "(Describe what happened and how to reproduce it)").trim(),
      "",
      "### Safe System Diagnostics (no .tex content included)",
      `- OS: ${info.os}`,
      `- Python: ${info.python}`,
      `- Tools: ${toolStr || "n/a"}`,
      `- ${projLine}`,
      `- Viewport: ${window.innerWidth}x${window.innerHeight}`,
    ].join("\n");
  }

  async function openBugReport(noteElId = null) {
    const note = noteElId && $(noteElId) ? $(noteElId).value : "";
    const body = await buildBugReportText(note);
    const savedRepo = localStorage.getItem("texfast_bug_repo_url");
    const repoBase = (($("bugRepoUrl") && $("bugRepoUrl").value.trim()) || savedRepo || "https://github.com/pradip43/texfast-studio/issues/new");
    localStorage.setItem("texfast_bug_repo_url", repoBase);
    const title = encodeURIComponent(`[Bug] ${(note.trim().slice(0, 60) || "Issue in TeXFast Studio v1.9.2")}`);
    const url = `${repoBase}${repoBase.includes("?") ? "&" : "?"}title=${title}&body=${encodeURIComponent(body)}`;
    window.open(url, "_blank", "noopener,noreferrer");
    toast("Opened GitHub bug report draft (no private files included).", "ok");
  }

  async function copyBugReport(noteElId = null) {
    const note = noteElId && $(noteElId) ? $(noteElId).value : "";
    const body = await buildBugReportText(note);
    try {
      await navigator.clipboard.writeText(body);
      toast("Bug report copied to clipboard!", "ok");
    } catch (_) {
      toast("Could not copy automatically — select text manually.", "err");
    }
  }

  if ($("btnHomeBugSubmit")) $("btnHomeBugSubmit").addEventListener("click", () => openBugReport("homeBugDesc"));
  if ($("btnHomeBugCopy")) $("btnHomeBugCopy").addEventListener("click", () => copyBugReport("homeBugDesc"));
  if ($("btnEdBugSubmit")) $("btnEdBugSubmit").addEventListener("click", () => openBugReport(null));
  if ($("btnEdBugCopy")) $("btnEdBugCopy").addEventListener("click", () => copyBugReport(null));
  const savedBugUrl = localStorage.getItem("texfast_bug_repo_url");
  if (savedBugUrl && $("bugRepoUrl")) $("bugRepoUrl").value = savedBugUrl;

  // ---------------- v1.9.2 Smart Ranked LaTeX Autocomplete ----------------
  const AC_PACKAGES = [
    ["amsmath", "Align, equations & math"],
    ["amssymb", "Math symbols (\\mathbb, \\lesssim)"],
    ["amsfonts", "Extra math fonts"],
    ["mathtools", "Extended amsmath (\\coloneqq)"],
    ["siunitx", "SI units & numbers (\\qty, \\SI, \\num)"],
    ["mhchem", "Chemistry formulas (\\ce, \\pu)"],
    ["physics", "Derivatives & bras/kets (\\dv, \\ket)"],
    ["bm", "Bold math symbols (\\bm)"],
    ["graphicx", "Include images (\\includegraphics)"],
    ["geometry", "Page margins & layout"],
    ["fancyhdr", "Custom headers & footers"],
    ["enumitem", "Custom lists (itemize/enumerate)"],
    ["booktabs", "Professional tables (\\toprule)"],
    ["tabularx", "Auto-width tables"],
    ["longtable", "Multi-page tables"],
    ["multirow", "Merge table rows"],
    ["colortbl", "Colored table cells/rows"],
    ["array", "Enhanced table columns"],
    ["multicol", "Multi-column layout"],
    ["wrapfig", "Text wrapped around figures"],
    ["subcaption", "Subfigures & subcaptions"],
    ["caption", "Customize figure/table captions"],
    ["float", "Strict [H] float placement"],
    ["placeins", "\\FloatBarrier control"],
    ["xcolor", "Text & box colors"],
    ["tikz", "Vector diagrams & drawings"],
    ["pgfplots", "Publication-grade plots"],
    ["circuitikz", "Circuit diagrams"],
    ["tcolorbox", "Styled colored callout boxes"],
    ["listings", "Syntax-highlighted code blocks"],
    ["minted", "Pygments code highlighting"],
    ["hyperref", "Clickable PDF links & bookmarks"],
    ["cleveref", "Smart refs (\\cref, \\Cref)"],
    ["url", "Clean URL wrapping"],
    ["natbib", "Author-year citations (\\citet)"],
    ["biblatex", "Modern BibLaTeX citations"],
    ["cite", "Sorted compressed citations"],
    ["microtype", "Subtle typography improvements"],
    ["setspace", "Line spacing (1.5x, double)"],
    ["parskip", "Paragraph spacing without indent"],
    ["fontspec", "System fonts (XeLaTeX/LuaLaTeX)"],
    ["polyglossia", "Multilingual/Nepali (Xe/Lua)"],
    ["unicode-math", "Unicode math fonts"],
    ["babel", "Language hyphenation"],
    ["inputenc", "UTF-8 input (pdfLaTeX)"],
    ["fontenc", "Font encoding (T1)"],
    ["pdflscape", "Landscape PDF pages"],
    ["adjustbox", "Resize/align boxes & tables"],
    ["algorithm", "Floating algorithm blocks"],
    ["algpseudocode", "Pseudocode formatting"],
    ["xstring", "String utilities"],
    ["fontawesome5", "Vector icons (\\faIcon)"],
    ["lipsum", "Placeholder sample text"],
    ["titlesec", "Custom section headings"],
    ["tocloft", "Table of contents styling"],
    ["pdfpages", "Embed external PDF pages"],
    ["epstopdf", "Convert EPS to PDF"],
    ["svg", "Embed SVG figures"],
    ["csquotes", "Smart quotation marks"],
    ["appendix", "Formatted appendices"],
    ["amsthm", "Theorem, lemma & proof styles"],
    ["cancel", "Cross out math terms"],
    ["upgreek", "Upright Greek letters"],
    ["esint", "Extended integral symbols"],
  ];

  const AC_ENVS = [
    ["document", "Main document body"],
    ["figure", "Floating figure container"],
    ["table", "Floating table container"],
    ["tabular", "Basic grid table"],
    ["tabularx", "Fixed-width wrapping table"],
    ["longtable", "Multi-page table"],
    ["align", "Numbered aligned equations"],
    ["align*", "Unnumbered aligned equations"],
    ["equation", "Numbered equation"],
    ["equation*", "Unnumbered equation"],
    ["gather", "Centered multi-line equations"],
    ["multline", "Long split equation"],
    ["cases", "Piecewise math cases"],
    ["pmatrix", "Matrix with parentheses"],
    ["bmatrix", "Matrix with brackets"],
    ["itemize", "Bullet list"],
    ["enumerate", "Numbered list"],
    ["description", "Term-definition list"],
    ["abstract", "Paper abstract"],
    ["center", "Centered block"],
    ["minipage", "Side-by-side mini box"],
    ["multicols", "Multi-column text block"],
    ["wrapfigure", "Figure with wrapped text"],
    ["subfigure", "Subfigure inside figure"],
    ["tikzpicture", "TikZ vector drawing"],
    ["axis", "PGFPlots chart axis"],
    ["tcolorbox", "Styled colored box"],
    ["lstlisting", "Source code listing"],
    ["verbatim", "Raw unformatted text"],
    ["quote", "Indented quotation"],
    ["proof", "Mathematical proof"],
    ["theorem", "Theorem environment"],
    ["lemma", "Lemma environment"],
    ["frame", "Beamer presentation slide"],
    ["columns", "Beamer column layout"],
  ];

  const AC_COMMANDS = [
    ["\\usepackage", "Load a LaTeX package"],
    ["\\documentclass", "Set document class"],
    ["\\begin", "Start an environment"],
    ["\\end", "Close an environment"],
    ["\\section", "Major section heading"],
    ["\\subsection", "Subsection heading"],
    ["\\subsubsection", "Sub-subsection heading"],
    ["\\chapter", "Chapter heading (book/report)"],
    ["\\part", "Part heading"],
    ["\\input", "Inline another .tex file"],
    ["\\include", "Chapter include (supports Draft mode)"],
    ["\\includeonly", "Draft compile subset of \\include files"],
    ["\\includegraphics", "Insert image file"],
    ["\\caption", "Figure or table caption"],
    ["\\label", "Define cross-reference label"],
    ["\\ref", "Reference a label"],
    ["\\eqref", "Reference an equation"],
    ["\\cref", "Smart reference (cleveref)"],
    ["\\cite", "Cite a BibTeX entry"],
    ["\\citet", "Textual citation (natbib)"],
    ["\\citep", "Parenthetical citation (natbib)"],
    ["\\bibliography", "Include .bib database"],
    ["\\bibliographystyle", "Set citation style"],
    ["\\textbf", "Bold text"],
    ["\\textit", "Italic text"],
    ["\\emph", "Emphasized text"],
    ["\\underline", "Underlined text"],
    ["\\texttt", "Monospace code text"],
    ["\\textcolor", "Colored text"],
    ["\\href", "Clickable hyperlink with label"],
    ["\\url", "Clickable formatted URL"],
    ["\\footnote", "Add footnote"],
    ["\\frac", "Fraction numerator/denominator"],
    ["\\dfrac", "Display-style fraction"],
    ["\\sqrt", "Square root"],
    ["\\sum", "Summation symbol"],
    ["\\int", "Integral symbol"],
    ["\\lim", "Limit operator"],
    ["\\partial", "Partial derivative symbol"],
    ["\\infty", "Infinity symbol"],
    ["\\alpha", "Greek alpha"],
    ["\\beta", "Greek beta"],
    ["\\gamma", "Greek gamma"],
    ["\\delta", "Greek delta"],
    ["\\theta", "Greek theta"],
    ["\\lambda", "Greek lambda"],
    ["\\sigma", "Greek sigma"],
    ["\\omega", "Greek omega"],
    ["\\mathbb", "Blackboard bold (\\mathbb{R})"],
    ["\\mathcal", "Calligraphic math letter"],
    ["\\text", "Normal text inside math"],
    ["\\qty", "Quantity with SI unit (siunitx v3)"],
    ["\\unit", "SI unit (siunitx v3)"],
    ["\\SI", "Value with SI unit (siunitx)"],
    ["\\si", "SI unit only (siunitx)"],
    ["\\num", "Formatted number (siunitx)"],
    ["\\ce", "Chemical formula (mhchem)"],
    ["\\toprule", "Table top rule (booktabs)"],
    ["\\midrule", "Table mid rule (booktabs)"],
    ["\\bottomrule", "Table bottom rule (booktabs)"],
    ["\\newpage", "Force page break"],
    ["\\clearpage", "Flush floats and break page"],
    ["\\tableofcontents", "Insert table of contents"],
    ["\\maketitle", "Render document title block"],
    ["\\title", "Document title"],
    ["\\author", "Document author"],
    ["\\date", "Document date"],
    ["\\newcommand", "Define custom macro"],
    ["\\renewcommand", "Redefine existing macro"],
    ["\\geometry", "Configure page margins"],
    ["\\sisetup", "Configure siunitx options"],
    ["\\hypersetup", "Configure hyperref link colors"],
  ];

  // Fast bounded Levenshtein distance for typo-tolerant ranking
  function acEditDist(a, b) {
    if (a === b) return 0;
    const m = a.length, n = b.length;
    if (Math.abs(m - n) > 3) return 99;
    const dp = Array.from({ length: n + 1 }, (_, j) => j);
    for (let i = 1; i <= m; i++) {
      let prev = dp[0];
      dp[0] = i;
      for (let j = 1; j <= n; j++) {
        const cur = dp[j];
        dp[j] = Math.min(dp[j] + 1, dp[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1));
        prev = cur;
      }
    }
    return dp[n];
  }

  function acScore(candidate, query) {
    const c = candidate.toLowerCase().replace(/^\\/, "");
    const q = query.toLowerCase().replace(/^\\/, "");
    if (!q) return 50;
    if (c === q) return 100;
    if (c.startsWith(q)) return 90 - Math.min(20, c.length - q.length);
    const idx = c.indexOf(q);
    if (idx !== -1) return 68 - Math.min(18, idx + (c.length - q.length) * 0.2);
    // Subsequence check
    let qi = 0;
    for (let i = 0; i < c.length && qi < q.length; i++) if (c[i] === q[qi]) qi++;
    if (qi === q.length) return 45 - Math.min(15, c.length - q.length);
    // Typo tolerance via edit distance (for queries >= 3 chars)
    if (q.length >= 3) {
      const target = c.slice(0, Math.max(q.length + 1, q.length));
      const d = Math.min(acEditDist(q, c), acEditDist(q, target));
      if (d <= (q.length >= 6 ? 2 : 1)) return 36 - d * 10;
    }
    return -1;
  }

  function initAutocomplete() {
    const wrap = editor && editor.closest(".editor-wrap");
    if (!wrap || !editor) return;
    const popup = document.createElement("div");
    popup.id = "acPopup";
    popup.className = "ac-popup hidden";
    wrap.appendChild(popup);

    let items = [];
    let activeIdx = 0;
    let ctx = null; // { start, end, kind }

    function hide() {
      popup.classList.add("hidden");
      items = [];
      ctx = null;
    }

    function detectContext(force = false) {
      const pos = editor.selectionStart;
      if (pos !== editor.selectionEnd) return null;
      const before = editor.value.slice(0, pos);
      // 1. Inside \usepackage[...]{..., foo
      const mPkg = before.match(/\\usepackage(?:\[[^\]]*\])?\{([^}]*)$/);
      if (mPkg) {
        const parts = mPkg[1].split(",");
        const tok = parts[parts.length - 1].replace(/^\s+/, "");
        if (tok.length >= 1 || force) {
          return { kind: "pkg", query: tok, start: pos - tok.length, end: pos, list: AC_PACKAGES };
        }
      }
      // 2. Inside \begin{foo or \end{foo
      const mEnv = before.match(/\\(begin|end)\{([A-Za-z0-9*]*)$/);
      if (mEnv) {
        const tok = mEnv[2];
        if (tok.length >= 1 || force) {
          return { kind: "env", query: tok, start: pos - tok.length, end: pos, list: AC_ENVS };
        }
      }
      // 3. \command
      const mCmd = before.match(/(\\[A-Za-z@]*)$/);
      if (mCmd) {
        const tok = mCmd[1];
        if (tok.length >= 2 || force) {
          return { kind: "cmd", query: tok, start: pos - tok.length, end: pos, list: AC_COMMANDS };
        }
      }
      return null;
    }

    function render() {
      popup.innerHTML = "";
      items.forEach((it, idx) => {
        const row = document.createElement("div");
        row.className = "ac-item" + (idx === activeIdx ? " active" : "");
        row.innerHTML = `<span class="ac-label">${escapeHtml(it[0])}</span><span class="ac-desc">${escapeHtml(it[1])}</span>`;
        row.addEventListener("mousedown", (e) => {
          e.preventDefault();
          applySelection(idx);
        });
        popup.appendChild(row);
      });
      // Position below current line inside .editor-wrap
      const upToCursor = editor.value.slice(0, editor.selectionStart);
      const lineIdx = upToCursor.split("\n").length - 1;
      const lineH = parseFloat(getComputedStyle(editor).lineHeight) || 20;
      const topRaw = 10 + (lineIdx + 1) * lineH - editor.scrollTop;
      const maxTop = Math.max(8, wrap.clientHeight - 236);
      const top = topRaw > maxTop ? Math.max(8, topRaw - lineH - Math.min(230, items.length * 28 + 10)) : Math.max(8, topRaw);
      const col = upToCursor.length - upToCursor.lastIndexOf("\n") - 1;
      const left = Math.max(54, Math.min(wrap.clientWidth - 280, 56 + col * 7.4 - editor.scrollLeft));
      popup.style.top = `${Math.round(top)}px`;
      popup.style.left = `${Math.round(left)}px`;
      popup.classList.remove("hidden");
    }

    function applySelection(idx) {
      if (!ctx || !items[idx]) return;
      const val = items[idx][0];
      const after = editor.value.slice(ctx.end);
      let insertText = val;
      if ((ctx.kind === "pkg" || ctx.kind === "env") && !after.startsWith("}") && !after.startsWith(",")) {
        insertText = val + "}";
      }
      if (typeof replaceRangeUndoable === "function") {
        replaceRangeUndoable(ctx.start, ctx.end, insertText);
      } else {
        editor.setRangeText(insertText, ctx.start, ctx.end, "end");
      }
      hide();
      editor.focus();
      if (typeof updateHighlight === "function") updateHighlight();
    }

    function refresh(force = false) {
      const detected = detectContext(force);
      if (!detected) { hide(); return; }
      const seen = new Set();
      const ranked = [];
      for (const entry of detected.list) {
        if (seen.has(entry[0])) continue;
        seen.add(entry[0]);
        const sc = acScore(entry[0], detected.query);
        if (sc >= 0) ranked.push([sc, entry]);
      }
      ranked.sort((a, b) => b[0] - a[0] || a[1][0].length - b[1][0].length || a[1][0].localeCompare(b[1][0]));
      items = ranked.slice(0, 10).map((r) => r[1]);
      if (!items.length) { hide(); return; }
      ctx = detected;
      activeIdx = 0;
      render();
    }

    editor.addEventListener("input", () => refresh(false));
    editor.addEventListener("scroll", hide);
    editor.addEventListener("blur", () => setTimeout(hide, 120));
    editor.addEventListener("keydown", (e) => {
      if (e.ctrlKey && e.code === "Space") {
        e.preventDefault();
        refresh(true);
        return;
      }
      if (popup.classList.contains("hidden")) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        activeIdx = (activeIdx + 1) % items.length;
        render();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        activeIdx = (activeIdx - 1 + items.length) % items.length;
        render();
      } else if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        e.stopImmediatePropagation();
        applySelection(activeIdx);
      } else if (e.key === "Escape") {
        e.preventDefault();
        hide();
      }
    }, true);
  }
  initAutocomplete();

})();
