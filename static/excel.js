/* KronSynq – Excel: alla omappade celler och hela det sparade underlaget, sida för sida. */
"use strict";

/* Tabell med sidbyte. row(post) ger en tr. Bara den aktuella sidan finns i DOM. */
function excelPages(items, heads, row, size = 100) {
  const pages = Math.max(1, Math.ceil(items.length / size));
  let page = 1;
  const body = h("tbody"), status = h("span", { class: "small muted", role: "status" });
  const jump = h("input", { type: "number", min: 1, max: pages, value: 1, inputmode: "numeric" });
  const button = (label, target) => h("button", { class: "btn small", type: "button", onclick: () => show(target()) }, label);
  const first = button("Första", () => 1), prev = button("Föregående", () => page - 1);
  const next = button("Nästa", () => page + 1), last = button("Sista", () => pages);
  const wrap = h("div", { class: "tablewrap" }, h("table", { class: "small" },
    h("thead", null, h("tr", null, heads.map((t) => h("th", { scope: "col" }, t)))), body));
  function show(n) {
    page = Math.min(pages, Math.max(1, Math.trunc(Number(n)) || 1));
    const from = (page - 1) * size, part = items.slice(from, from + size);
    body.replaceChildren(...part.map(row));
    status.textContent = `Visar ${from + 1}–${from + part.length} av ${items.length}. Sida ${page} av ${pages}.`;
    jump.value = page;
    first.disabled = prev.disabled = page === 1;
    next.disabled = last.disabled = page === pages;
  }
  jump.addEventListener("change", () => show(jump.value));
  // Enter i ett dialogfält trycker annars på dialogens huvudknapp och stänger den.
  jump.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); show(jump.value); } });
  show(1);
  return h("div", null, h("div", { class: "toolbar" }, status,
    pages > 1 ? [first, prev, next, last, field("Gå till sida", jump)] : null), wrap);
}

function excelUnmapped(cells) {
  if (!cells || !cells.length) return h("p", { class: "muted" }, "Inga.");
  const kinds = { amount: "Belopp", text: "Text", symbol: "Symbol" };
  return excelPages(cells, ["Cell", "Innehåll", "Typ"], (u) => h("tr", null,
    h("td", null, `${u.sheet}!${u.ref}`), h("td", { class: "file-name" }, u.value), h("td", { class: "muted" }, kinds[u.kind] || u.kind)));
}

function excelValue(v) {
  if (v === null || v === undefined) return "Inget sparat resultat";
  if (typeof v === "boolean") return v ? "Sant" : "Falskt";
  return typeof v === "number" ? v.toLocaleString("sv-SE", { maximumFractionDigits: 20 }) : String(v);
}

function excelSheet(d, name, year) {
  const cells = d.cells || [];
  // Äldre importer saknar total och kapades vid 5 000 celler.
  const old = d.total === undefined && cells.length >= 5000;
  return dialog(`Underlag: ${name}`, h("div", null,
    h("p", { class: "muted small" }, "Alla sparade ifyllda celler visas med cellreferens. Välj Mappa för att skapa en post av ett belopp."),
    old ? h("div", { class: "info", role: "note" }, "Importen gjordes med en äldre version som sparade högst 5 000 celler per blad. Underlaget kan vara ofullständigt. Originalfilen behövs för resten.") : null,
    d.notes && d.notes.length ? h("div", { class: "info" }, d.notes.map((n) => h("div", null, n))) : null,
    cells.length ? excelPages(cells, ["Cell", "Värde", "Formel", "Åtgärd"], (cell) => h("tr", null,
      h("td", null, cell.ref),
      h("td", { class: "file-name" }, excelValue(cell.v)),
      h("td", { class: "file-name muted" }, cell.f || ""),
      h("td", null, typeof cell.v === "number" && Number.isFinite(cell.v)
        ? h("button", { class: "btn small", type: "button", "aria-label": `Mappa ${cell.ref}`, onclick: () => manualMap(cell, name, year) }, "Mappa") : null)))
      : h("p", { class: "muted" }, "Bladet har inga ifyllda celler.")),
  [{ label: "Stäng", cls: "primary" }], { noFocus: true, wide: true });
}
