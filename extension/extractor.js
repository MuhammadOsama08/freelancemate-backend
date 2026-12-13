// Injected on demand (chrome.scripting.executeScript) into the active tab after the user clicks
// "Extract from page". Runs only on user action; returns plain text, never HTML.
(() => {
  const host = location.hostname;
  const txt = (el) => (el ? el.innerText.replace(/\n{3,}/g, "\n\n").trim() : "");
  const first = (sels) => {
    for (const s of sels) {
      const el = document.querySelector(s);
      if (el && txt(el).length > 40) return el;
    }
    return null;
  };

  const sel = String(window.getSelection() || "").trim();
  if (sel.length > 40) {
    return { text: sel, title: document.title, url: location.href, source: "selection" };
  }

  const SITES = [
    { match: /upwork\.com/, title: ["h1", "[data-test='job-title']"],
      body: ["[data-test='Description']", "[data-test='job-description-text']", ".job-details-content", "section"] },
    { match: /fiverr\.com/, title: ["h1"], body: [".description-wrapper", ".gig-description", "main"] },
    { match: /freelancer\.com/, title: ["h1"], body: [".PageProjectViewLogout-detail", ".ProjectDescription", "fl-project-details", "main"] },
    { match: /peopleperhour\.com/, title: ["h1"], body: [".job__description", "main"] },
    { match: /guru\.com/, title: ["h1"], body: [".jobDescription", "main"] },
  ];
  const site = SITES.find((s) => s.match.test(host));
  let bodyEl = site ? first(site.body) : null;
  let source = site && bodyEl ? "site-parser" : "generic";
  if (!bodyEl) bodyEl = first(["article", "main", "[role='main']"]) || document.body;

  const titleEl = (site && first(site.title)) || document.querySelector("h1");
  let text = txt(bodyEl);
  if (text.length > 15000) text = text.slice(0, 15000);
  return { text, title: titleEl ? txt(titleEl).slice(0, 150) : document.title, url: location.href, source };
})();
