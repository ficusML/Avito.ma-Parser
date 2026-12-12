const button = document.querySelector("#capture");
const statusLine = document.querySelector("#status");
const pages = document.querySelector("#pages");

button.addEventListener("click", async () => {
  if (!pages.reportValidity()) return;
  button.disabled = true;
  try {
    const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    const result = await chrome.runtime.sendMessage({tabId: tab.id, pages: pages.valueAsNumber});
    statusLine.textContent = result.message;
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
