// Service worker.
// The UI lives in a side panel (not a popup) so it stays open while the file picker is used for CV upload.
chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
  chrome.contextMenus.create({
    id: "fm-analyze",
    title: "Analyze selection with FreelanceMate",
    contexts: ["selection"],
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== "fm-analyze" || !info.selectionText) return;
  // The side panel listens for this key (storage.onChanged), so it also works when the panel is already open.
  await chrome.storage.session.set({
    pendingJob: { text: info.selectionText, url: tab?.url || "", title: tab?.title || "", at: Date.now() },
  });
  try {
    await chrome.sidePanel.open({ tabId: tab.id });
  } catch {
    chrome.action.setBadgeText({ text: "1" });
    chrome.action.setBadgeBackgroundColor({ color: "#A9822F" });
  }
});
