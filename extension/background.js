const BACKEND_URL = "http://localhost:5000/jobs";
const BADGE_CLEAR_DELAY_MS = 3000;

function scrapeTikTokPage() {
  // Runs in the page context via chrome.scripting.executeScript.
  // TikTok's markup uses these data-e2e attributes as of 2026; if scraping
  // starts returning empty description/creator, inspect the page (right
  // click the caption -> Inspect) to find the current attribute names and
  // update the selectors below.
  const url = location.href;
  const descriptionEl = document.querySelector(
    '[data-e2e="browse-video-desc"], [data-e2e="video-desc"]'
  );
  const description = descriptionEl ? descriptionEl.innerText.trim() : "";
  const creatorEl = document.querySelector(
    '[data-e2e="browse-username"], [data-e2e="video-author-uniqueid"]'
  );
  const creator = creatorEl ? creatorEl.innerText.trim() : "";
  return { url, description, creator };
}

async function setBadge(text, color) {
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
  setTimeout(() => chrome.action.setBadgeText({ text: "" }), BADGE_CLEAR_DELAY_MS);
}

chrome.action.onClicked.addListener(async (tab) => {
  let isTikTokVideo = false;
  try {
    const hostname = new URL(tab.url).hostname.toLowerCase();
    isTikTokVideo = (hostname === "tiktok.com" || hostname.endsWith(".tiktok.com")) && tab.url.includes("/video/");
  } catch {
    isTikTokVideo = false;
  }
  if (!tab.url || !isTikTokVideo) {
    await setBadge("✗", "#cc0000");
    return;
  }

  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: scrapeTikTokPage,
    });
    if (!result || !result.url) {
      throw new Error("scrape returned no url");
    }

    const response = await fetch(BACKEND_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(result),
    });
    if (response.status === 409) {
      await setBadge("=", "#888888");
      return;
    }
    if (!response.ok) {
      throw new Error(`backend responded ${response.status}`);
    }

    await setBadge("✓", "#2e7d32");
  } catch (err) {
    console.error("TikTok Recipe Extractor:", err);
    await setBadge("✗", "#cc0000");
  }
});
