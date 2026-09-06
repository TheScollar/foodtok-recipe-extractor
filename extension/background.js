const BACKEND_URL = "http://localhost:5000/jobs";
const BADGE_CLEAR_DELAY_MS = 3000;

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
    console.log("TikTok Recipe Extractor: scraped", result);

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
      const body = await response.text().catch(() => "<no body>");
      throw new Error(`backend responded ${response.status}: ${body}`);
    }

    await setBadge("✓", "#2e7d32");
  } catch (err) {
    console.error("TikTok Recipe Extractor:", err);
    await setBadge("✗", "#cc0000");
  }
});
