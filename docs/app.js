"use strict";

function parseAshbySlug(raw) {
  const val = String(raw || "").trim();
  if (!val) return null;
  if (!val.includes("://") && !val.includes("/")) {
    return val.includes(".") ? val.split(".")[0].toLowerCase() : val.toLowerCase();
  }
  const cand = val.includes("://") ? val : `https://${val}`;
  let u;
  try {
    u = new URL(cand);
  } catch {
    return null;
  }
  const host = (u.hostname || "").toLowerCase();
  const parts = u.pathname.split("/").filter(Boolean);
  if ((host === "jobs.ashbyhq.com" || host === "ashbyhq.com") && parts[0]) return parts[0];
  if (host === "api.ashbyhq.com" && parts[1] === "job-board" && parts[2]) return parts[2];
  return host.replace(/^(www|jobs|careers)\./, "").split(".")[0] || null;
}

function normalizeJobs(payload, slug) {
  const jobs = payload && Array.isArray(payload.jobs) ? payload.jobs : [];
  return jobs
    .filter((j) => j && j.isListed !== false && j.id)
    .map((j) => {
      const comp = j.compensation || {};
      const compText = comp.compensationTierSummary || comp.scrapeableCompensationSalarySummary || "";
      let sMin = null;
      let sMax = null;
      let sCur = null;
      let equity = /equity/i.test(compText);
      for (const p of comp.summaryComponents || []) {
        if (!p || typeof p !== "object") continue;
        if (/equity/i.test(String(p.label || p.compensationType || ""))) equity = true;
        if (sMin == null && p.minValue != null) {
          sMin = Number(p.minValue);
          sMax = p.maxValue != null ? Number(p.maxValue) : null;
          sCur = p.currencyCode || null;
        }
      }
      const wp = j.workplaceType || "";
      const loc = j.location || "";
      const isRemote = Boolean(j.isRemote || /remote/i.test(wp) || /remote/i.test(loc));
      return {
        jobKey: `ashby:${slug}:${j.id}`,
        jobId: String(j.id),
        companySlug: slug,
        title: String(j.title || "").trim(),
        department: j.department || "",
        team: j.team || "",
        location: loc,
        isRemote,
        salaryMin: Number.isFinite(sMin) ? sMin : null,
        salaryMax: Number.isFinite(sMax) ? sMax : null,
        salaryCurrency: sCur,
        offersEquity: equity,
        compensationText: compText,
        publishedAt: j.publishedAt || "",
        jobUrl: j.jobUrl || `https://jobs.ashbyhq.com/${slug}/${j.id}`,
      };
    });
}

function csvEscape(v) {
  const s = String(v == null ? "" : v);
  if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

function toCsv(rows) {
  const cols = [
    "jobKey", "companySlug", "title", "department", "team", "location", "isRemote",
    "salaryMin", "salaryMax", "salaryCurrency", "offersEquity", "compensationText", "publishedAt", "jobUrl",
  ];
  return [cols.join(","), ...rows.map((r) => cols.map((c) => csvEscape(r[c])).join(","))].join("\r\n");
}

if (typeof document !== "undefined") {
  let allJobs = [];
  const $ = (id) => document.getElementById(id);

  function downloadFile(name, mime, text) {
    const blob = new Blob([text], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function filteredJobs() {
    const q = ($("filter-q").value || "").trim().toLowerCase();
    const minSal = parseFloat($("min-salary").value);
    const rem = $("remote-only").checked;
    const salOnly = $("salary-only").checked;
    return allJobs.filter((j) => {
      if (rem && !j.isRemote) return false;
      if (salOnly && j.salaryMin == null && !j.compensationText) return false;
      const best = j.salaryMax != null ? j.salaryMax : j.salaryMin;
      if (Number.isFinite(minSal) && minSal > 0 && (best == null || best < minSal)) return false;
      if (q) {
        const hay = `${j.title} ${j.department} ${j.team} ${j.location} ${j.compensationText}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderJobs() {
    const rows = filteredJobs();
    $("result-count").textContent = `Showing ${rows.length} of ${allJobs.length} Ashby roles`;
    const list = $("jobs-list");
    list.innerHTML = "";
    if (!rows.length) {
      list.innerHTML = '<div class="empty">No matching Ashby jobs.</div>';
      return;
    }
    const frag = document.createDocumentFragment();
    for (const j of rows) {
      const card = document.createElement("article");
      card.className = "card";
      const remTag = j.isRemote ? '<span class="tag rem">Remote</span>' : "";
      const compTag = j.compensationText ? `<span class="tag comp">${j.compensationText}</span>` : "";
      card.innerHTML = `
        <div class="card-head">
          <span class="badge">${j.companySlug} &middot; ${j.department || "General"}</span>
          <span class="meta">${(j.publishedAt || "").slice(0, 10)}</span>
        </div>
        <h3><a target="_blank" rel="noopener"></a></h3>
        <div class="card-foot">
          <span class="meta"></span>
          <span class="tags">${remTag} ${compTag}</span>
        </div>
      `;
      const a = card.querySelector("h3 a");
      a.href = j.jobUrl;
      a.textContent = j.title;
      card.querySelector(".card-foot .meta").textContent = j.location || "Unspecified";
      frag.appendChild(card);
    }
    list.appendChild(frag);
  }

  async function runFetch() {
    const raw = $("target-input").value.trim();
    const status = $("status");
    const slug = parseAshbySlug(raw);
    if (!slug) {
      status.textContent = "Enter an Ashby board URL (jobs.ashbyhq.com/ramp) or slug.";
      return;
    }
    $("fetch-btn").disabled = true;
    status.textContent = `Fetching live Ashby board for "${slug}"...`;
    try {
      const r = await fetch(`https://api.ashbyhq.com/posting-api/job-board/${encodeURIComponent(slug)}?includeCompensation=true`);
      if (!r.ok) throw new Error(`HTTP ${r.status} — board "${slug}" not found on Ashby.`);
      const d = await r.json();
      allJobs = normalizeJobs(d, slug);
      const withComp = allJobs.filter((j) => j.compensationText).length;
      status.textContent = `Loaded ${allJobs.length} Ashby jobs (${withComp} with published salary data).`;
      renderJobs();
    } catch (err) {
      status.textContent = `Error: ${err.message}`;
    } finally {
      $("fetch-btn").disabled = false;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("fetch-btn").addEventListener("click", runFetch);
    $("filter-q").addEventListener("input", renderJobs);
    $("min-salary").addEventListener("input", renderJobs);
    $("remote-only").addEventListener("change", renderJobs);
    $("salary-only").addEventListener("change", renderJobs);
    document.querySelectorAll("[data-example]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("target-input").value = btn.getAttribute("data-example");
        runFetch();
      });
    });
    $("dl-csv").addEventListener("click", () => {
      const rows = filteredJobs();
      if (rows.length) downloadFile("ashby-jobs.csv", "text/csv;charset=utf-8", toCsv(rows));
    });
    $("dl-json").addEventListener("click", () => {
      const rows = filteredJobs();
      if (rows.length) downloadFile("ashby-jobs.json", "application/json;charset=utf-8", JSON.stringify(rows, null, 2));
    });
    runFetch();
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { parseAshbySlug, normalizeJobs, toCsv };
}
