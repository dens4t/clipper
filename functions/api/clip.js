// POST /api/clip — terima URL YouTube, tolak kalau ada job berjalan,
// lalu repository_dispatch ke repo clipper (workflow clip.yml).
// PAT GitHub tersimpan sebagai secret Cloudflare Pages (GITHUB_TOKEN),
// tidak pernah dikirim ke browser.

const OWNER = "dens4t";
const REPO = "clipper";
const WORKFLOW = "clip.yml";
const YT_RE = /^(https?:\/\/)?(www\.|m\.)?(youtube\.com\/(watch|shorts|live)|youtu\.be\/)/i;

function gh(env, path, init) {
  return fetch("https://api.github.com" + path, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: "Bearer " + env.GITHUB_TOKEN,
      "User-Agent": "clipper-dashboard",
      "X-GitHub-Api-Version": "2022-11-28",
      ...(init && init.headers ? init.headers : {}),
    },
  });
}

export async function onRequestPost({ request, env }) {
  if (!env.GITHUB_TOKEN) {
    return Response.json({ error: "Server belum dikonfigurasi (secret GITHUB_TOKEN hilang)." }, { status: 500 });
  }
  let body;
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: "Body JSON tidak valid." }, { status: 400 });
  }
  const url = String(body.url || "").trim();
  const clips = Math.min(5, Math.max(1, parseInt(body.clips, 10) || 3));
  if (!YT_RE.test(url)) {
    return Response.json({ error: "URL tidak valid. Pakai URL YouTube (youtube.com atau youtu.be)." }, { status: 400 });
  }

  // Satu job dalam satu waktu: cek run clip.yml yang masih aktif.
  const runsRes = await gh(env, `/repos/${OWNER}/${REPO}/actions/workflows/${WORKFLOW}/runs?per_page=5`);
  if (runsRes.ok) {
    const runs = (await runsRes.json()).workflow_runs || [];
    const busy = runs.find((r) => ["queued", "in_progress", "waiting", "requested"].includes(r.status));
    if (busy) {
      return Response.json({ error: "busy", run_id: busy.id, run_number: busy.run_number }, { status: 409 });
    }
  }

  const disp = await gh(env, `/repos/${OWNER}/${REPO}/dispatches`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event_type: "clip", client_payload: { url, clips } }),
  });
  if (disp.status !== 204) {
    const text = await disp.text().catch(() => "");
    return Response.json({ error: "Dispatch GitHub gagal (HTTP " + disp.status + "). " + text.slice(0, 200) }, { status: 502 });
  }
  return Response.json({ ok: true, event: "clip", url, clips }, { status: 202 });
}
