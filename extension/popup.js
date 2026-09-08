const JOBS_URL = "http://localhost:5000/jobs";
const SHUTDOWN_URL = "http://localhost:5000/shutdown";
const SHUTDOWN_TOKEN_URL = "http://localhost:5000/shutdown-token";
const POLL_INTERVAL_MS = 1500;
const BADGE_CLEAR_DELAY_MS = 3000;

const STAGE_LABELS = {
  queued: "🕐 Queued",
  downloading: "⬇️ Downloading",
  queued_for_transcription: "⏸️ Waiting to transcribe",
  transcribing: "⏳ Transcribing",
  done: "✅ Done",
  failed: "❌ Failed",
};

function scrapeTikTokPage() {
  // Runs in the page context via chrome.scripting.executeScript.
  // TikTok's markup uses these data-e2e attributes as of 2026; if scraping
  // starts returning empty description, inspect the page (right click the
  // caption -> Inspect) to find the current attribute names and update the
  // selector below.
  const url = location.href;
  const descriptionEl = document.querySelector(
    '[data-e2e="browse-video-desc"], [data-e2e="video-desc"]'
  );
  const description = descriptionEl ? descriptionEl.innerText.trim() : "";

  // The creator handle is reliably encoded in the URL itself
  // (https://www.tiktok.com/@<handle>/video/<id>) — more stable than
  // TikTok's DOM markup, which is what actually broke here. Only fall
  // back to DOM scraping if the URL doesn't match that shape.
  const handleMatch = url.match(/\/@([^/?]+)/);
  let creator = handleMatch ? `@${handleMatch[1]}` : "";
  if (!creator) {
    const creatorEl = document.querySelector(
      '[data-e2e="browse-username"], [data-e2e="video-author-uniqueid"]'
    );
    creator = creatorEl ? creatorEl.innerText.trim() : "";
  }

  return { url, description, creator };
}

function isTikTokVideoUrl(url) {
  if (!url) return false;
  try {
    const hostname = new URL(url).hostname.toLowerCase();
    return (hostname === "tiktok.com" || hostname.endsWith(".tiktok.com")) && url.includes("/video/");
  } catch {
    return false;
  }
}

async function setBadge(text, color) {
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
  setTimeout(() => chrome.action.setBadgeText({ text: "" }), BADGE_CLEAR_DELAY_MS);
}

async function queueCurrentTab() {
  const statusEl = document.getElementById("queue-status");
  const button = document.getElementById("queue-btn");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });

  if (!isTikTokVideoUrl(tab && tab.url)) {
    statusEl.textContent = "Not a TikTok video page.";
    await setBadge("✗", "#cc0000");
    return;
  }

  button.disabled = true;
  statusEl.textContent = "Queuing…";
  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: scrapeTikTokPage,
    });
    if (!result || !result.url) {
      throw new Error("scrape returned no url");
    }
    console.log("FoodTok Recipe Extractor: scraped", result);

    const response = await fetch(JOBS_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(result),
    });
    if (response.status === 409) {
      statusEl.textContent = "Already queued or processed.";
      await setBadge("=", "#888888");
      return;
    }
    if (!response.ok) {
      const body = await response.text().catch(() => "<no body>");
      throw new Error(`backend responded ${response.status}: ${body}`);
    }

    statusEl.textContent = "Queued!";
    await setBadge("✓", "#2e7d32");
    refresh();
  } catch (err) {
    console.error("FoodTok Recipe Extractor:", err);
    statusEl.textContent = "Failed to queue — is the backend running?";
    await setBadge("✗", "#cc0000");
  } finally {
    button.disabled = false;
  }
}

async function stopBackend() {
  const statusEl = document.getElementById("stop-status");
  const button = document.getElementById("stop-btn");
  button.disabled = true;
  statusEl.textContent = "Stopping…";
  try {
    const tokenResponse = await fetch(SHUTDOWN_TOKEN_URL);
    const { token } = await tokenResponse.json();
    await fetch(SHUTDOWN_URL, {
      method: "POST",
      headers: { "X-Shutdown-Token": token },
    });
  } catch (err) {
    // The backend process dying mid-response (connection reset) is the
    // expected outcome here, not a failure — no need to surface it.
  }
  statusEl.textContent = "Backend stopped.";
  button.disabled = false;
}

async function initQueueButton() {
  const button = document.getElementById("queue-btn");
  const statusEl = document.getElementById("queue-status");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!isTikTokVideoUrl(tab && tab.url)) {
    button.disabled = true;
    statusEl.textContent = "Open a TikTok video page to queue it.";
  }
}

function formatElapsed(fromIso) {
  if (!fromIso) return "";
  const seconds = Math.max(0, Math.round((Date.now() - new Date(fromIso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${seconds % 60}s`;
}

function formatDuration(fromIso, toIso) {
  if (!fromIso || !toIso) return "";
  const seconds = Math.max(0, Math.round((new Date(toIso).getTime() - new Date(fromIso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${seconds % 60}s`;
}

function renderJob(job) {
  const li = document.createElement("li");
  const stageLabel = STAGE_LABELS[job.stage] || job.stage || "unknown";
  const timing =
    job.stage === "done" || job.stage === "failed"
      ? `took ${formatDuration(job.created_at, job.stage_updated_at)}`
      : `started ${formatElapsed(job.stage_updated_at || job.created_at)} ago`;
  const errorText = job.stage === "failed" && job.error ? ` — ${job.error}` : "";
  const synthNote =
    job.stage === "done" ? (job.synthesized ? " · synthesized" : " · not yet synthesized") : "";

  const creatorEl = document.createElement("span");
  creatorEl.className = "creator";
  creatorEl.textContent = job.creator || "unknown";

  const descEl = document.createElement("span");
  descEl.className = "desc";
  descEl.textContent = (job.description || "").slice(0, 60);

  const stageEl = document.createElement("span");
  stageEl.className = "stage";
  stageEl.textContent = `${stageLabel}${errorText} (${timing})${synthNote}`;

  li.append(creatorEl, descEl, stageEl);
  return li;
}

async function refresh() {
  const list = document.getElementById("jobs");
  try {
    const response = await fetch(JOBS_URL);
    if (!response.ok) throw new Error(`backend responded ${response.status}`);
    const jobs = await response.json();
    list.innerHTML = "";
    if (jobs.length === 0) {
      const li = document.createElement("li");
      li.className = "empty";
      li.textContent = "No jobs yet.";
      list.appendChild(li);
      return;
    }
    for (const job of jobs) {
      list.appendChild(renderJob(job));
    }
  } catch (err) {
    list.innerHTML = "";
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "Backend not reachable.";
    list.appendChild(li);
  }
}

document.getElementById("queue-btn").addEventListener("click", queueCurrentTab);
document.getElementById("stop-btn").addEventListener("click", stopBackend);
initQueueButton();
refresh();
setInterval(refresh, POLL_INTERVAL_MS);
