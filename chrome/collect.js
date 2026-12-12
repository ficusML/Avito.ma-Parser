(() => {
  const snapshot = document.implementation.createHTMLDocument("Avito.ma listings");
  const metadata = snapshot.createElement("meta");
  metadata.name = "avito-capture";
  metadata.content = JSON.stringify({url: location.href, at: new Date().toISOString()});
  snapshot.head.append(metadata);

  const seen = new Set();
  for (const card of document.querySelectorAll("a[href]")) {
    const url = new URL(card.getAttribute("href"), location.href);
    const id = url.pathname.match(/_(\d+)\.htm$/i)?.[1];
    const heading = card.querySelector("h3, h2");
    if (url.origin !== location.origin || !id || !heading || !card.getClientRects().length) continue;
    const icons = Array.from(card.querySelectorAll("svg title, img[alt], [aria-label]"))
      .flatMap(el => [el.textContent.trim(), el.getAttribute("alt"), el.getAttribute("aria-label")]);
    if (icons.includes("CrownFill Icon") || seen.has(id)) continue;
    seen.add(id);
    const entry = snapshot.createElement("a");
    entry.href = url.origin + url.pathname;
    const title = snapshot.createElement("h3");
    title.textContent = heading.textContent;
    entry.append(title);
    for (const node of card.querySelectorAll("span")) {
      if (node.childElementCount || !node.getClientRects().length) continue;
      const span = snapshot.createElement("span");
      span.className = node.className;
      span.textContent = node.textContent;
      entry.append(span);
    }
    for (const badge of ["ShopBadge Icon", "VerifiedShopBadge Icon"]) {
      if (!icons.includes(badge)) continue;
      const marker = snapshot.createElement("span");
      marker.setAttribute("aria-label", badge);
      entry.append(marker);
    }
    snapshot.body.append(entry);
  }
  const current = new URL(location.href);
  const nextNumber = Number(current.searchParams.get("o") || 1) + 1;
  const next = Array.from(document.querySelectorAll("a[href]")).find(link => {
    if (!link.getClientRects().length || link.textContent.trim() !== String(nextNumber)) return false;
    const url = new URL(link.href);
    if (url.origin !== current.origin || url.pathname !== current.pathname ||
        url.searchParams.get("o") !== String(nextNumber)) return false;
    const filters = value => {
      const params = new URLSearchParams(value.search);
      params.delete("o");
      params.sort();
      return params.toString();
    };
    return filters(url) === filters(current);
  });
  return {next: next?.href, count: seen.size, html: "<!doctype html>" + snapshot.documentElement.outerHTML};
})();
