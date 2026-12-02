// GET /api/status — daftar workflow runs + releases terbaru dari repo clipper.
// Diproxy lewat Functions supaya memakai PAT server-side (limit API lebih besar
// daripada panggilan anonim dari browser). PAT tidak pernah dikirim ke browser.

const OWNER = "dens4t";
const REPO = "clipper";
const WORKFLOW = "clip.yml";

function gh(env, path) {
  return fetch("https://api.github.com" + path, {
    headers: {
      Accept: "application/vnd.github+json",
      ...(env.GITHUB_TOKEN ? { Authorization: "Bearer " + env.GITHUB_TOKEN } : {}),
      "User-Agent": "clipper-dashboard",
      "X-GitHub-Api-Version": "2022-11-28",
    },
  });
}

export async function onRequestGet({ env }) {
  const out = { runs: [], releases: [] };
  try {
    const r = await gh(env, `/repos/${OWNER}/${REPO}/actions/workflows/${WORKFLOW}/runs?per_page=5`);
    if (r.ok) {
      out.runs = ((await r.json()).workflow_runs || []).map((x) => ({
        id: x.id,
        number: x.run_number,
        status: x.status,
        conclusion: x.conclusion,
        title: x.display_title,
        html_url: x.html_url,
        started_at: x.run_started_at,
        updated_at: x.updated_at,
      }));
    }
  } catch { /* biarkan runs kosong */ }
  try {
    const r = await gh(env, `/repos/${OWNER}/${REPO}/releases?per_page=5`);
    if (r.ok) {
      out.releases = (await r.json()).map((x) => ({
        tag: x.tag_name,
        name: x.name,
        body: x.body,
        html_url: x.html_url,
        published_at: x.published_at,
        assets: (x.assets || []).map((a) => ({
          name: a.name,
          size: a.size,
          browser_download_url: a.browser_download_url,
        })),
      }));
    }
  } catch { /* biarkan releases kosong */ }
  return Response.json(out, { headers: { "Cache-Control": "no-store" } });
}
