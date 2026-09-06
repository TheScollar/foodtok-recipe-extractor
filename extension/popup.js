const JOBS_URL = "http://localhost:5000/jobs";
const POLL_INTERVAL_MS = 1500;

const STAGE_LABELS = {
  queued: "🕐 Queued",
  downloading: "⬇️ Downloading",
  queued_for_transcription: "⏸️ Waiting to transcribe",
  transcribing: "⏳ Transcribing",
  done: "✅ Done",
  failed: "❌ Failed",
};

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

refresh();
setInterval(refresh, POLL_INTERVAL_MS);
