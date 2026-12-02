// Clipper — frontend: kirim job ke /api/clip, pantau /api/status (runs + releases GitHub).
const $ = (id) => document.getElementById(id);
const form = $("clip-form");
const msg = $("form-msg");
const btn = $("submit-btn");

function showMsg(text, kind) {
  msg.hidden = false;
  msg.textContent = text;
  msg.className = "msg" + (kind ? " " + kind : "");
}

function fmtTime(iso) {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

function pill(status, conclusion) {
  const label = status === "completed" ? (conclusion || "completed") : status;
  return `<span class="pill ${status}">${label}</span>`;
}

function renderRuns(runs) {
  const box = $("runs");
  if (!runs || !runs.length) {
    box.innerHTML = '<p class="muted">Belum ada job. Jadilah yang pertama!</p>';
    return;
  }
  box.innerHTML = runs.map((r) => `
    <div class="run">
      <div class="run-head"><b>Job #${r.number} — ${escapeHtml(r.title || "clip")}</b>${pill(r.status, r.conclusion)}</div>
      <div class="muted">Mulai: ${fmtTime(r.started_at)} · Update: ${fmtTime(r.updated_at)}</div>
      <a href="${r.html_url}" target="_blank" rel="noopener">Lihat log di GitHub →</a>
    </div>`).join("");
}

function renderReleases(releases) {
  const box = $("releases");
  if (!releases || !releases.length) {
    box.innerHTML = '<p class="muted">Belum ada klip selesai.</p>';
    return;
  }
  box.innerHTML = releases.map((rel) => {
    const clips = (rel.assets || []).filter((a) => a.name.endsWith(".mp4"));
    const body = (rel.body || "").replace(/\n/g, "<br>");
    return `
    <div class="release">
      <div class="rel-head"><b>${escapeHtml(rel.name || rel.tag)}</b><span class="muted">${fmtTime(rel.published_at)}</span></div>
      <div class="muted">${body}</div>
      <div class="clips">${clips.map((a) => `
        <div class="clip-box">
          <video controls preload="metadata" src="${a.browser_download_url}"></video>
          <div class="clip-name">${escapeHtml(a.name)}</div>
          <a class="dl" href="${a.browser_download_url}">⬇️ Download (${(a.size / 1048576).toFixed(1)} MB)</a>
        </div>`).join("") || '<p class="muted">Tidak ada file mp4 di rilisan ini.</p>'}
      </div>
      <p style="margin:10px 0 0"><a href="${rel.html_url}" target="_blank" rel="noopener">Buka rilisan di GitHub →</a></p>
    </div>`;
  }).join("");
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function refreshStatus() {
  const line = $("status-line");
  try {
    const res = await fetch("/api/status");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    const active = (data.runs || []).find((r) => ["queued", "in_progress", "waiting", "requested"].includes(r.status));
    line.textContent = active
      ? "⏳ Ada job sedang berjalan (Job #" + active.number + ", mulai " + fmtTime(active.started_at) + "). Klip baru butuh 20–40 menit."
      : "✅ Tidak ada job berjalan. Silakan bikin klip!";
    renderRuns(data.runs);
    renderReleases(data.releases);
  } catch (e) {
    line.textContent = "⚠️ Status gagal dimuat (" + e.message + "). Coba refresh halaman.";
  }
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const url = $("url").value.trim();
  const clips = parseInt($("clips").value, 10);
  if (!/^(https?:\/\/)?(www\.|m\.)?(youtube\.com\/(watch|shorts|live)|youtu\.be\/)/i.test(url)) {
    showMsg("URL tidak valid. Tempel URL YouTube (youtube.com atau youtu.be).", "err");
    return;
  }
  btn.disabled = true;
  btn.textContent = "⏳ MENGIRIM…";
  showMsg("Mengirim job ke GitHub Actions…");
  try {
    const res = await fetch("/api/clip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, clips }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 202) {
      showMsg("✅ Job diterima! Klip sedang dibuat di GitHub Actions — pantau di Status Job di bawah. Perkiraan 20–40 menit untuk video ~1 jam.", "ok");
      form.reset();
      $("clips").value = "3";
    } else if (res.status === 409) {
      showMsg("⏳ Masih ada job yang berjalan. Tunggu sampai selesai, baru kirim lagi.", "err");
    } else {
      showMsg("Gagal mengirim job: " + (data.error || "HTTP " + res.status), "err");
    }
  } catch (e) {
    showMsg("Gagal mengirim job: " + e.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "✂️ BIKIN KLIP";
    refreshStatus();
  }
});

$("refresh-btn").addEventListener("click", refreshStatus);
refreshStatus();
setInterval(refreshStatus, 60000);
