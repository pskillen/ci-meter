const $ = (id) => document.getElementById(id);
const paths = {
  refresh:
    "M21 4v6h-6 M3 20v-6h6 M4 9a8.5 8.5 0 0 1 14-4l3 5 M20 15a8.5 8.5 0 0 1-14 4l-3-5",
  bell: "M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4",
  cloud: "M6 19a5 5 0 0 1-1-10 7 7 0 0 1 13.5 1A4.5 4.5 0 0 1 18 19Z",
  cpu: "M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
  wallet:
    "M20 8V5a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16V8H5a2 2 0 0 1-2-2 M21 12h-6v4h6",
  user: "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2",
  org: "M4 21V3h11v18M15 9h6v12H2m6-14h3m-3 4h3m-3 4h3",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v5m0-9v.5",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM15 15l6 6",
  arrow: "M9 6l6 6-6 6",
};
const icon = (n) =>
  '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="' +
  paths[n] +
  '"/></svg>';
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const num = (x) => Math.round(x).toLocaleString("en-US");
const usd = (x) =>
  x.toLocaleString("en-US", { style: "currency", currency: "USD" });
const sum = (xs, k) => xs.reduce((n, x) => n + x[k], 0);
const when = (x) =>
  new Date(x).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  });
const monthName = (x) =>
  new Date(x + "-01T00:00:00Z").toLocaleString("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
let data,
  view,
  accounts,
  rows,
  screen,
  month = 0,
  owner = "",
  metric = "Minutes",
  sort = "hosted",
  asc = false,
  query = "",
  filter = "all",
  timer;
function spark(values, color) {
  const pts = values.map((n, i) => [
    (i * 128) / Math.max(1, values.length - 1),
    46 - (42 * n) / Math.max(1, ...values),
  ]);
  const path = pts
    .map(([x, y], i) => (i ? "L" + x + "," + y : "M" + x + "," + y))
    .join(" ");
  return `<svg class="spark ${color}" viewBox="0 0 128 52" preserveAspectRatio="none" aria-hidden="true">
 <defs><linearGradient id="${color}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".25"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
 <path fill="url(#${color})" d="${path} V52 H0 Z"/><path stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none" d="${path}"/></svg>`;
}
function daily() {
  return Array.from({ length: view.days }, (_, i) => {
    const items = rows.map((r) => r.days[i]);
    return Object.fromEntries(
      ["hosted", "self", "gross", "covered", "net"].map((k) => [
        k,
        sum(items, k),
      ]),
    );
  });
}
function today() {
  return view.month === new Date().toISOString().slice(0, 7)
    ? new Date().getUTCDate()
    : view.days;
}
function card(name, color, label, value, caption, points) {
  return `<section class="metric box"><label><span class="badge ${color}">${icon(name)}</span>${label}</label>
 <div class="value">${value}</div><p>${caption}</p>${spark(points, color)}</section>`;
}
function metrics() {
  const days = daily().slice(0, today());
  const cost = sum(rows, "net"),
    gross = sum(rows, "gross"),
    local = sum(rows, "local");
  return `<div class="metrics">${card(
    "cloud",
    "green",
    "GitHub-hosted",
    num(sum(rows, "hosted")) + " <span>min</span>",
    usd(gross) + " before discounts",
    days.map((d) => d.hosted),
  )}
 ${card(
   "cpu",
   "purple",
   "Self-hosted",
   num(sum(rows, "self")) + " <span>min</span>",
   num(local) + " on this PC · $0.00",
   days.map((d) => d.self),
 )}
 ${card(
   "wallet",
   "orange",
   "Private charges",
   usd(cost),
   usd(sum(rows, "covered")) + " covered by credit",
   days.map((d) => d.net),
 )}</div>`;
}
function chart() {
  const money = metric === "Cost",
    fields = money ? ["covered", "net"] : ["hosted", "self"],
    colors = money ? ["green", "orange"] : ["green", "purple"];
  const days = daily(),
    peak = Math.max(...days.map((d) => d[fields[0]] + d[fields[1]]));
  const step = money
    ? Math.max(0.25, Math.ceil(peak) / 4)
    : Math.max(
        1,
        Math.ceil(peak / 4 / (peak > 100 ? 25 : 1)) * (peak > 100 ? 25 : 1),
      );
  const axis = Array.from(
    { length: 5 },
    (_, i) =>
      `<div class="rule" style="bottom:${i * 25}%"><span>${money ? "$" + +(step * i).toFixed(2) : num(step * i)}</span></div>`,
  ).join("");
  return `<div class="line"><h2>Daily usage</h2><div class="seg">${["Minutes", "Cost"].map((m) => `<button data-metric="${m}" class="${m === metric ? "active" : ""}">${m}</button>`).join("")}</div></div>
 <div class="key">${(money ? ["Covered", "Charged"] : ["GitHub-hosted", "Self-hosted"]).map((k, i) => `<span><i class="dot ${colors[i]}"></i>${k}</span>`).join("")}</div>
 <div class="plot">${axis}<div class="columns">${days
   .map((d, i) => {
     const day = i + 1;
     const label = money
       ? usd(d.covered) + " covered · " + usd(d.net) + " charged"
       : num(d.hosted) + " hosted · " + num(d.self) + " self-hosted";
     return `<button class="bar ${!month && day === today() ? "today" : ""}" data-day="${i}" aria-label="Day ${day}, ${label}" ${day > today() ? "disabled" : ""}>${fields.map((k, j) => (d[k] ? `<i class="${colors[j]}" style="height:${(25 * d[k]) / step}%"></i>` : "")).join("")}<span>${day === 1 || day % 5 === 0 ? day : ""}</span></button>`;
   })
   .join("")}</div><div id="tip" class="tip"></div></div>`;
}
function credits() {
  return `<section class="box credit"><div class="line"><h2>Included minutes</h2><button data-action="info" class="plain" aria-label="How credit works">${icon("info")}</button></div>
 ${accounts
   .map((a) => {
     const rem = Math.max(0, a.credit - a.covered),
       pct = Math.min(100, (a.covered / a.credit) * 100),
       color = rem < 0.005 ? "orange" : "green";
     return `<button class="account" data-action="info"><div class="line"><div class="pair">${icon(a === view.accounts[0] ? "user" : "org")}<strong>${esc(a.owner)}</strong><span class="plan">${esc(a.plan || "Free assumed")}</span></div><small class="${color}">${pct >= 99.99 ? 100 : Math.floor(pct)}% used</small></div>
 <div class="line amount"><span><b>${num(rem / 0.006)}</b> / ${num(a.credit / 0.006)} min left</span><span>${usd(rem)} left</span></div>
 <div class="track"><i class="${color}" style="width:${pct}%"></i></div>
 <div class="line"><small>${usd(a.covered)} of ${usd(a.credit)} credit</small><small class="${a.net ? "orange" : ""}">${a.net ? usd(a.net) + " over" : "Within allowance"}</small></div></button>`;
   })
   .join("")}
 <small>Standard Linux equivalents · $0.006/min</small></section>`;
}
function render() {
  if (!data?.months) {
    $("main").innerHTML =
      '<p class="waiting">' +
      esc(data?.error || "Syncing private repositories with GitHub…") +
      "</p>";
    return;
  }
  view = data.months[month];
  accounts = view.accounts.filter((a) => !owner || a.owner === owner);
  rows = accounts.flatMap((a) =>
    a.repos.map((r) => ({ ...r, owner: a.owner })),
  );
  screen = ["repositories", "runners"].includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : "overview";
  document
    .querySelectorAll("nav a")
    .forEach((a) => a.classList.toggle("active", a.hash === "#" + screen));
  const missing = sum(rows, "missing"),
    issues = [...new Set(data.errors)];
  if (data.error) issues.push(data.error + " · showing cached data");
  if (accounts.some((a) => !a.reported))
    issues.push("Estimated billing where GitHub reports are unavailable");
  if (missing) issues.push(num(missing) + " runs awaiting job details");
  if (sum(rows, "unknown"))
    issues.push(num(sum(rows, "unknown")) + " unclassified minutes");
  if (Date.now() - Date.parse(data.at) > 900000)
    issues.push("Data is over 15 minutes old");
  $("refresh").innerHTML =
    icon("refresh") +
    "<span>" +
    (data.syncing
      ? "Syncing…"
      : "Updated " + when(data.at).slice(-5) + " UTC") +
    "</span>";
  $("alerts").innerHTML =
    icon("bell") +
    "<span>Alerts</span>" +
    (data.alerts.length ? "<b>" + data.alerts.length + "</b>" : "");
  const title = {
    overview: "Actions overview",
    repositories: "Repositories",
    runners: "Self-hosted runners",
  }[screen];
  const active = rows.filter((r) => r.runs || r.hosted).length;
  const outside = accounts.flatMap((a) => a.outside),
    other = sum(outside, "net");
  $("main").innerHTML =
    `<section class="line title"><div><h1>${title}</h1><p>${rows.length} private repositories · ${active} active · ${num(sum(rows, "runs"))} workflow runs${sum(rows, "live") ? " · " + sum(rows, "live") + " in progress" : ""}</p></div>
 <div class="controls"><select id="owner" aria-label="Account"><option value="">All accounts</option>${view.accounts.map((a) => `<option ${owner === a.owner ? "selected" : ""}>${esc(a.owner)}</option>`).join("")}</select>
 <select id="month" aria-label="Usage month">${data.months.map((m, i) => `<option value="${i}" ${month === i ? "selected" : ""}>${monthName(m.month)}</option>`).join("")}</select></div></section>
 ${issues.length ? '<div class="notice">' + issues.map(esc).join(" · ") + "</div>" : ""}
 ${screen === "overview" ? metrics() + '<div class="grid"><section id="chart" class="box">' + chart() + "</section>" + credits() + "</div>" : ""}
 ${screen === "runners" ? runnerCards() : ""}
 ${screen !== "runners" && other ? '<div class="line reconciliation"><span>' + usd(sum(rows, "net") + other) + " total compute charges including " + usd(other) + ' outside the current private list</span><button class="plain" data-action="outside">View charges ↗</button></div>' : ""}
 <section class="box tbl"><div class="line toolbar"><h2>${screen === "runners" ? "Runner activity" : screen === "overview" ? "Top repositories" : "Repository usage"}</h2>
 ${
   screen === "runners"
     ? ""
     : `<div class="controls"><div class="search">${icon("search")}<input type="search" id="search" placeholder="Find a repo" aria-label="Find a repository" value="${esc(query)}"></div>
 <select id="filter" aria-label="Repository filter">${Object.entries({
   all: "All repos",
   live: "In progress",
   hosted: "GitHub-hosted",
   self: "Self-hosted",
   paid: "Charged",
 })
   .map(
     ([k, v]) =>
       `<option value="${k}" ${filter === k ? "selected" : ""}>${v}</option>`,
   )
   .join("")}</select></div>`
 }</div>
 <div id="table"></div></section>
 <div class="notes muted"><span>UTC · Actions compute only · Syncs every 5 min</span><button class="plain" data-action="info">Billing sources &amp; calculation</button><button class="plain" data-action="outside">Other usage</button></div>`;
  $("owner").onchange = (e) => {
    owner = e.target.value;
    render();
  };
  $("month").onchange = (e) => {
    month = +e.target.value;
    render();
  };
  if ($("search")) {
    $("search").oninput = (e) => {
      query = e.target.value;
      table();
    };
    $("filter").onchange = (e) => {
      filter = e.target.value;
      table();
    };
  }
  table();
  if (location.hash === "#alerts" && !$("drawer").open) alerts();
}
function table() {
  const runners = screen === "runners";
  const list = rows.filter((r) =>
    runners
      ? r.self
      : r.name.toLowerCase().includes(query.toLowerCase()) &&
        (filter === "all" || r[filter] > 0),
  );
  const field = runners ? "self" : sort;
  list.sort(
    (a, b) =>
      (asc && !runners ? 1 : -1) *
        (typeof a[field] === "string"
          ? a[field].localeCompare(b[field])
          : a[field] - b[field]) ||
      b.self - a.self ||
      a.name.localeCompare(b.name),
  );
  const shown = screen === "overview" ? list.slice(0, 6) : list;
  const cols = {
    name: "Repository",
    runs: "Runs",
    trend: "Daily activity",
    hosted: "Hosted min",
    self: "Self-hosted",
    covered: "Credit used",
    gross: "Gross",
    net: "Charged",
  };
  const opt = (k) =>
    ["trend", "runs", "gross", "covered", runners ? "hosted" : "self"].includes(
      k,
    )
      ? "optional"
      : "";
  $("table").innerHTML =
    `<div class="scroll"><table><thead><tr>${Object.entries(cols)
      .map(
        ([k, v]) =>
          `<th class="${opt(k)}">${k === "trend" || runners ? v : `<button data-sort="${k}">${v}${sort === k ? (asc ? " ↑" : " ↓") : ""}</button>`}</th>`,
      )
      .join("")}</tr></thead>
 <tbody>${shown
   .map((r) => {
     const points = r.days.map((d) => d.hosted + d.self),
       peak = Math.max(1, ...points);
     return `<tr data-repo="${rows.indexOf(r)}"><td><button class="plain">${esc(r.name)}</button> ${r.live ? '<span class="chip">Live</span>' : ""}<small>${esc(r.owner)}${r.last ? " · " + when(r.last) : ""}</small></td><td class="optional">${num(r.runs)}</td>
 <td class="optional"><div class="mini">${points.map((n, i) => `<span style="height:${(100 * n) / peak}%;background:${!n ? "#34404e" : r.days[i].hosted >= r.days[i].self ? "var(--green)" : "var(--purple)"}"></span>`).join("")}</div></td>
 <td class="${opt("hosted")} green">${num(r.hosted)}</td><td class="${opt("self")} purple">${num(r.self)}</td><td class="optional">${num(r.covered / 0.006)} min</td><td class="optional">${usd(r.gross)}</td><td><b class="${r.net ? "orange" : ""}">${usd(r.net)}</b></td></tr>`;
   })
   .join(
     "",
   )}</tbody></table></div>${!shown.length ? '<p class="toolbar">No matching activity.</p>' : ""}<div class="line foot"><small>Showing ${shown.length} of ${list.length} · Credit in Linux minutes</small>${screen === "overview" ? '<a href="#repositories">All repositories →</a>' : '<a href="#overview">Back to overview</a>'}</div>`;
}
function runnerCards() {
  return (
    '<div class="runners">' +
    data.local
      .map((s) => {
        const records = rows.map((r) => r.machines?.[s.name]).filter(Boolean),
          count = sum(records, "live");
        return `<div class="box"><div class="pair purple">${icon("cpu")}<h3>${esc(s.name)}</h3></div><div class="value">${num(sum(records, "minutes"))} <span>min</span></div><small>${num(sum(records, "jobs"))} jobs · ${monthName(view.month)}</small><p>${s.active === null ? "Status unavailable" : s.active ? '<span class="green">Service running</span>' : "Service stopped"}${count ? " · " + count + " jobs running" : ""}</p></div>`;
      })
      .join("") +
    "</div>"
  );
}
function show(title, html) {
  $("detail").innerHTML = "<h2>" + esc(title) + "</h2>" + html;
  if (!$("drawer").open) $("drawer").showModal();
  $("drawer").scrollTop = 0;
}
function item(title, value, sub = "") {
  return `<div class="entry"><div class="line"><b>${esc(title)}</b><span>${esc(value)}</span></div><small>${esc(sub)}</small></div>`;
}
function repo(r) {
  const url =
    "https://github.com/" +
    encodeURIComponent(r.owner) +
    "/" +
    encodeURIComponent(r.name) +
    "/actions";
  const total = sum(
    r.workflows.map((w) => ({ min: w[1] })),
    "min",
  );
  show(
    r.name,
    `<p>${esc(r.owner)} · ${monthName(view.month)} · <a href="${url}" target="_blank" rel="noopener">Open Actions ↗</a></p>
 ${item("Hosted", num(r.hosted) + " min", usd(r.gross) + " gross · " + usd(r.covered) + " covered · " + usd(r.net) + " charged")}
 ${item("Credit consumed", num(r.covered / 0.006) + " Linux min", usd(r.covered) + " of this account’s allowance")}
 ${item("Self-hosted", num(r.self) + " min", num(r.local) + " min on this PC · " + num(r.unknown) + " unclassified minutes")}
 ${Object.entries(r.machines || {})
   .map(([name, m]) =>
     item(name, num(m.minutes) + " min", num(m.jobs) + " jobs"),
   )
   .join("")}
 ${item("Workflow runs", num(r.runs), r.failed + " failed · " + r.live + " in progress · " + r.missing + " awaiting job details")}
 ${
   r.hosted
     ? "<h3>Runner breakdown</h3>" +
       Object.entries(r.skus)
         .map(([name, v]) =>
           item(
             name,
             num(v.hosted) + " min",
             usd(v.gross) +
               " gross · " +
               usd(v.net) +
               " charged · ≈ " +
               num(v.paid) +
               " paid min",
           ),
         )
         .join("")
     : ""
 }
 ${r.workflows.length ? "<h3>Hosted workflows</h3><p>Job times are rounded up individually. Billing can lag or include deleted runs.</p>" + r.workflows.map(([name, n]) => item(name, num(n) + " min", Math.round((100 * n) / total) + "% of observed hosted runtime")).join("") : ""}
 ${r.hosted >= (data.limits.month || 500) && r.workflows.length ? `<h3 class="orange">Local runner candidate</h3><p>Review <b>${esc(r.workflows[0][0])}</b> first. Check OS requirements, secrets and trust boundaries before moving jobs. The maximum possible saving at current usage is ${usd(r.net)} in direct charges, plus freed credit.</p>` : ""}
 <h3>Latest jobs · UTC</h3>${r.jobs.map((j) => `<a href="${url}/runs/${j.id}" target="_blank" rel="noopener">${item(j.workflow + " / " + j.job, num(j.minutes) + " min", when(j.at) + " · " + j.event + " · " + (j.kind === "local" ? "This PC" : j.kind) + " · " + j.status + (j.runner ? " · " + j.runner : ""))}</a>`).join("") || "<p>No recorded jobs.</p>"}`,
  );
}
function info() {
  show(
    "How your credit works",
    `<p>Each account has a separate monthly compute allowance. The meter converts dollars to standard Linux minutes. Runtime cards count the actual hosted minutes reported across all operating systems.</p>
 ${accounts.map((a) => item(a.owner, usd(a.credit) + " credit", a.reported ? "GitHub billing · fetched " + when(a.reported) + " UTC" : "Estimate from runner jobs · assumes " + (a.plan || "Free"))).join("")}
 <h3>What $1 buys</h3>${[
   ["Linux", 0.006],
   ["Linux ARM", 0.005],
   ["Windows", 0.01],
   ["macOS", 0.062],
 ]
   .map(([name, rate]) =>
     item(
       name,
       Math.floor(1 / rate) + " min",
       "$" + rate.toFixed(3) + " per minute",
     ),
   )
   .join("")}
 <h3>What counts</h3><p>Gross is usage before discounts. Charged is the net amount for Actions compute. Self-hosted time is measured from job records. Storage, taxes and other products are excluded.</p>
 <p>Credit used is estimated from discounts on currently private repos in this UTC calendar month. Other compute products, adjustments, changes in visibility or a different billing cycle can affect the remaining balance. GitHub may post charges later.</p>
 <p>Estimated accounts use standard runner prices and apply credit in job start order. Unknown runners are excluded from estimates.</p>
 <a href="https://docs.github.com/en/billing/concepts/product-billing/github-actions" target="_blank" rel="noopener">GitHub billing guide ↗</a>`,
  );
}
function outside() {
  show(
    "Other compute usage",
    "<p>These billing rows fall outside the current private repo list. A repository may have changed visibility or ownership. Free public runs do not reduce the private credit meter.</p>" +
      accounts
        .map(
          (a) =>
            "<h3>" +
            esc(a.owner) +
            "</h3>" +
            (a.outside.length
              ? [...a.outside]
                  .sort((a, b) => b.net - a.net || b.hosted - a.hosted)
                  .map((r) =>
                    item(
                      r.name,
                      usd(r.net),
                      num(r.hosted) +
                        " min · " +
                        usd(r.covered) +
                        " discounted",
                    ),
                  )
                  .join("")
              : "<p>No other reported usage.</p>"),
        )
        .join(""),
  );
}
function day(i) {
  const list = rows
    .filter((r) => r.days[i].hosted + r.days[i].self > 0)
    .sort((a, b) => b.days[i].hosted - a.days[i].hosted);
  show(
    i + 1 + " " + monthName(view.month),
    list
      .map((r) => {
        const d = r.days[i];
        return `<button class="plain" style="width:100%;text-align:left" data-repo="${rows.indexOf(r)}">${item(r.name, usd(d.net), num(d.hosted) + " hosted · " + num(d.self) + " self-hosted · " + usd(d.gross) + " gross")}</button>`;
      })
      .join("") || "<p>No usage recorded.</p>",
  );
}
function tooltip(target) {
  const i = +target.dataset.day,
    t = $("tip");
  if (!t || target.disabled) return;
  t.innerHTML =
    "<b>" +
    (i + 1) +
    " " +
    monthName(view.month) +
    "</b><br>" +
    esc(target.getAttribute("aria-label").split(", ").slice(1).join(", "));
  t.style.left =
    "clamp(85px," + (100 * (i + 0.5)) / view.days + "%,calc(100% - 85px))";
}
async function post(path, body = {}) {
  const res = await fetch("api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CI-Meter": "1" },
    body: JSON.stringify(body),
  });
  const result = await res.json().catch(() => null);
  if (res.redirected || [401, 403].includes(res.status))
    throw Error("Access denied. Reload CI Meter and sign in again.");
  if (!res.ok)
    throw Error(
      result?.error ||
        `Request failed (HTTP ${res.status}). Try again shortly.`,
    );
  if (result?.ok !== true)
    throw Error(
      "Unexpected response from CI Meter. Reload the page and try again.",
    );
}
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").hidden = true), 5000);
}
function alerts() {
  const l = { hour: 60, day: 240, month: 500, percent: 80, ...data.limits };
  show(
    "Usage alerts",
    `<p>Current month · all accounts</p>
 ${data.alerts.map((a) => item(a.title, "", a.body)).join("") || "<p>All accounts are below the thresholds.</p>"}
 <h3>Push to this device</h3><p>Receive alerts even with the dashboard closed. Notifications include private repository names. On iPhone, add this page to your Home Screen and open it there first.</p>
 <div id="push">Checking browser support…</div><p id="feedback" role="status"></p>
 <h3>When alerts fire</h3><p>At ${l.percent}% of an account’s allowance or when charges appear. A repo is flagged after ${l.hour} hosted minutes in jobs started in an hour, ${l.day} in 24 hours, or ${l.month} billed minutes in a month. Unexpected charges outside the private list also trigger an alert.</p>
 <p>HTTP webhook ${data.webhook ? "enabled" : "off · optional in server config"}${data.deliveryFailed ? " · Delivery failed, retrying next sync" : ""}</p>`,
  );
  checkPush();
}
async function registration() {
  if (
    !("serviceWorker" in navigator) ||
    !("PushManager" in window) ||
    !("Notification" in window)
  )
    throw Error(
      "Open in a browser with Web Push support over HTTPS or localhost.",
    );
  await navigator.serviceWorker.register("./sw.js", { scope: "./" });
  return navigator.serviceWorker.ready;
}
async function checkPush() {
  const el = $("push");
  try {
    const reg = await registration(),
      sub = await reg.pushManager.getSubscription();
    el.innerHTML = sub
      ? '<button data-action="test">Send test</button><button data-action="off">Disable push</button>'
      : '<button class="primary" data-action="on">Enable push</button>';
  } catch (e) {
    el.textContent = e.message;
  }
}
async function changePush(action) {
  const msg = $("feedback");
  try {
    if (
      action === "on" &&
      (await Notification.requestPermission()) !== "granted"
    )
      throw Error("Notifications are blocked in browser settings.");
    const reg = await registration();
    let sub = await reg.pushManager.getSubscription();
    if (action === "on") {
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: data.pushKey,
      });
      try {
        await post("subscribe", sub);
      } catch (e) {
        await sub.unsubscribe();
        throw e;
      }
      msg.textContent =
        "Enabled. Current alerts are evaluated at the next sync.";
    } else if (action === "off") {
      await post("unsubscribe", sub);
      await sub.unsubscribe();
      msg.textContent = "Push disabled.";
    } else {
      await post("test", sub);
      msg.textContent = "Test sent.";
    }
    await checkPush();
  } catch (e) {
    msg.textContent = e.message;
  }
}
$("close").onclick = () => $("drawer").close();
$("drawer").onclose = () => {
  if (location.hash === "#alerts") history.replaceState(null, "", "#overview");
};
$("drawer").onclick = (e) => {
  if (e.clientX < $("drawer").getBoundingClientRect().left) $("drawer").close();
};
$("alerts").onclick = () => {
  if (data?.months) alerts();
};
$("refresh").onclick = async () => {
  try {
    await post("sync");
    toast("Refreshing from GitHub…");
    setTimeout(sync, 1200);
  } catch (e) {
    toast(e.message);
  }
};
document.addEventListener("click", (e) => {
  const target = e.target.closest("button,[data-repo]");
  if (!target) return;
  const d = target.dataset,
    row = target.closest("[data-repo]");
  if (row) repo(rows[+row.dataset.repo]);
  if (d.metric) {
    metric = d.metric;
    $("chart").innerHTML = chart();
  }
  if (d.sort) {
    asc = d.sort === sort ? !asc : d.sort === "name";
    sort = d.sort;
    table();
  }
  if (d.day !== undefined) day(+d.day);
  if (d.action === "info") info();
  if (d.action === "outside") outside();
  if (["on", "off", "test"].includes(d.action)) changePush(d.action);
});
for (const ev of ["focusin", "pointerover"])
  document.addEventListener(ev, (e) => {
    const bar = e.target.closest("[data-day]");
    if (bar) tooltip(bar);
  });
window.addEventListener("hashchange", () => {
  if ($("drawer").open) $("drawer").close();
  render();
  window.scrollTo(0, 0);
});
async function sync() {
  try {
    const response = await fetch("api/status");
    if (!response.ok) throw Error();
    const next = await response.json();
    if ($("drawer").open || document.activeElement.matches("input,select"))
      return;
    if (JSON.stringify(next) !== JSON.stringify(data)) {
      data = next;
      render();
    }
  } catch {
    toast("Dashboard unavailable. Retrying…");
  }
}
sync();
setInterval(sync, 15000);
