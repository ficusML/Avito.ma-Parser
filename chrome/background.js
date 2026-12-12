const running = new Set();
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

function allowed(url) {
  const page = new URL(url);
  return ["https://www.avito.ma", "https://avito.ma"].includes(page.origin) &&
    page.pathname.startsWith("/fr/");
}

async function collect(tabId, limit) {
  const first = await chrome.tabs.get(tabId);
  if (!first.url || !allowed(first.url)) throw new Error("Откройте французскую выдачу Avito.ma.");
  const stamp = new Date().toISOString().replaceAll(":", "-");
  let pages = 0;
  let cards = 0;
  let expected = first.url;
  for (let index = 0; index < limit; index++) {
    let result;
    for (let attempt = 0; attempt < 12; attempt++) {
      const tab = await chrome.tabs.get(tabId);
      if (tab.status === "complete") {
        if (tab.url !== expected) throw new Error("Адрес вкладки изменился.");
        [{result}] = await chrome.scripting.executeScript({target: {tabId}, files: ["collect.js"]});
        if (result?.count) break;
      }
      await pause(500);
    }
    if (!result?.count) throw new Error("В выдаче нет карточек. Сохранено страниц: " + pages);
    await chrome.downloads.download({
      url: "data:text/html;charset=utf-8," + encodeURIComponent(result.html),
      filename: "avito-ma/" + stamp + "/page-" + (index + 1) + ".html",
      conflictAction: "uniquify",
    });
    pages++;
    cards += result.count;
    await chrome.action.setBadgeText({tabId, text: String(pages)});
    if (pages >= limit || !result.next) break;
    expected = result.next;
    await chrome.tabs.update(tabId, {url: expected});
    await pause(1000);
  }
  return "Сохранено страниц: " + pages + ". Карточек: " + cards;
}

chrome.runtime.onMessage.addListener(({tabId, pages}, _sender, sendResponse) => {
  if (!Number.isInteger(tabId) || !Number.isInteger(pages) || pages < 1 || pages > 10) return;
  if (running.has(tabId)) {
    sendResponse({message: "Сбор уже идёт."});
    return;
  }
  running.add(tabId);
  chrome.action.setBadgeText({tabId, text: "…"}).then(() => collect(tabId, pages))
    .then(message => sendResponse({message}))
    .catch(async error => {
      sendResponse({message: error.message});
      await chrome.action.setBadgeText({tabId, text: "!"}).catch(() => {});
    })
    .finally(() => running.delete(tabId));
  return true;
});
