/* Smart Bus Crowd Detection & Alternative Route System – Coimbatore */

(() => {
  "use strict";

  const state = {
    crowdFilter: "All",
    sortBy: "departure",
    searchQuery: "",
    activeRouteSearch: null, // { source, destination }
    activeModalBus: null,
    buses: [],
    stops: [],
    toastTimer: null,
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, isError = false) {
    const el = $("toast");
    el.textContent = message;
    el.classList.toggle("toast-error", isError);
    el.classList.remove("hidden");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  function crowdBadgeHtml(level, css, pct) {
    const suffix = pct !== undefined ? ` · ${pct}%` : "";
    return `<span class="crowd-badge badge-${escapeHtml(css)}">${escapeHtml(level)}${escapeHtml(suffix)}</span>`;
  }

  function formatTimestamp(isoStr) {
    if (!isoStr) return "Simulated snapshot";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return isoStr;
    return `Simulated snapshot updated: ${dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`;
  }

  async function fetchJson(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    let data;
    try {
      data = await resp.json();
    } catch {
      throw new Error(`Unexpected server response (HTTP ${resp.status}).`);
    }
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (HTTP ${resp.status}).`);
    }
    return data;
  }

  // Render Fleet KPIs & Stacked Distribution Bar
  function renderSummary(summary) {
    if (!summary) return;
    const total = summary.total_buses || 0;
    $("kpi-total").textContent = total;
    $("kpi-total-meta").textContent = "Simulated Coimbatore buses";
    $("kpi-low").textContent = summary.low_count;
    $("kpi-medium").textContent = summary.medium_count;
    $("kpi-high").textContent = summary.high_count;
    $("kpi-full").textContent = summary.full_count;
    $("kpi-avg").textContent = `${summary.average_occupancy_pct}%`;
    $("kpi-seats").textContent = `${summary.total_passengers} / ${summary.total_capacity} pax`;

    const pct = (count) => (total > 0 ? ((count / total) * 100).toFixed(1) : "0");
    $("seg-low").style.width = `${pct(summary.low_count)}%`;
    $("seg-medium").style.width = `${pct(summary.medium_count)}%`;
    $("seg-high").style.width = `${pct(summary.high_count)}%`;
    $("seg-full").style.width = `${pct(summary.full_count)}%`;
  }

  // Render Available Bus Cards
  function renderBusCards(buses, totalCount) {
    const grid = $("bus-grid");
    const countLabel = $("bus-list-count");
    countLabel.textContent = `Showing ${buses.length} of ${totalCount} simulated Coimbatore buses.`;

    if (!buses.length) {
      grid.innerHTML = `
        <div class="empty-state">
          No buses match your current filter. Try clearing the search text or switching the crowd-level filter to <strong>All Buses</strong>.
        </div>`;
      return;
    }

    grid.innerHTML = buses
      .map((bus) => {
        const stopNames = (bus.stops || []).map((s) => s.name);
        const stopsPreview = stopNames.length > 0 ? stopNames.map(escapeHtml).join(" → ") : escapeHtml(bus.route_name);
        return `
          <article class="bus-card">
            <div class="bus-card-header">
              <div class="bus-card-id">
                <span class="bus-num-badge">${escapeHtml(bus.bus_number)}</span>
                <span class="type-badge">${escapeHtml(bus.bus_type)}</span>
              </div>
              ${crowdBadgeHtml(bus.crowd_level, bus.crowd_css)}
            </div>

            <div>
              <h3 class="bus-card-route">${escapeHtml(bus.route_name)}</h3>
              <p class="bus-card-corridor">${escapeHtml(bus.corridor)}</p>
            </div>

            <div class="occupancy-block">
              <div class="occupancy-row">
                <span>Occupancy: <strong>${bus.occupancy_pct}%</strong></span>
                <span><strong>${bus.passenger_count}</strong> / ${bus.capacity} pax (${bus.available_seats} left)</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill fill-${escapeHtml(bus.crowd_css)}" style="width: ${bus.occupancy_pct}%"></div>
              </div>
            </div>

            <div class="stops-preview" title="${stopsPreview}">
              ${stopsPreview}
            </div>

            <div class="bus-card-footer">
              <div class="bus-metrics">
                <span>Dep: <strong>${bus.next_departure_mins}m</strong></span>
                <span>Dur: <strong>${bus.estimated_duration_mins}m</strong></span>
                <span>Fare: <strong>₹${bus.fare_inr}</strong></span>
              </div>
              <button type="button" class="btn btn-outline btn-sm btn-view-details" data-bus-id="${bus.id}">
                Details
              </button>
            </div>
          </article>
        `;
      })
      .join("");
  }

  async function loadBuses() {
    const params = new URLSearchParams();
    if (state.searchQuery.trim()) params.set("q", state.searchQuery.trim());
    if (state.crowdFilter !== "All") params.set("crowd_level", state.crowdFilter);
    if (state.sortBy) params.set("sort", state.sortBy);

    try {
      const data = await fetchJson(`/api/buses?${params.toString()}`);
      state.buses = data.buses;
      renderSummary(data.summary);
      renderBusCards(data.buses, data.total_count);
    } catch (err) {
      $("bus-grid").innerHTML = `<div class="empty-state">Failed to load buses: ${escapeHtml(err.message)}</div>`;
      showToast(err.message, true);
    }
  }

  function syncFilterButtons(level) {
    state.crowdFilter = level;
    document.querySelectorAll(".filter-pills .pill").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.crowd === level);
    });
  }

  // Render Route Recommendation Results
  function renderRecommendedCard(rec) {
    const isTransfer = rec.option_type === "transfer";
    const eyebrow =
      rec.option_type === "later_direct"
        ? "Recommended Alternative · Less Crowded Later Direct Bus"
        : isTransfer
        ? `Recommended Alternative · 1-Transfer via ${rec.transfer_stop}`
        : "Recommended Least Crowded Suitable Bus";

    const legsHtml = isTransfer
      ? `
        <div class="legs-list">
          <div class="leg-card">
            <div class="leg-info">
              <div class="leg-title">
                <span class="bus-num-badge">${escapeHtml(rec.legs[0].bus_number)}</span>
                <span>${escapeHtml(rec.legs[0].from_stop)} → ${escapeHtml(rec.legs[0].to_stop)}</span>
                ${crowdBadgeHtml(rec.legs[0].crowd_level, rec.legs[0].crowd_css, rec.legs[0].occupancy_pct)}
              </div>
              <div class="leg-stops">
                ${rec.legs[0].passenger_count}/${rec.legs[0].capacity} pax · Departs in ${rec.legs[0].next_departure_mins} mins · ${rec.legs[0].duration_mins} mins
              </div>
              <div class="leg-stops">Stops: ${rec.legs[0].stops.map(escapeHtml).join(" → ")}</div>
            </div>
            <button type="button" class="btn btn-outline btn-sm btn-view-details" data-bus-id="${rec.legs[0].bus_id}">Inspect</button>
          </div>
          <div class="transfer-divider">
            ⇄ Transfer at <strong>${escapeHtml(rec.transfer_stop)}</strong> (${escapeHtml(rec.transfer_note)})
          </div>
          <div class="leg-card">
            <div class="leg-info">
              <div class="leg-title">
                <span class="bus-num-badge">${escapeHtml(rec.legs[1].bus_number)}</span>
                <span>${escapeHtml(rec.legs[1].from_stop)} → ${escapeHtml(rec.legs[1].to_stop)}</span>
                ${crowdBadgeHtml(rec.legs[1].crowd_level, rec.legs[1].crowd_css, rec.legs[1].occupancy_pct)}
              </div>
              <div class="leg-stops">
                ${rec.legs[1].passenger_count}/${rec.legs[1].capacity} pax · Next dep in ${rec.legs[1].next_departure_mins} mins · ${rec.legs[1].duration_mins} mins
              </div>
              <div class="leg-stops">Stops: ${rec.legs[1].stops.map(escapeHtml).join(" → ")}</div>
            </div>
            <button type="button" class="btn btn-outline btn-sm btn-view-details" data-bus-id="${rec.legs[1].bus_id}">Inspect</button>
          </div>
        </div>`
      : `
        <div class="stops-preview" style="margin-top:12px">
          <strong>Route Stops:</strong> ${rec.segment_stops.map(escapeHtml).join(" → ")}
        </div>`;

    const inspectBtn = !isTransfer
      ? `<button type="button" class="btn btn-outline btn-sm btn-view-details" data-bus-id="${rec.bus_id}">View Occupancy Details</button>`
      : "";

    return `
      <div class="recommended-box">
        <span class="recommended-eyebrow">${escapeHtml(eyebrow)}</span>
        <div class="rec-header">
          <div class="rec-main-title">
            <span class="bus-num-badge">${escapeHtml(rec.bus_number)}</span>
            <span class="rec-route">${escapeHtml(rec.route_name)}</span>
            ${crowdBadgeHtml(rec.crowd_level, rec.crowd_css, rec.occupancy_pct)}
          </div>
          ${inspectBtn}
        </div>

        <div class="progress-track progress-lg">
          <div class="progress-fill fill-${escapeHtml(rec.crowd_css)}" style="width: ${rec.occupancy_pct}%"></div>
        </div>

        <div class="rec-meta-grid">
          <div class="rec-stat">
            <span>Crowd Level</span>
            <strong>${escapeHtml(rec.crowd_level)} (${rec.occupancy_pct}%)</strong>
          </div>
          <div class="rec-stat">
            <span>Passengers</span>
            <strong>${isTransfer ? `${rec.legs[0].passenger_count}/${rec.legs[0].capacity} &amp; ${rec.legs[1].passenger_count}/${rec.legs[1].capacity}` : `${rec.passenger_count} / ${rec.capacity}`}</strong>
          </div>
          <div class="rec-stat">
            <span>Est. Journey</span>
            <strong>${rec.total_duration_mins} mins</strong>
          </div>
          <div class="rec-stat">
            <span>Next Departure</span>
            <strong>in ${rec.next_departure_mins} mins</strong>
          </div>
          <div class="rec-stat">
            <span>Est. Fare</span>
            <strong>₹${rec.fare_inr}</strong>
          </div>
        </div>

        ${legsHtml}
      </div>
    `;
  }

  function renderDirectOptionCard(bus, recommended) {
    const isBest =
      recommended &&
      recommended.option_type !== "transfer" &&
      recommended.bus_number === bus.bus_number;
    const classes = ["option-card"];
    if (bus.is_full) classes.push("is-full-card");
    if (isBest) classes.push("is-best-card");

    return `
      <div class="${classes.join(" ")}">
        <div class="option-top">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="bus-num-badge">${escapeHtml(bus.bus_number)}</span>
            <div>
              <div class="option-tag">${escapeHtml(bus.label)}${isBest ? " · Best Pick" : ""}</div>
              <strong style="font-size:0.9rem;">${escapeHtml(bus.route_name)}</strong>
            </div>
          </div>
          ${crowdBadgeHtml(bus.crowd_level, bus.crowd_css, bus.occupancy_pct)}
        </div>
        <div class="progress-track">
          <div class="progress-fill fill-${escapeHtml(bus.crowd_css)}" style="width: ${bus.occupancy_pct}%"></div>
        </div>
        <div class="option-stats">
          <span>Pax: <strong>${bus.passenger_count}/${bus.capacity}</strong></span>
          <span>Dep: <strong>${bus.next_departure_mins}m</strong></span>
          <span>Duration: <strong>${bus.estimated_duration_mins}m</strong></span>
          <span>Fare: <strong>₹${bus.fare_inr}</strong></span>
        </div>
        <div style="display:flex;justify-content:flex-end;">
          <button type="button" class="btn btn-outline btn-sm btn-view-details" data-bus-id="${bus.bus_id}">
            Details / Edit Load
          </button>
        </div>
      </div>
    `;
  }

  function renderAlternativeOptionCard(alt, recommended) {
    const isBest =
      recommended &&
      recommended.bus_number === alt.bus_number &&
      recommended.option_type === alt.option_type;
    const isTransfer = alt.option_type === "transfer";
    const transferDetail = isTransfer
      ? `<div class="muted-small">Transfer at <strong>${escapeHtml(alt.transfer_stop)}</strong> · ${escapeHtml(alt.transfer_note)} · Legs: ${alt.legs[0].bus_number} (${alt.legs[0].occupancy_pct}%) → ${alt.legs[1].bus_number} (${alt.legs[1].occupancy_pct}%)</div>`
      : `<div class="muted-small">Stops: ${alt.segment_stops.map(escapeHtml).join(" → ")}</div>`;

    return `
      <div class="option-card ${isBest ? "is-best-card" : ""}">
        <div class="option-top">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="bus-num-badge">${escapeHtml(alt.bus_number)}</span>
            <div>
              <div class="option-tag">${escapeHtml(alt.label)}${isBest ? " · Recommended" : ""}</div>
              <strong style="font-size:0.9rem;">${escapeHtml(alt.route_name)}</strong>
            </div>
          </div>
          ${crowdBadgeHtml(alt.crowd_level, alt.crowd_css, alt.occupancy_pct)}
        </div>
        <div class="progress-track">
          <div class="progress-fill fill-${escapeHtml(alt.crowd_css)}" style="width: ${alt.occupancy_pct}%"></div>
        </div>
        <div class="option-stats">
          <span>${isTransfer ? "Worst leg" : "Occupancy"}: <strong>${alt.occupancy_pct}%</strong></span>
          <span>Est. Duration: <strong>${alt.total_duration_mins}m</strong></span>
          <span>Dep: <strong>${alt.next_departure_mins}m</strong></span>
          <span>Fare: <strong>₹${alt.fare_inr}</strong></span>
        </div>
        ${transferDetail}
      </div>
    `;
  }

  function verificationBadgeHtml(stop) {
    const tier = stop.verification_tier || "needs_verification";
    if (tier === "needs_verification") {
      return `<span class="verify-badge verify-pending">Needs Verification</span>`;
    }
    return `<span class="verify-badge verify-referenced">Referenced · Verify Live</span>`;
  }

  function renderPreliminaryMatchCard(result) {
    const prelim = result.preliminary_route_match;
    const srcStop = result.source_stop;
    const dstStop = result.destination_stop;
    if (!prelim || !srcStop || !dstStop) return "";

    let matchHtml = "";
    if (prelim.direct_route_numbers && prelim.direct_route_numbers.length) {
      matchHtml = `
        <div>
          <span class="muted-small" style="display:block;margin-bottom:4px;"><strong>Shared route numbers (direct reference):</strong></span>
          <div class="route-chip-list">
            ${prelim.direct_route_numbers.map((r) => `<span class="route-ref-chip">Route ${escapeHtml(r)}</span>`).join("")}
          </div>
        </div>`;
    } else if (prelim.transfer_references && prelim.transfer_references.length) {
      matchHtml = `
        <div>
          <span class="muted-small" style="display:block;margin-bottom:6px;"><strong>Preliminary 1-transfer route references (via shared CSV stops):</strong></span>
          <div class="legs-list" style="margin-top:0">
            ${prelim.transfer_references
              .map(
                (t) => `
                  <div class="leg-card" style="padding:8px 12px;">
                    <div class="leg-info">
                      <div class="leg-title" style="font-size:0.84rem;">
                        Via <strong>${escapeHtml(t.via_stop_name)}</strong>
                        <span class="muted-tag">(${escapeHtml(t.via_stop_id)} · ${escapeHtml(t.via_region)})</span>
                      </div>
                      <div class="leg-stops">
                        Leg 1 routes: <strong>${t.first_leg_routes.map(escapeHtml).join(", ")}</strong> ·
                        Leg 2 routes: <strong>${t.second_leg_routes.map(escapeHtml).join(", ")}</strong>
                      </div>
                    </div>
                  </div>`
              )
              .join("")}
          </div>
        </div>`;
    }

    const notesHtml =
      prelim.notes && prelim.notes.length
        ? `<ul class="muted-small" style="margin:0;padding-left:18px;">${prelim.notes.map((n) => `<li>${escapeHtml(n)}</li>`).join("")}</ul>`
        : "";

    const renderStopMeta = (label, stop) => {
      const coords =
        stop.latitude !== null && stop.longitude !== null
          ? `${escapeHtml(stop.latitude)}, ${escapeHtml(stop.longitude)}`
          : `<span class="missing-val">Missing (not invented)</span>`;
      const routesText = stop.known_route_numbers
        ? escapeHtml(stop.known_route_numbers)
        : `<span class="missing-val">Not listed in starter CSV</span>`;
      return `
        <div class="stop-meta-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
            <strong>${escapeHtml(label)}: ${escapeHtml(stop.name)}</strong>
            ${verificationBadgeHtml(stop)}
          </div>
          <div>ID: <strong>${escapeHtml(stop.stop_id)}</strong> · Area: ${escapeHtml(stop.area)} · Region: ${escapeHtml(stop.region)}</div>
          <div>Role: ${escapeHtml(stop.stop_role)} · Evidence: ${escapeHtml(stop.evidence_status)}</div>
          <div>Known routes: ${routesText}</div>
          <div>Coordinates (lat, lon): ${coords}</div>
          <div>Source: ${escapeHtml(stop.data_source)}</div>
          <div>Note: ${escapeHtml(stop.verification_note)}</div>
        </div>`;
    };

    return `
      <div class="prelim-match-card">
        <div class="prelim-match-header">
          <h4>Preliminary Route Matching (Starter CSV <code>known_route_numbers</code>)</h4>
          <span class="verify-badge verify-pending">Unverified Live Service</span>
        </div>
        <p class="muted-small" style="margin:0;">${escapeHtml(prelim.summary_message)}</p>
        ${matchHtml}
        ${notesHtml}
        <div class="stop-meta-grid">
          ${renderStopMeta("From", srcStop)}
          ${renderStopMeta("To", dstStop)}
        </div>
      </div>
    `;
  }

  function renderStopsTable(stops, filterText = "") {
    const body = $("stops-table-body");
    if (!body) return;
    const q = (filterText || "").trim().toLowerCase();
    const filtered = q
      ? stops.filter(
          (s) =>
            (s.stop_id || "").toLowerCase().includes(q) ||
            (s.name || "").toLowerCase().includes(q) ||
            (s.area || "").toLowerCase().includes(q) ||
            (s.region || "").toLowerCase().includes(q) ||
            (s.stop_role || "").toLowerCase().includes(q) ||
            (s.known_route_numbers || "").toLowerCase().includes(q) ||
            (s.evidence_status || "").toLowerCase().includes(q)
        )
      : stops;

    const meta = $("stops-table-meta");
    if (meta) {
      meta.textContent = `Showing ${filtered.length} of ${stops.length} starter stops (0 fabricated coordinates)`;
    }

    if (!filtered.length) {
      body.innerHTML = `<tr><td colspan="11" class="muted-small">No stops match "${escapeHtml(filterText)}".</td></tr>`;
      return;
    }

    body.innerHTML = filtered
      .map((s) => {
        const latCell = s.latitude !== null ? escapeHtml(s.latitude) : `<span class="missing-val">NULL (missing)</span>`;
        const lonCell = s.longitude !== null ? escapeHtml(s.longitude) : `<span class="missing-val">NULL (missing)</span>`;
        const routesCell = s.known_route_numbers ? escapeHtml(s.known_route_numbers) : `<span class="missing-val">—</span>`;
        return `
          <tr>
            <td><strong>${escapeHtml(s.stop_id)}</strong></td>
            <td><strong>${escapeHtml(s.name)}</strong></td>
            <td>${escapeHtml(s.area)}</td>
            <td>${escapeHtml(s.region)}</td>
            <td>${escapeHtml(s.stop_role)}</td>
            <td>${verificationBadgeHtml(s)}<div class="muted-small">${escapeHtml(s.evidence_status)}</div></td>
            <td>${routesCell}</td>
            <td>${latCell}</td>
            <td>${lonCell}</td>
            <td>${escapeHtml(s.data_source)}</td>
            <td>${escapeHtml(s.verification_note)}</td>
          </tr>`;
      })
      .join("");
  }

  function syncStopDropdowns(stops) {
    const sourceEl = $("source-input");
    const destEl = $("destination-input");
    if (!sourceEl || !destEl || !Array.isArray(stops)) return;

    const buildOptions = (placeholder, currentVal) => {
      const opts = [`<option value="">${escapeHtml(placeholder)}</option>`];
      for (const s of stops) {
        const label = `${s.name} (${s.stop_id} · ${s.region})`;
        const selected = currentVal && currentVal.toLowerCase() === s.name.toLowerCase() ? " selected" : "";
        opts.push(`<option value="${escapeHtml(s.name)}"${selected}>${escapeHtml(label)}</option>`);
      }
      return opts.join("");
    };

    const prevSrc = sourceEl.value;
    const prevDst = destEl.value;
    sourceEl.innerHTML = buildOptions("Select starting bus stop…", prevSrc);
    destEl.innerHTML = buildOptions("Select destination bus stop…", prevDst);
  }

  async function loadStops() {
    try {
      const data = await fetchJson("/api/stops");
      state.stops = data.stops || [];
      syncStopDropdowns(state.stops);
      renderStopsTable(state.stops, $("stops-table-search")?.value || "");
    } catch (err) {
      const body = $("stops-table-body");
      if (body) {
        body.innerHTML = `<tr><td colspan="11" class="muted-small">Failed to load stops: ${escapeHtml(err.message)}</td></tr>`;
      }
    }
  }

  function renderSearchResults(result) {
    const container = $("search-results");
    $("search-error").classList.add("hidden");
    container.classList.remove("hidden");

    const hasNoSimData =
      result.status === "no_suitable_alternative" &&
      (!result.direct_buses || result.direct_buses.length === 0) &&
      (!result.alternative_routes || result.alternative_routes.length === 0);

    let bannerClass = "status-direct";
    let bannerTitle = `Best Route: ${result.source} → ${result.destination}`;
    if (result.status === "alternative_recommended") {
      bannerClass = "status-alt";
      bannerTitle = `Alternative Route Recommended: ${result.source} → ${result.destination}`;
    } else if (hasNoSimData) {
      bannerClass = "status-alt";
      bannerTitle = `Preliminary Match Only (No Simulated Bus Occupancy Record): ${result.source} → ${result.destination}`;
    } else if (result.status === "no_suitable_alternative") {
      bannerClass = "status-none";
      bannerTitle = `No Suitable Alternative Available: ${result.source} → ${result.destination}`;
    }

    const triggerHtml = result.trigger_reason
      ? `<p><strong>Reason:</strong> ${escapeHtml(result.trigger_reason)}</p>`
      : "";

    const recommendedHtml = result.recommended
      ? renderRecommendedCard(result.recommended)
      : hasNoSimData
      ? `
        <div class="alert alert-info" style="margin-top:0">
          <strong>No simulated crowd/schedule data for this stop pair.</strong>
          No fabricated bus schedules or passenger counts were invented. See the preliminary starter CSV route reference below.
        </div>`
      : `
        <div class="alert alert-error" style="margin-top:0">
          <strong>No suitable bus available.</strong> ${escapeHtml(result.message)}
          Try checking again later, clicking <em>Simulate Update</em>, or adjusting passenger counts in the bus cards below.
        </div>`;

    const prelimHtml = renderPreliminaryMatchCard(result);

    const directHtml =
      result.direct_buses && result.direct_buses.length
        ? `
          <div>
            <h4 class="section-label">Simulated Direct Buses (${result.direct_buses.length} found, ordered by next departure)</h4>
            <div class="results-subgrid">
              ${result.direct_buses.map((b) => renderDirectOptionCard(b, result.recommended)).join("")}
            </div>
          </div>`
        : `
          <div>
            <h4 class="section-label">Simulated Direct Buses</h4>
            <div class="empty-state">No simulated direct bus schedule operates from ${escapeHtml(result.source)} to ${escapeHtml(result.destination)} in the demo fleet.</div>
          </div>`;

    const altHtml =
      result.alternative_triggered && result.alternative_routes && result.alternative_routes.length
        ? `
          <div>
            <h4 class="section-label">Alternative Routes Found (${result.alternative_routes.length})</h4>
            <div class="results-subgrid">
              ${result.alternative_routes.map((alt) => renderAlternativeOptionCard(alt, result.recommended)).join("")}
            </div>
          </div>`
        : "";

    container.innerHTML = `
      <div class="results-summary-banner ${bannerClass}">
        <h3>${escapeHtml(bannerTitle)}</h3>
        ${triggerHtml}
        <p>${escapeHtml(result.message)}</p>
      </div>
      ${prelimHtml}
      ${recommendedHtml}
      ${altHtml}
      ${directHtml}
    `;
  }

  async function runRouteSearch(source, destination) {
    const errorEl = $("search-error");
    const resultsEl = $("search-results");
    errorEl.classList.add("hidden");

    const src = (source || "").trim().replace(/\s+/g, " ");
    const dst = (destination || "").trim().replace(/\s+/g, " ");

    if (!src && !dst) {
      resultsEl.classList.add("hidden");
      errorEl.textContent = "Please enter both a starting point and a destination.";
      errorEl.classList.remove("hidden");
      return;
    }
    if (!src || !dst) {
      resultsEl.classList.add("hidden");
      errorEl.textContent = !src
        ? "Please enter a starting point."
        : "Please enter a destination.";
      errorEl.classList.remove("hidden");
      return;
    }
    if (src.toLowerCase() === dst.toLowerCase()) {
      resultsEl.classList.add("hidden");
      errorEl.textContent = "Starting point and destination cannot be the same stop.";
      errorEl.classList.remove("hidden");
      return;
    }

    const searchBtn = $("btn-search");
    searchBtn.disabled = true;
    try {
      const data = await fetchJson("/api/search", {
        method: "POST",
        body: JSON.stringify({ source: src, destination: dst }),
      });
      state.activeRouteSearch = { source: data.source, destination: data.destination };
      $("source-input").value = data.source;
      $("destination-input").value = data.destination;
      renderSearchResults(data);
    } catch (err) {
      state.activeRouteSearch = null;
      resultsEl.classList.add("hidden");
      errorEl.textContent = err.message;
      errorEl.classList.remove("hidden");
    } finally {
      searchBtn.disabled = false;
    }
  }

  // Modal Details & Simulated Occupancy Editor
  async function openBusModal(busId) {
    try {
      const data = await fetchJson(`/api/buses/${busId}`);
      const bus = data.bus;
      state.activeModalBus = bus;
      populateModal(bus);
      $("bus-modal").classList.remove("hidden");
      document.body.style.overflow = "hidden";
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function populateModal(bus) {
    $("modal-bus-number").textContent = bus.bus_number;
    $("modal-title").textContent = bus.route_name;
    $("modal-subtitle").textContent = `${bus.bus_type} · ${bus.corridor} · Route ${bus.route_code}`;

    const badge = $("modal-crowd-badge");
    badge.className = `crowd-badge badge-${bus.crowd_css}`;
    badge.textContent = `${bus.crowd_level} (${bus.crowd_range})`;

    $("modal-occ-pct").textContent = `${bus.occupancy_pct}%`;
    $("modal-pax").textContent = `${bus.passenger_count} / ${bus.capacity}`;
    $("modal-seats").textContent = `${bus.available_seats} seats`;
    $("modal-duration").textContent = `${bus.estimated_duration_mins} mins`;
    $("modal-departure").textContent = `in ${bus.next_departure_mins} mins`;
    $("modal-fare").textContent = `₹${bus.fare_inr} · ${bus.distance_km} km`;

    const fill = $("modal-progress-fill");
    fill.className = `progress-fill fill-${bus.crowd_css}`;
    fill.style.width = `${bus.occupancy_pct}%`;
    $("modal-crowd-desc").textContent = bus.crowd_description;

    const slider = $("modal-slider");
    const numInput = $("modal-pax-input");
    slider.max = bus.capacity;
    numInput.max = bus.capacity;
    slider.value = bus.passenger_count;
    numInput.value = bus.passenger_count;
    $("modal-error").classList.add("hidden");

    const stopsList = $("modal-stops-timeline");
    stopsList.innerHTML = (bus.stops || [])
      .map(
        (s, idx) => `
          <li>
            <span>
              <strong>${escapeHtml(s.name)}</strong>
              ${s.is_hub ? '<span class="hub-tag">Hub</span>' : ""}
              ${idx === 0 ? '<span class="muted-tag"> · Origin</span>' : idx === bus.stops.length - 1 ? '<span class="muted-tag"> · Terminus</span>' : ""}
            </span>
            <span class="stop-time">${s.minutes_from_origin === 0 ? "Start (0 min)" : `+${s.minutes_from_origin} mins`}</span>
          </li>`
      )
      .join("");

    $("modal-updated-at").textContent = formatTimestamp(bus.last_updated);
  }

  function closeBusModal() {
    $("bus-modal").classList.add("hidden");
    document.body.style.overflow = "";
    state.activeModalBus = null;
  }

  async function saveModalPassengerCount() {
    if (!state.activeModalBus) return;
    const rawVal = $("modal-pax-input").value.trim();
    const errEl = $("modal-error");
    errEl.classList.add("hidden");

    const parsed = Number(rawVal);
    if (rawVal === "" || !Number.isInteger(parsed)) {
      errEl.textContent = "Please enter a whole number for passenger count.";
      errEl.classList.remove("hidden");
      return;
    }
    if (parsed < 0 || parsed > state.activeModalBus.capacity) {
      errEl.textContent = `Passenger count must be between 0 and ${state.activeModalBus.capacity}.`;
      errEl.classList.remove("hidden");
      return;
    }

    const saveBtn = $("modal-save-pax");
    saveBtn.disabled = true;
    try {
      const data = await fetchJson(`/api/buses/${state.activeModalBus.id}/occupancy`, {
        method: "PUT",
        body: JSON.stringify({ passenger_count: parsed }),
      });
      state.activeModalBus = data.bus;
      populateModal(data.bus);
      await loadBuses();
      if (state.activeRouteSearch) {
        await runRouteSearch(state.activeRouteSearch.source, state.activeRouteSearch.destination);
      }
      showToast(`Bus ${data.bus.bus_number} updated to ${data.bus.passenger_count}/${data.bus.capacity} (${data.bus.crowd_level}).`);
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    } finally {
      saveBtn.disabled = false;
    }
  }

  // Simulate / Reset actions
  async function handleSimulate() {
    const btn = $("btn-simulate");
    btn.disabled = true;
    try {
      const data = await fetchJson("/api/simulate", { method: "POST" });
      await loadBuses();
      if (state.activeRouteSearch) {
        await runRouteSearch(state.activeRouteSearch.source, state.activeRouteSearch.destination);
      }
      showToast(data.message);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  }

  async function handleReset() {
    const btn = $("btn-reset");
    btn.disabled = true;
    try {
      const data = await fetchJson("/api/reset", { method: "POST" });
      await loadBuses();
      if (state.activeRouteSearch) {
        await runRouteSearch(state.activeRouteSearch.source, state.activeRouteSearch.destination);
      }
      showToast(data.message);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  }

  // Wire up event listeners
  function initEvents() {
    $("route-search-form").addEventListener("submit", (e) => {
      e.preventDefault();
      runRouteSearch($("source-input").value, $("destination-input").value);
    });

    $("btn-swap").addEventListener("click", () => {
      const src = $("source-input").value;
      $("source-input").value = $("destination-input").value;
      $("destination-input").value = src;
    });

    $("btn-clear-search").addEventListener("click", () => {
      $("source-input").value = "";
      $("destination-input").value = "";
      $("search-error").classList.add("hidden");
      $("search-results").classList.add("hidden");
      state.activeRouteSearch = null;
    });

    document.querySelectorAll(".preset-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        $("source-input").value = chip.dataset.src;
        $("destination-input").value = chip.dataset.dst;
        runRouteSearch(chip.dataset.src, chip.dataset.dst);
      });
    });

    document.querySelectorAll(".filter-pills .pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        syncFilterButtons(pill.dataset.crowd);
        loadBuses();
      });
    });

    document.querySelectorAll("button.kpi-card[data-filter]").forEach((card) => {
      card.addEventListener("click", () => {
        syncFilterButtons(card.dataset.filter);
        loadBuses();
        $("buses-heading").scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });

    let searchDebounce;
    $("fleet-search").addEventListener("input", (e) => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(() => {
        state.searchQuery = e.target.value;
        loadBuses();
      }, 180);
    });

    $("fleet-sort").addEventListener("change", (e) => {
      state.sortBy = e.target.value;
      loadBuses();
    });

    let stopsTableDebounce;
    const stopsSearchInput = $("stops-table-search");
    if (stopsSearchInput) {
      stopsSearchInput.addEventListener("input", (e) => {
        clearTimeout(stopsTableDebounce);
        stopsTableDebounce = setTimeout(() => {
          renderStopsTable(state.stops, e.target.value);
        }, 140);
      });
    }

    $("btn-simulate").addEventListener("click", handleSimulate);
    $("btn-reset").addEventListener("click", handleReset);

    // Event delegation for Details buttons across bus grid and search results
    document.body.addEventListener("click", (e) => {
      const btn = e.target.closest(".btn-view-details");
      if (btn && btn.dataset.busId) {
        openBusModal(Number(btn.dataset.busId));
      }
    });

    // Modal controls
    $("modal-close").addEventListener("click", closeBusModal);
    $("bus-modal").addEventListener("click", (e) => {
      if (e.target === $("bus-modal")) closeBusModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !$("bus-modal").classList.contains("hidden")) {
        closeBusModal();
      }
    });

    $("modal-slider").addEventListener("input", (e) => {
      $("modal-pax-input").value = e.target.value;
    });
    $("modal-pax-input").addEventListener("input", (e) => {
      if (state.activeModalBus) {
        const val = Math.max(0, Math.min(state.activeModalBus.capacity, Number(e.target.value) || 0));
        $("modal-slider").value = val;
      }
    });
    $("modal-save-pax").addEventListener("click", saveModalPassengerCount);

    document.querySelectorAll(".mini-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!state.activeModalBus) return;
        const pct = Number(btn.dataset.pct);
        const count = Math.round((state.activeModalBus.capacity * pct) / 100);
        $("modal-slider").value = count;
        $("modal-pax-input").value = count;
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initEvents();
    loadStops();
    loadBuses();
  });
})();
