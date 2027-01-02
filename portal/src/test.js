// The page for testing a demo: upload one .dem, list the demos and their status, show the players
// of one demo with their score. Browser defaults only, no styles.

const API = `${window.location.protocol}//${window.location.hostname}:8080`;

/**
 * @typedef {{ hash: string, status: string, reason: string | null, updated: number, map: string | null }} DemoRow
 * @typedef {{ name: string | null, player: string, score: number | null, shown: string, flagged: boolean | null, earlier_maps: number | null }} PlayerRow
 */

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

/**
 * @param {string[]} headers
 * @param {(string | Node)[][]} rows
 */
function table(headers, rows) {
  const t = el("table");
  t.border = "1";
  const head = el("tr");
  for (const h of headers) {
    head.append(el("th", h));
  }
  t.append(head);
  for (const row of rows) {
    const tr = el("tr");
    for (const cell of row) {
      const td = el("td");
      td.append(cell);
      tr.append(td);
    }
    t.append(tr);
  }
  return t;
}

/**
 * @param {Response} response
 */
async function errorText(response) {
  try {
    const body = await response.json();
    return `${response.status}: ${body.error}`;
  } catch {
    return `${response.status}`;
  }
}

const root = document.getElementById("test");
if (!root) {
  throw new Error("Missing #test mount point");
}

const file = el("input");
file.type = "file";
file.accept = ".dem";
const upload = el("button", "Upload");
const uploadStatus = el("p");
const refresh = el("button", "Refresh");
const demos = el("div");
const detail = el("div");

root.append(
  el("h1", "Test a demo"),
  file,
  upload,
  uploadStatus,
  el("h2", "Demos"),
  refresh,
  demos,
  detail,
);

upload.addEventListener("click", async () => {
  const chosen = file.files?.[0];
  if (!chosen) {
    uploadStatus.textContent = "Choose a .dem file first.";
    return;
  }
  const form = new FormData();
  form.append("demo", chosen);
  uploadStatus.textContent = "Uploading...";
  try {
    const response = await fetch(`${API}/demos`, { method: "POST", body: form });
    if (!response.ok) {
      uploadStatus.textContent = `Upload refused: ${await errorText(response)}`;
      return;
    }
    const body = await response.json();
    uploadStatus.textContent = `Received: ${body.hash} (${body.status})`;
    await listDemos();
  } catch (err) {
    uploadStatus.textContent = `Upload failed: ${err}`;
  }
});

refresh.addEventListener("click", () => {
  listDemos();
});

async function listDemos() {
  try {
    const response = await fetch(`${API}/demos`);
    if (!response.ok) {
      demos.textContent = `Cannot list the demos: ${await errorText(response)}`;
      return;
    }
    /** @type {DemoRow[]} */
    const rows = await response.json();
    if (rows.length === 0) {
      demos.textContent = "No demo yet.";
      return;
    }
    demos.replaceChildren(
      table(
        ["Demo", "Map", "Status", "Reason", "Updated"],
        rows.map((row) => {
          const open = el("button", row.hash);
          open.addEventListener("click", () => {
            showDemo(row.hash);
          });
          return [
            open,
            row.map ?? "",
            row.status,
            row.reason ?? "",
            new Date(row.updated * 1000).toLocaleString(),
          ];
        }),
      ),
    );
  } catch (err) {
    demos.textContent = `Cannot reach the API: ${err}`;
  }
}

/** The last demo asked for. A reply or an error for an earlier request is ignored. */
let demoRequest = 0;

/**
 * @param {string} hash
 */
async function showDemo(hash) {
  const request = ++demoRequest;
  const current = () => request === demoRequest;
  try {
    const response = await fetch(`${API}/demos/${hash}`);
    if (!current()) return;
    if (!response.ok) {
      const text = await errorText(response);
      if (current()) detail.textContent = `Cannot read the demo: ${text}`;
      return;
    }
    const body = await response.json();
    if (!current()) return;
    /** @type {PlayerRow[]} */
    const players = body.players;
    const title = el("h2", `Demo ${hash}`);
    const status = el("p", `Status: ${body.status}${body.reason ? ` (${body.reason})` : ""}`);
    if (players.length === 0) {
      detail.replaceChildren(title, status, el("p", "No players stored for this demo yet."));
      return;
    }
    detail.replaceChildren(
      title,
      status,
      el(
        "p",
        "Score: 1 - typicality, not a probability. Near 1: plays like in their earlier games. Flagged: far from them.",
      ),
      table(
        ["Name", "Player (hashed)", "Score", "Flagged"],
        players.map((p) => [
          p.name ?? "",
          p.player,
          p.shown,
          p.flagged === null ? "" : p.flagged ? "yes" : "no",
        ]),
      ),
    );
  } catch (err) {
    if (current()) detail.textContent = `Cannot reach the API: ${err}`;
  }
}

listDemos();
