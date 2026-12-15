const state = {
  students: [],
  drives: [],
  selectedStudentId: "",
};

const NEXT_STAGE_MAP = {
  REGISTERED: "OA",
  OA: "TECHNICAL",
  TECHNICAL: "HR",
  HR: "OFFERED",
};

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(message, isError = false) {
  const el = document.getElementById("toastBanner");
  el.textContent = message;
  el.classList.remove("hidden", "error");
  if (isError) el.classList.add("error");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 4000);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : detail?.message || JSON.stringify(detail) || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

function setupTabs() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });
}

function setupModals() {
  document.getElementById("btnOpenStudentModal").addEventListener("click", () => {
    document.getElementById("studentModal").classList.remove("hidden");
  });
  document.getElementById("btnOpenDriveModal").addEventListener("click", () => {
    document.getElementById("driveModal").classList.remove("hidden");
  });
  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById(btn.dataset.close).classList.add("hidden");
    });
  });
}

async function loadHealth() {
  try {
    const data = await apiFetch("/health");
    const badge = document.getElementById("healthBadge");
    badge.className = "pill pill-ok";
    badge.textContent = `${data.counts.students} Students • ${data.counts.drives} Drives • ${data.counts.applications} Apps`;
  } catch (err) {
    const badge = document.getElementById("healthBadge");
    badge.className = "pill pill-danger";
    badge.textContent = "API Offline";
  }
}

async function loadMasterLists() {
  const [students, drives] = await Promise.all([
    apiFetch("/api/students"),
    apiFetch("/api/drives"),
  ]);
  state.students = students;
  state.drives = drives;

  const driveOptions = ['<option value="">All Placement Drives</option>'].concat(
    drives.map(
      (d) =>
        `<option value="${escapeHtml(d.drive_id)}">${escapeHtml(d.company_name)} — ${escapeHtml(
          d.role_title
        )}</option>`
    )
  );
  const funnelDriveSelect = document.getElementById("funnelDriveSelect");
  const prevFunnelDrive = funnelDriveSelect.value;
  funnelDriveSelect.innerHTML = driveOptions.join("");
  funnelDriveSelect.value = prevFunnelDrive;

  const appFilterDrive = document.getElementById("appFilterDrive");
  const prevAppDrive = appFilterDrive.value;
  appFilterDrive.innerHTML = driveOptions.join("");
  appFilterDrive.value = prevAppDrive;

  const studentSelect = document.getElementById("trackerStudentSelect");
  if (!state.selectedStudentId && students.length > 0) {
    state.selectedStudentId = students[0].student_id;
  }
  studentSelect.innerHTML = students
    .map(
      (s) =>
        `<option value="${escapeHtml(s.student_id)}">${escapeHtml(s.full_name)} (${escapeHtml(
          s.branch
        )} • ${s.cgpa.toFixed(2)} CGPA)</option>`
    )
    .join("");
  if (state.selectedStudentId) {
    studentSelect.value = state.selectedStudentId;
  }
}

async function loadFunnelAndKpis() {
  const driveId = document.getElementById("funnelDriveSelect").value;
  const branch = document.getElementById("funnelBranchSelect").value;
  const params = new URLSearchParams();
  if (driveId) params.set("drive_id", driveId);
  if (branch) params.set("branch", branch);

  const bottleneckParams = new URLSearchParams();
  if (driveId) bottleneckParams.set("drive_id", driveId);

  const [funnel, bottlenecks, alerts] = await Promise.all([
    apiFetch(`/api/analytics/funnel?${params.toString()}`),
    apiFetch(`/api/analytics/bottlenecks?${bottleneckParams.toString()}`),
    apiFetch("/api/alerts"),
  ]);

  const byStage = Object.fromEntries(funnel.stages.map((s) => [s.stage, s]));
  const eligible = byStage.Eligible?.count ?? 0;
  const registered = byStage.Registered?.count ?? 0;
  const offered = byStage.Offered?.count ?? 0;

  document.getElementById("kpiEligible").textContent = eligible;
  document.getElementById("kpiRegistered").textContent = registered;
  document.getElementById("kpiRegRate").textContent = `${
    byStage.Registered?.prev_stage_conv_pct ?? 0
  }% of eligible`;
  document.getElementById("kpiOffered").textContent = offered;
  document.getElementById("kpiOfferConv").textContent = `${funnel.registered_to_offer_pct}% of registered`;
  document.getElementById("kpiBottleneck").textContent =
    bottlenecks.primary_bottleneck_stage || "None";
  document.getElementById("kpiAvgWait").textContent = `${bottlenecks.overall_avg_wait_days}d avg active wait`;
  document.getElementById("kpiBreaches").textContent = bottlenecks.total_sla_breaches;
  document.getElementById("kpiAlertsCount").textContent = `${alerts.length} active alerts`;

  const consBadge = document.getElementById("conservationBadge");
  consBadge.className = funnel.conservation_verified ? "pill pill-ok" : "pill pill-danger";
  consBadge.textContent = funnel.conservation_verified
    ? "Funnel Math Conserved"
    : "Conservation Mismatch";

  const maxCount = Math.max(eligible, 1);
  const barsHtml = funnel.stages
    .map((s) => {
      const widthPct = Math.max((s.count / maxCount) * 100, s.count > 0 ? 4 : 0);
      return `
        <div class="funnel-row">
          <div class="funnel-row-head">
            <span>${escapeHtml(s.stage)}</span>
            <span>${s.count} candidates (${s.from_eligible_pct}% of eligible)</span>
          </div>
          <div class="funnel-track">
            <div class="funnel-fill" style="width: ${widthPct.toFixed(1)}%"></div>
          </div>
          <div class="funnel-meta">
            <span>Step conversion: <strong>${s.prev_stage_conv_pct}%</strong></span>
            <span>Drop-off / waiting before next stage: ${s.drop_off_to_next}</span>
          </div>
        </div>
      `;
    })
    .join("");
  document.getElementById("funnelBars").innerHTML = barsHtml;
}

async function loadAlerts() {
  const severity = document.getElementById("alertSeveritySelect").value;
  const params = new URLSearchParams();
  if (severity) params.set("severity", severity);
  const alerts = await apiFetch(`/api/alerts?${params.toString()}`);

  const container = document.getElementById("alertFeed");
  if (alerts.length === 0) {
    container.innerHTML = `<p class="muted">No active SLA or deadline alerts matching current filter.</p>`;
    return;
  }

  container.innerHTML = alerts
    .map((a) => {
      const badgeClass =
        a.severity === "CRITICAL"
          ? "pill-danger"
          : a.severity === "HIGH"
          ? "pill-warn"
          : "pill-info";
      return `
        <article class="alert-card ${escapeHtml(a.severity)}">
          <div class="alert-top">
            <span class="alert-title">${escapeHtml(a.title)}</span>
            <span class="pill ${badgeClass}">${escapeHtml(a.severity)}</span>
          </div>
          <p class="alert-msg">${escapeHtml(a.message)}</p>
          <p class="alert-action">Action: ${escapeHtml(a.recommended_action)}</p>
        </article>
      `;
    })
    .join("");
}

async function loadStudentTracker() {
  const studentId = document.getElementById("trackerStudentSelect").value;
  state.selectedStudentId = studentId;
  if (!studentId) return;

  const student = state.students.find((s) => s.student_id === studentId);
  const strip = document.getElementById("studentProfileStrip");
  if (student) {
    const statusPill =
      student.placement_status === "PLACED"
        ? "pill-ok"
        : student.placement_status === "OPTED_OUT"
        ? "pill-neutral"
        : "pill-info";
    strip.innerHTML = `
      <span><strong>ID:</strong> ${escapeHtml(student.student_id)}</span>
      <span><strong>Branch:</strong> ${escapeHtml(student.branch)}</span>
      <span><strong>CGPA:</strong> ${student.cgpa.toFixed(2)}</span>
      <span><strong>Active Backlogs:</strong> ${student.active_backlogs}</span>
      <span><strong>10th / 12th:</strong> ${student.tenth_pct}% / ${student.twelfth_pct}%</span>
      <span><strong>Status:</strong> <span class="pill ${statusPill}">${escapeHtml(
        student.placement_status
      )}</span></span>
      <span><strong>Skills:</strong> ${escapeHtml(student.skills || "N/A")}</span>
    `;
  }

  const drives = await apiFetch(`/api/students/${encodeURIComponent(studentId)}/eligible-drives`);
  const filterMode = document.getElementById("trackerEligibilityFilter").value;
  const filtered = drives.filter((d) => {
    if (filterMode === "ELIGIBLE") return d.is_eligible;
    if (filterMode === "INELIGIBLE") return !d.is_eligible;
    return true;
  });

  const tbody = document.getElementById("eligibleDrivesBody");
  tbody.innerHTML = filtered
    .map((d) => {
      const deadlineText =
        d.hours_to_deadline >= 0
          ? `${d.hours_to_deadline.toFixed(1)}h left`
          : `Closed ${Math.abs(d.hours_to_deadline).toFixed(1)}h ago`;
      const deadlineClass =
        d.hours_to_deadline >= 0 && d.hours_to_deadline <= 48 ? "pill-warn" : "pill-neutral";

      const eligBadge = d.is_eligible
        ? `<span class="pill pill-ok">Eligible</span>`
        : `<span class="pill pill-danger">Ineligible</span>`;
      const reasonsHtml = d.failure_reasons.length
        ? `<ul class="reason-list">${d.failure_reasons
            .map((r) => `<li>${escapeHtml(r)}</li>`)
            .join("")}</ul>`
        : "";

      let actionHtml = "";
      if (d.already_applied) {
        actionHtml = `<span class="pill pill-info">${escapeHtml(d.current_stage)} (${escapeHtml(
          d.outcome
        )})</span>`;
      } else if (d.can_register_now) {
        actionHtml = `<button class="btn btn-primary btn-sm" data-register-drive="${escapeHtml(
          d.drive_id
        )}" type="button">Register Now</button>`;
      } else {
        actionHtml = `<span class="muted">${
          d.is_eligible ? escapeHtml(d.drive_status) : "Blocked"
        }</span>`;
      }

      return `
        <tr>
          <td><strong>${escapeHtml(d.company_name)}</strong><br><span class="muted">${escapeHtml(
        d.role_title
      )}</span></td>
          <td>${escapeHtml(d.tier)}<br><strong>${d.ctc_lpa.toFixed(1)} LPA</strong></td>
          <td>CGPA &ge; ${d.min_cgpa} | Max BL: ${d.max_backlogs}<br><span class="muted">${escapeHtml(
        d.allowed_branches.join(", ")
      )}</span></td>
          <td><span class="pill ${deadlineClass}">${deadlineText}</span><br><span class="muted">${escapeHtml(
        d.drive_status
      )}</span></td>
          <td>${eligBadge}${reasonsHtml}</td>
          <td>${actionHtml}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-register-drive]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/applications", {
          method: "POST",
          body: JSON.stringify({
            student_id: studentId,
            drive_id: btn.dataset.registerDrive,
          }),
        });
        showToast("Student registered for drive successfully.");
        await refreshDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

async function loadApplicationsTable() {
  const driveId = document.getElementById("appFilterDrive").value;
  const stage = document.getElementById("appFilterStage").value;
  const params = new URLSearchParams();
  if (driveId) params.set("drive_id", driveId);
  if (stage) params.set("stage", stage);

  const apps = await apiFetch(`/api/applications?${params.toString()}`);
  const tbody = document.getElementById("applicationsBody");

  if (apps.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No applications found for selected filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = apps
    .map((a) => {
      const nextStage = NEXT_STAGE_MAP[a.current_stage];
      const slaClass = a.is_sla_breached ? "pill-danger" : "pill-neutral";
      let buttons = `<span class="muted">Terminal (${escapeHtml(a.outcome)})</span>`;
      if (a.outcome === "ACTIVE" && nextStage) {
        buttons = `
          <div class="action-group">
            <button class="btn btn-primary btn-sm" data-app-id="${escapeHtml(
              a.application_id
            )}" data-next-stage="${nextStage}" type="button">Advance &rarr; ${nextStage}</button>
            <button class="btn btn-danger-outline btn-sm" data-app-id="${escapeHtml(
              a.application_id
            )}" data-next-stage="REJECTED" type="button">Reject</button>
          </div>
        `;
      }

      return `
        <tr>
          <td><code>${escapeHtml(a.application_id)}</code></td>
          <td><strong>${escapeHtml(a.student_name)}</strong><br><span class="muted">${escapeHtml(
        a.branch
      )} &bull; ${a.cgpa.toFixed(2)}</span></td>
          <td><strong>${escapeHtml(a.company_name)}</strong><br><span class="muted">${escapeHtml(
        a.role_title
      )}</span></td>
          <td><span class="pill pill-info">${escapeHtml(a.current_stage)}</span></td>
          <td>${escapeHtml(a.highest_stage_reached)}</td>
          <td><span class="pill ${slaClass}">${a.days_in_current_stage.toFixed(
        1
      )}d / ${a.stage_sla_days}d</span></td>
          <td>${buttons}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-app-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(
          `/api/applications/${encodeURIComponent(btn.dataset.appId)}/stage`,
          {
            method: "PATCH",
            body: JSON.stringify({ to_stage: btn.dataset.nextStage }),
          }
        );
        showToast(`Application moved to ${btn.dataset.nextStage}.`);
        await refreshDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

async function loadBottlenecksAndDepartments() {
  const [bottlenecks, depts] = await Promise.all([
    apiFetch("/api/analytics/bottlenecks"),
    apiFetch("/api/analytics/departments"),
  ]);

  const maxAvg = Math.max(...bottlenecks.by_stage.map((s) => s.avg_wait_days), 1);
  document.getElementById("stageLatencyBars").innerHTML = bottlenecks.by_stage
    .map((s) => {
      const width = Math.max((s.avg_wait_days / maxAvg) * 100, s.avg_wait_days > 0 ? 5 : 0);
      return `
        <div class="latency-row">
          <strong>${escapeHtml(s.stage)}${s.is_bottleneck ? " *" : ""}</strong>
          <div class="latency-track">
            <div class="latency-fill ${s.is_bottleneck ? "bottleneck" : ""}" style="width:${width.toFixed(
        1
      )}%"></div>
          </div>
          <span>${s.avg_wait_days.toFixed(1)}d avg</span>
        </div>
      `;
    })
    .join("");

  document.getElementById("stageBottleneckBody").innerHTML = bottlenecks.by_stage
    .map(
      (s) => `
      <tr>
        <td><strong>${escapeHtml(s.stage)}</strong> ${
        s.is_bottleneck ? '<span class="pill pill-danger">Bottleneck</span>' : ""
      }</td>
        <td>${s.active_count}</td>
        <td>${s.completed_count}</td>
        <td>${s.avg_wait_days.toFixed(1)}</td>
        <td>${s.median_wait_days.toFixed(1)}</td>
        <td>${s.p90_wait_days.toFixed(1)}</td>
        <td>${s.max_wait_days.toFixed(1)}</td>
        <td>${s.sla_breach_count} (${s.sla_breach_pct}%)</td>
      </tr>
    `
    )
    .join("");

  document.getElementById("driveBottleneckBody").innerHTML = bottlenecks.by_drive
    .map(
      (d) => `
      <tr>
        <td><strong>${escapeHtml(d.company_name)}</strong><br><span class="muted">${escapeHtml(
        d.drive_id
      )}</span></td>
        <td>${d.stage_sla_days}d</td>
        <td>${d.active_applications}</td>
        <td><span class="pill ${d.sla_breach_count > 0 ? "pill-danger" : "pill-ok"}">${
        d.sla_breach_count
      }</span></td>
        <td>${d.avg_active_wait_days.toFixed(1)}d</td>
        <td>${d.max_active_wait_days.toFixed(1)}d</td>
        <td>${escapeHtml(d.worst_stage || "--")}</td>
      </tr>
    `
    )
    .join("");

  document.getElementById("departmentBody").innerHTML = depts
    .map(
      (m) => `
      <tr>
        <td><strong>${escapeHtml(m.branch)}</strong></td>
        <td>${m.total_students}</td>
        <td>${m.placed_students}</td>
        <td>${m.eligible_opportunities}</td>
        <td>${m.registered_count}</td>
        <td>${m.oa_count}</td>
        <td>${m.technical_count}</td>
        <td>${m.hr_count}</td>
        <td>${m.offered_count}</td>
        <td>${m.registration_rate_pct}%</td>
        <td>${m.offer_conversion_pct}%</td>
        <td><strong>${m.placement_rate_pct}%</strong></td>
        <td>${m.avg_offered_ctc_lpa > 0 ? `${m.avg_offered_ctc_lpa.toFixed(1)} LPA` : "--"}</td>
      </tr>
    `
    )
    .join("");
}

function setupForms() {
  document.getElementById("studentForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const payload = {
      student_id: form.student_id.value.trim(),
      full_name: form.full_name.value.trim(),
      branch: form.branch.value,
      graduation_year: Number(form.graduation_year.value),
      cgpa: Number(form.cgpa.value),
      active_backlogs: Number(form.active_backlogs.value),
      tenth_pct: Number(form.tenth_pct.value),
      twelfth_pct: Number(form.twelfth_pct.value),
      skills: form.skills.value.trim(),
      placement_status: "UNPLACED",
    };
    try {
      const created = await apiFetch("/api/students", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.selectedStudentId = created.student_id;
      document.getElementById("studentModal").classList.add("hidden");
      form.reset();
      showToast(`Student ${created.student_id} created.`);
      await refreshDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("driveForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const deadlineHours = Number(form.deadline_hours.value);
    const deadlineIso = new Date(Date.now() + deadlineHours * 3600 * 1000).toISOString();
    const branches = form.allowed_branches.value
      .split(",")
      .map((b) => b.trim().toUpperCase())
      .filter(Boolean);

    const payload = {
      drive_id: form.drive_id.value.trim(),
      company_name: form.company_name.value.trim(),
      role_title: form.role_title.value.trim(),
      tier: form.tier.value,
      ctc_lpa: Number(form.ctc_lpa.value),
      min_cgpa: Number(form.min_cgpa.value),
      max_backlogs: Number(form.max_backlogs.value),
      allowed_branches: branches,
      min_tenth_pct: Number(form.min_tenth_pct.value),
      min_twelfth_pct: Number(form.min_twelfth_pct.value),
      allow_already_placed: form.allow_already_placed.checked,
      registration_deadline: deadlineIso,
      drive_status: "OPEN",
      stage_sla_days: Number(form.stage_sla_days.value),
    };
    try {
      const created = await apiFetch("/api/drives", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      document.getElementById("driveModal").classList.add("hidden");
      form.reset();
      showToast(`Drive ${created.drive_id} created.`);
      await refreshDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  });
}

async function refreshDashboard() {
  await loadHealth();
  await loadMasterLists();
  await Promise.all([
    loadFunnelAndKpis(),
    loadAlerts(),
    loadStudentTracker(),
    loadApplicationsTable(),
    loadBottlenecksAndDepartments(),
  ]);
}

function setupEventListeners() {
  document.getElementById("funnelDriveSelect").addEventListener("change", loadFunnelAndKpis);
  document.getElementById("funnelBranchSelect").addEventListener("change", loadFunnelAndKpis);
  document.getElementById("alertSeveritySelect").addEventListener("change", loadAlerts);
  document.getElementById("trackerStudentSelect").addEventListener("change", loadStudentTracker);
  document.getElementById("trackerEligibilityFilter").addEventListener("change", loadStudentTracker);
  document.getElementById("appFilterDrive").addEventListener("change", loadApplicationsTable);
  document.getElementById("appFilterStage").addEventListener("change", loadApplicationsTable);
  document.getElementById("btnRefreshAll").addEventListener("click", refreshDashboard);
}

window.addEventListener("DOMContentLoaded", async () => {
  setupTabs();
  setupModals();
  setupForms();
  setupEventListeners();
  try {
    await refreshDashboard();
  } catch (err) {
    showToast(`Failed to initialize dashboard: ${err.message}`, true);
  }
});
