# ✂️ Clipper

Dashboard web untuk bikin klip vertikal dari video YouTube — tempel URL, dapatkan klip 9:16 dengan caption. Ditenagai [Klipku Linux](https://github.com/dens4t/klipku-linux).

**Live:** https://clipper.dst.my.id

## Cara kerja

1. **Dashboard** (Cloudflare Pages, `index.html` + `functions/api/`) menerima URL YouTube.
2. `POST /api/clip` mengecek apakah ada job berjalan, lalu `repository_dispatch` ke repo ini.
3. **GitHub Actions** (`clip.yml`) menjalankan pipeline Klipku Linux:
   - download video (yt-dlp, klien Android YouTube),
   - transkrip offline faster-whisper "small" per chunk 10 menit (dengan checkpoint),
   - pilih momen terbaik secara heuristik dari transkrip,
   - render 9:16 720×1280 + caption, **face tracking ON**.
4. Hasilnya diterbitkan sebagai **GitHub Release** per job (`clip-YYYYMMDD-HHMMSS`) berisi file mp4 — dashboard menampilkannya dengan preview + tombol download.

## Batasan (jujur)

- **Asinkron:** klip tidak instan — video ~1 jam butuh sekitar 20–40 menit di Actions.
- **Sumber maks. 360p** (YouTube hanya memberi segitu tanpa login, via klien Android).
- Momen dipilih **heuristik** dari transkrip, bukan AI LLM (tanpa Groq key).
- **Satu job** dalam satu waktu.
- Repo publik: daftar job & rilisan bisa dilihat siapa pun (tapi trigger lewat Functions tidak mengekspos token).

## Struktur

```
index.html  styles.css  app.js   # frontend neobrutalism
functions/api/clip.js             # POST: validasi + dispatch (butuh secret GITHUB_TOKEN)
functions/api/status.js           # GET: runs + releases terbaru
scripts/run-clip.py               # job runner (dipakai workflow clip.yml)
.github/workflows/clip.yml        # workflow job klip
```

## Deploy sendiri

- Cloudflare Pages: `wrangler pages deploy . --project-name clipper`
- Secret wajib: `GITHUB_TOKEN` (PAT dengan scope `repo` + `workflow`) — `wrangler pages secret put GITHUB_TOKEN`
- Custom domain: `clipper.dst.my.id` (Pages → Custom domains)
