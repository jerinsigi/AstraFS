"use strict";

const state = {
  data: null,
  viewMode: "grid",
  selected: new Set(),
  pendingZipNames: [],
};

// DOM Elements
const currentPathEl = document.getElementById("currentPath");
const diskPathEl = document.getElementById("diskPath");
const backBtn = document.getElementById("backBtn");
const rootBtn = document.getElementById("rootBtn");
const fileGrid = document.getElementById("fileGrid");
const emptyState = document.getElementById("emptyState");
const itemCountEl = document.getElementById("itemCount");

const searchInput = document.getElementById("searchInput");
const searchBtn = document.getElementById("searchBtn");
const clearSearchBtn = document.getElementById("clearSearchBtn");
const searchResultsSection = document.getElementById("searchResultsSection");
const searchMeta = document.getElementById("searchMeta");
const searchResultsList = document.getElementById("searchResultsList");
const closeSearchResults = document.getElementById("closeSearchResults");

const visualizerPanel = document.getElementById("visualizerPanel");
const toggleVisualizerBtn = document.getElementById("toggleVisualizerBtn");
const stackVisualizer = document.getElementById("stackVisualizer");
const azGridVisualizer = document.getElementById("azGridVisualizer");
const azBucketsDetail = document.getElementById("azBucketsDetail");
const graphVisualizer = document.getElementById("graphVisualizer");

const gridViewBtn = document.getElementById("gridViewBtn");
const listViewBtn = document.getElementById("listViewBtn");

const selectAllCheckbox = document.getElementById("selectAllCheckbox");
const bulkBar = document.getElementById("bulkBar");
const bulkCountEl = document.getElementById("bulkCount");

const toastEl = document.getElementById("toast");
let toastTimer = null;

function showToast(message, type = "success") {
  toastEl.textContent = message;
  toastEl.className = `toast ${type}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastEl.classList.add("hidden");
  }, 3000);
}

async function apiRequest(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const payload = await res.json();
  if (!res.ok || !payload.ok) {
    throw new Error(payload.error || "Request failed");
  }
  return payload;
}

function openModal(id) {
  document.getElementById(id).classList.remove("hidden");
}

function closeModal(id) {
  document.getElementById(id).classList.add("hidden");
}

// Close buttons & backdrop click
document.querySelectorAll(".modal-close").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(btn.dataset.close));
});
document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) backdrop.classList.add("hidden");
  });
});

// Load & Render State
async function loadState() {
  try {
    const data = await apiRequest("/api/state");
    renderState(data);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderState(data) {
  state.data = data;
  state.selected.clear();
  updateBulkBar();
  currentPathEl.textContent = data.path;
  diskPathEl.textContent = data.cwd_fs_path || data.root_dir || "";
  backBtn.disabled = data.at_root;
  rootBtn.disabled = data.at_root;

  renderItems(data.items || []);
  renderVisualizer(data.visualizer || {});
}

function updateBulkBar() {
  const count = state.selected.size;
  bulkCountEl.textContent = `${count} selected`;
  bulkBar.classList.toggle("hidden", count === 0);
  const items = (state.data && state.data.items) || [];
  selectAllCheckbox.checked = items.length > 0 && count === items.length;
}

function getIcon(type) {
  if (type === "folder") return "📁";
  if (type === "shortcut") return "🔗";
  return "📄";
}

function renderItems(items) {
  fileGrid.innerHTML = "";
  fileGrid.classList.toggle("list-view", state.viewMode === "list");
  itemCountEl.textContent = `${items.length} item${items.length === 1 ? "" : "s"}`;

  if (items.length === 0) {
    emptyState.classList.remove("hidden");
    return;
  }
  emptyState.classList.add("hidden");

  items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "fs-card";

    let subtitle = "";
    let subClass = "fs-sub";
    if (item.type === "folder") {
      subtitle = `${item.child_count ?? 0} item(s)`;
    } else if (item.type === "shortcut") {
      subtitle = `→ ${item.target_path || item.target_name}`;
      subClass += " shortcut-target";
    } else {
      subtitle = formatBytes(item.size ?? 0);
    }

    const isZip = item.type === "file" && item.name.toLowerCase().endsWith(".zip");
    const zipActionBtn = isZip
      ? `<button class="icon-btn unzip-btn" title="Extract (Unzip)">📦</button>`
      : item.type !== "shortcut"
      ? `<button class="icon-btn zip-btn" title="Compress to .zip">🗜️</button>`
      : "";
    const downloadBtn =
      item.type !== "shortcut"
        ? `<button class="icon-btn dl-btn" title="Download">⬇</button>`
        : "";

    card.innerHTML = `
      <div class="fs-card-left">
        <input type="checkbox" class="item-checkbox" ${state.selected.has(item.name) ? "checked" : ""} />
        <span class="fs-icon">${getIcon(item.type)}</span>
        <div class="fs-meta">
          <div class="fs-name" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</div>
          <div class="${subClass}">${escapeHtml(subtitle)}</div>
        </div>
      </div>
      <div class="fs-actions">
        ${downloadBtn}
        ${zipActionBtn}
        <button class="icon-btn rename-btn" title="Rename">✏️</button>
        <button class="icon-btn transfer-btn" title="Copy / Move">📋</button>
        <button class="icon-btn danger rm-btn" title="Delete (rm)">🗑️</button>
      </div>
    `;

    card.addEventListener("click", () => handleItemClick(item));
    const checkbox = card.querySelector(".item-checkbox");
    checkbox.addEventListener("click", (e) => {
      e.stopPropagation();
      if (checkbox.checked) state.selected.add(item.name);
      else state.selected.delete(item.name);
      updateBulkBar();
    });

    const dlBtn = card.querySelector(".dl-btn");
    if (dlBtn) {
      dlBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        window.location.href = `/api/download?name=${encodeURIComponent(item.name)}`;
      });
    }

    const zipBtn = card.querySelector(".zip-btn");
    if (zipBtn) {
      zipBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openZipModal([item.name]);
      });
    }

    const unzipBtn = card.querySelector(".unzip-btn");
    if (unzipBtn) {
      unzipBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        await handleUnzip(item.name);
      });
    }

    card.querySelector(".rename-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      openRenameModal(item.name);
    });

    card.querySelector(".transfer-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      openTransferModal(item.name);
    });

    card.querySelector(".rm-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      handleDelete(item.name);
    });

    fileGrid.appendChild(card);
  });
}

function renderVisualizer(viz) {
  // 1. Navigation Stack
  const stack = viz.stack || [];
  stackVisualizer.innerHTML = "";
  stack.forEach((frame, idx) => {
    const isTop = idx === stack.length - 1;
    const div = document.createElement("div");
    div.className = `stack-frame${isTop ? " top" : ""}`;
    div.innerHTML = `
      <span>${escapeHtml(frame.name)}</span>
      <span class="stack-badge">${isTop ? "TOP (cwd)" : idx === 0 ? "BASE" : `#${idx}`}</span>
    `;
    stackVisualizer.appendChild(div);
  });

  // 2. A-Z Lookup Array
  const az = viz.az_index || [];
  azGridVisualizer.innerHTML = "";
  azBucketsDetail.innerHTML = "";

  az.forEach((slot) => {
    const cell = document.createElement("div");
    cell.className = `az-cell${slot.count > 0 ? " occupied" : ""}`;
    cell.title = `Index ${slot.index} ('${slot.letter}'): ${slot.count} node(s)`;
    cell.innerHTML = `
      <span>${slot.letter}</span>
      <span class="az-cell-count">${slot.count > 0 ? slot.count : "·"}</span>
    `;
    azGridVisualizer.appendChild(cell);

    if (slot.count > 0) {
      const row = document.createElement("div");
      row.className = "az-bucket-row";
      const names = slot.nodes.map((n) => `${getIcon(n.type)} ${escapeHtml(n.name)}`).join(" → ");
      row.innerHTML = `<span class="az-bucket-key">[${slot.index}:${slot.letter}]</span> ${names} → null`;
      azBucketsDetail.appendChild(row);
    }
  });

  if (azBucketsDetail.children.length === 0) {
    azBucketsDetail.innerHTML = `<div class="muted" style="font-size:0.76rem;">All 26 buckets are None.</div>`;
  }

  // 3. Graph Connections (Shortcuts)
  const shortcuts = viz.shortcuts || [];
  graphVisualizer.innerHTML = "";
  if (shortcuts.length === 0) {
    graphVisualizer.innerHTML = `<div class="muted" style="font-size:0.76rem;">No shortcut edges created yet.</div>`;
  } else {
    shortcuts.forEach((sc) => {
      const edge = document.createElement("div");
      edge.className = "graph-edge";
      edge.innerHTML = `
        <span>🔗 ${escapeHtml(sc.from_name)}</span>
        <span class="graph-arrow">──▶</span>
        <span>📁 ${escapeHtml(sc.to_path)}</span>
      `;
      graphVisualizer.appendChild(edge);
    });
  }
}

// Interactions
async function handleItemClick(item) {
  if (item.type === "folder" || item.type === "shortcut") {
    await navigateTo(item.name);
  } else if (item.type === "file") {
    try {
      const fileData = await apiRequest(`/api/file?name=${encodeURIComponent(item.name)}`);
      document.getElementById("viewFileTitle").textContent = `📄 ${item.name}`;
      document.getElementById("editFileName").value = item.name;
      const contentBox = document.getElementById("editFileContent");
      const saveBtn = document.querySelector("#editFileForm button[type='submit']");
      contentBox.value = fileData.content || "";
      contentBox.readOnly = Boolean(fileData.is_binary);
      saveBtn.disabled = Boolean(fileData.is_binary);
      openModal("viewFileModal");
    } catch (err) {
      showToast(err.message, "error");
    }
  }
}

async function navigateTo(target) {
  try {
    const data = await apiRequest("/api/cd", {
      method: "POST",
      body: JSON.stringify({ target }),
    });
    renderState(data);
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleDelete(name) {
  if (!confirm(`Permanently delete '${name}' from your computer?`)) return;
  try {
    const data = await apiRequest("/api/rm", {
      method: "DELETE",
      body: JSON.stringify({ name }),
    });
    renderState(data);
    showToast(`Deleted '${name}' from disk`);
  } catch (err) {
    showToast(err.message, "error");
  }
}

// Toolbar Buttons
backBtn.addEventListener("click", () => navigateTo(".."));
rootBtn.addEventListener("click", () => navigateTo("/"));

gridViewBtn.addEventListener("click", () => {
  state.viewMode = "grid";
  gridViewBtn.classList.add("active");
  listViewBtn.classList.remove("active");
  if (state.data) renderItems(state.data.items || []);
});

listViewBtn.addEventListener("click", () => {
  state.viewMode = "list";
  listViewBtn.classList.add("active");
  gridViewBtn.classList.remove("active");
  if (state.data) renderItems(state.data.items || []);
});

toggleVisualizerBtn.addEventListener("click", () => {
  const collapsed = visualizerPanel.classList.toggle("collapsed");
  toggleVisualizerBtn.textContent = collapsed ? "DS Panel ◂" : "DS Panel ▸";
});

// Mount & Sync
document.getElementById("mountBtn").addEventListener("click", () => {
  document.getElementById("mountPathInput").value = (state.data && state.data.root_dir) || "";
  openModal("mountModal");
  document.getElementById("mountPathInput").focus();
});

document.getElementById("mountForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const path = document.getElementById("mountPathInput").value.trim();
  try {
    const data = await apiRequest("/api/mount", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
    closeModal("mountModal");
    renderState(data);
    showToast(`Mounted '${data.root_dir}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("syncBtn").addEventListener("click", async () => {
  try {
    const data = await apiRequest("/api/sync", { method: "POST" });
    renderState(data);
    showToast("Synced with disk");
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Create Folder
document.getElementById("newFolderBtn").addEventListener("click", () => {
  document.getElementById("folderNameInput").value = "";
  openModal("folderModal");
  document.getElementById("folderNameInput").focus();
});

document.getElementById("folderForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("folderNameInput").value.trim();
  try {
    const data = await apiRequest("/api/mkdir", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
    closeModal("folderModal");
    renderState(data);
    showToast(`Created folder '${name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Create File
document.getElementById("newFileBtn").addEventListener("click", () => {
  document.getElementById("fileNameInput").value = "";
  document.getElementById("fileContentInput").value = "";
  openModal("fileModal");
  document.getElementById("fileNameInput").focus();
});

document.getElementById("fileForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("fileNameInput").value.trim();
  const content = document.getElementById("fileContentInput").value;
  try {
    const data = await apiRequest("/api/touch", {
      method: "POST",
      body: JSON.stringify({ name, content }),
    });
    closeModal("fileModal");
    renderState(data);
    showToast(`Created file '${name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Edit File
document.getElementById("editFileForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("editFileName").value;
  const content = document.getElementById("editFileContent").value;
  try {
    const data = await apiRequest("/api/file", {
      method: "PUT",
      body: JSON.stringify({ name, content }),
    });
    closeModal("viewFileModal");
    renderState(data);
    showToast(`Saved '${name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Create Shortcut
document.getElementById("newShortcutBtn").addEventListener("click", () => {
  document.getElementById("shortcutNameInput").value = "";
  const select = document.getElementById("shortcutTargetSelect");
  select.innerHTML = "";
  const folders = (state.data && state.data.folders) || [];
  folders.forEach((f) => {
    const opt = document.createElement("option");
    opt.value = f.id;
    opt.textContent = `${f.path} (id:${f.id})`;
    select.appendChild(opt);
  });
  openModal("shortcutModal");
  document.getElementById("shortcutNameInput").focus();
});

document.getElementById("shortcutForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("shortcutNameInput").value.trim();
  const target = document.getElementById("shortcutTargetSelect").value;
  try {
    const data = await apiRequest("/api/ln", {
      method: "POST",
      body: JSON.stringify({ name, target }),
    });
    closeModal("shortcutModal");
    renderState(data);
    showToast(`Created shortcut '${name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Search (find)
async function performSearch() {
  const q = searchInput.value.trim();
  if (!q) {
    searchResultsSection.classList.add("hidden");
    clearSearchBtn.classList.add("hidden");
    return;
  }
  try {
    const res = await apiRequest(`/api/find?q=${encodeURIComponent(q)}`);
    clearSearchBtn.classList.remove("hidden");
    searchResultsSection.classList.remove("hidden");
    const bucketInfo = res.bucket
      ? `A–Z Bucket [${res.bucket_index}:${res.bucket}]`
      : "Graph BFS";
    searchMeta.textContent = `find "${res.query}" · ${bucketInfo} · ${res.results.length} match(es)`;

    searchResultsList.innerHTML = "";
    if (res.results.length === 0) {
      searchResultsList.innerHTML = `<div class="muted" style="font-size:0.84rem;">No matching items found.</div>`;
    } else {
      res.results.forEach((item) => {
        const row = document.createElement("div");
        row.className = "search-result-item";
        row.innerHTML = `
          <span>${getIcon(item.type)} <strong>${escapeHtml(item.name)}</strong></span>
          <code>${escapeHtml(item.path)}</code>
        `;
        searchResultsList.appendChild(row);
      });
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

searchBtn.addEventListener("click", performSearch);
searchInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") performSearch();
});

function clearSearch() {
  searchInput.value = "";
  searchResultsSection.classList.add("hidden");
  clearSearchBtn.classList.add("hidden");
}
clearSearchBtn.addEventListener("click", clearSearch);
closeSearchResults.addEventListener("click", clearSearch);

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// Bulk Selection & Actions
selectAllCheckbox.addEventListener("change", () => {
  const items = (state.data && state.data.items) || [];
  state.selected.clear();
  if (selectAllCheckbox.checked) {
    items.forEach((i) => state.selected.add(i.name));
  }
  renderItems(items);
  updateBulkBar();
});

document.getElementById("bulkClearBtn").addEventListener("click", () => {
  state.selected.clear();
  renderItems((state.data && state.data.items) || []);
  updateBulkBar();
});

document.getElementById("bulkZipBtn").addEventListener("click", () => {
  if (state.selected.size === 0) return;
  openZipModal(Array.from(state.selected));
});

document.getElementById("bulkDeleteBtn").addEventListener("click", async () => {
  const names = Array.from(state.selected);
  if (names.length === 0) return;
  if (!confirm(`Permanently delete ${names.length} selected item(s) from your computer?`)) return;
  try {
    const data = await apiRequest("/api/rm-bulk", {
      method: "POST",
      body: JSON.stringify({ names }),
    });
    renderState(data);
    showToast(`Deleted ${names.length} item(s)`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Upload
const uploadInput = document.getElementById("uploadInput");
document.getElementById("uploadBtn").addEventListener("click", () => uploadInput.click());
uploadInput.addEventListener("change", async () => {
  if (!uploadInput.files.length) return;
  const formData = new FormData();
  Array.from(uploadInput.files).forEach((f) => formData.append("files", f));
  try {
    const res = await fetch("/api/upload", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.error || "Upload failed");
    renderState(data);
    showToast(`Uploaded ${data.uploaded.length} file(s)`);
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    uploadInput.value = "";
  }
});

// Rename
function openRenameModal(name) {
  document.getElementById("renameOldName").value = name;
  document.getElementById("renameNewInput").value = name;
  openModal("renameModal");
  document.getElementById("renameNewInput").focus();
}

document.getElementById("renameForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const old_name = document.getElementById("renameOldName").value;
  const new_name = document.getElementById("renameNewInput").value.trim();
  try {
    const data = await apiRequest("/api/rename", {
      method: "POST",
      body: JSON.stringify({ old_name, new_name }),
    });
    closeModal("renameModal");
    renderState(data);
    showToast(`Renamed '${old_name}' → '${new_name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Copy / Move
function openTransferModal(name) {
  document.getElementById("transferTitle").textContent = `Copy / Move '${name}'`;
  document.getElementById("transferItemName").value = name;
  const select = document.getElementById("transferTargetSelect");
  select.innerHTML = "";
  const folders = (state.data && state.data.folders) || [];
  folders.forEach((f) => {
    const opt = document.createElement("option");
    opt.value = f.id;
    opt.textContent = `${f.path} (id:${f.id})`;
    select.appendChild(opt);
  });
  openModal("transferModal");
}

document.getElementById("transferForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("transferItemName").value;
  const action = document.getElementById("transferActionSelect").value;
  const target = document.getElementById("transferTargetSelect").value;
  try {
    const data = await apiRequest(`/api/${action}`, {
      method: "POST",
      body: JSON.stringify({ name, target }),
    });
    closeModal("transferModal");
    renderState(data);
    showToast(`${action === "move" ? "Moved" : "Copied"} '${name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Zip & Unzip
function openZipModal(names) {
  state.pendingZipNames = names;
  const defaultName = names.length === 1 ? `${names[0]}.zip` : "archive.zip";
  document.getElementById("zipArchiveInput").value = defaultName;
  openModal("zipModal");
  document.getElementById("zipArchiveInput").focus();
}

document.getElementById("zipForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const archive_name = document.getElementById("zipArchiveInput").value.trim();
  try {
    const data = await apiRequest("/api/zip", {
      method: "POST",
      body: JSON.stringify({ names: state.pendingZipNames, archive_name }),
    });
    closeModal("zipModal");
    renderState(data);
    showToast(`Created '${data.created.name}'`);
  } catch (err) {
    showToast(err.message, "error");
  }
});

async function handleUnzip(name) {
  try {
    const data = await apiRequest("/api/unzip", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
    renderState(data);
    showToast(`Extracted '${name}' → '${data.extracted_to}/'`);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Initial boot
loadState();
