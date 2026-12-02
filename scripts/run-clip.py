"""Clipper — job runner (dijalankan GitHub Actions, workflow clip.yml).

Alur penuh, berdasarkan pipeline Klipku Linux yang sudah terbukti jalan:
  1. download video YouTube via backend/fetch.py (klien android, max 360p)
  2. transkrip offline faster-whisper "small", PER CHUNK 10 menit dengan
     checkpoint per chunk (transkrip penuh tanpa checkpoint pernah hilang
     saat runtime restart — jangan ulangi kesalahan itu)
  3. pilih N momen heuristik dari transkrip (kepadatan kata/detik)
  4. render face916 720x1280 + caption via pipeline Klipku,
     face_tracking=1 (WAJIB: crop tengah statis memotong dua orang
     jadi setengah-setengah di podcast two-shot)

Env yang dibutuhkan:
  KLIPKU_ENGINE  -> folder engine klipku-linux (venv, ffmpeg, model YuNet)
  KLIPKU_DATA    -> folder data (db + model whisper)
  KLIPKU_OUTPUT  -> folder hasil render
Argumen: --url <url youtube> [--clips N] [--work DIR]
Keluar: mencetak baris "CLIP_OK <path>" per klip yang berhasil.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

CHUNK = 600.0


def ffprobe_json(ffprobe, src):
    p = subprocess.run(
        [str(ffprobe), "-v", "error", "-show_format", "-show_streams",
         "-of", "json", str(src)],
        capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--clips", type=int, default=3)
    ap.add_argument("--work", default="work")
    args = ap.parse_args()

    engine = Path(__import__("os").environ["KLIPKU_ENGINE"])
    sys.path.insert(0, str(engine / "backend"))
    import db
    import detect
    import fetch
    import pipeline
    import whisper_local
    from config import FFPROBE
    from proc import Job

    job = Job()
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    outdir = Path(__import__("os").environ.get("KLIPKU_OUTPUT", work / "out"))
    outdir.mkdir(parents=True, exist_ok=True)

    # 1. Download ------------------------------------------------------------
    print("== download ==", flush=True)
    dl = fetch.download(args.url, work, "720p", job,
                        lambda *a, **k: print("  fetch:", k.get("detail", ""), flush=True))
    src = Path(dl["path"])
    print(f"Sumber: {src} ({src.stat().st_size / 1e6:.1f} MB) — {dl['title']}", flush=True)
    meta = ffprobe_json(FFPROBE, src)
    fmt = meta["format"]
    duration = float(fmt["duration"])
    vstream = next(s for s in meta["streams"] if s["codec_type"] == "video")
    width, height = int(vstream["width"]), int(vstream["height"])
    fps = eval(vstream.get("r_frame_rate", "30/1"))
    print(f"Video: {width}x{height}, {duration:.0f} dtk, {fps:.1f} fps", flush=True)

    # 2. Transkrip per chunk 10 menit + checkpoint ---------------------------
    print("== transkrip offline (per chunk 10 menit) ==", flush=True)
    model = whisper_local._get_model("small")
    n_chunks = int((duration + CHUNK - 1) // CHUNK)
    all_words, all_segments, language = [], [], "id"
    for i in range(n_chunks):
        start = i * CHUNK
        dur = min(CHUNK, duration - start)
        chunk_json = work / f"transcript-chunk-{i}.json"
        if chunk_json.exists():
            d = json.loads(chunk_json.read_text())
            print(f"Chunk {i} sudah ada di checkpoint, lewati.", flush=True)
        else:
            mp3 = work / f"audio_{i:02d}.mp3"
            job.run([str(whisper_local.FFMPEG), "-hide_banner", "-y",
                     "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
                     "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                     "-c:a", "libmp3lame", "-b:a", "32k", str(mp3)])
            audio = whisper_local.load_audio(mp3, job)
            t0 = time.time()
            segs, info = model.transcribe(
                audio, language=None, word_timestamps=True,
                vad_filter=True, beam_size=3, condition_on_previous_text=False)
            words, segments = [], []
            for sg in segs:
                job.check()
                txt = (sg.text or "").strip()
                if txt:
                    segments.append({"s": round(sg.start + start, 3),
                                     "e": round(sg.end + start, 3), "text": txt})
                for w in sg.words or []:
                    t = (w.word or "").strip()
                    if t:
                        words.append({"t": t, "s": round(w.start + start, 3),
                                      "e": round(w.end + start, 3)})
            language = info.language or language
            d = {"engine": "faster-whisper:small", "words": words,
                 "segments": segments, "language": language}
            chunk_json.write_text(json.dumps(d, ensure_ascii=False))
            print(f"Chunk {i} selesai: {len(words)} kata, {len(segments)} segmen, "
                  f"{time.time() - t0:.0f} dtk untuk {dur:.0f} dtk audio", flush=True)
        all_words += d["words"]
        all_segments += d["segments"]
        language = d.get("language") or language
    all_words.sort(key=lambda w: w["s"])
    all_segments.sort(key=lambda s: s["s"])
    tr = {"engine": "faster-whisper:small", "words": all_words,
          "segments": all_segments, "language": language}
    (work / "transcript.json").write_text(json.dumps(tr, ensure_ascii=False))
    print(f"Transkrip total: {len(all_words)} kata, {len(all_segments)} segmen, "
          f"bahasa={language}", flush=True)
    if not all_words:
        raise RuntimeError("Transkrip kosong: tidak ada ucapan yang terdeteksi.")

    # 3. Pilih momen heuristik ----------------------------------------------
    print("== pilih momen ==", flush=True)
    units = detect.build_units(all_words)
    cands = []
    for a in range(len(units)):
        b, nwords = a, 0
        while b < len(units) and units[b]["e"] - units[a]["s"] <= 60:
            nwords += len(units[b]["text"].split())
            b += 1
        b -= 1
        dur = units[b]["e"] - units[a]["s"]
        if dur < 30 or b <= a:
            continue
        text = " ".join(u["text"] for u in units[a:b + 1])
        bonus = 1.15 if ("?" in text or "!" in text) else 1.0
        cands.append({"s": units[a]["s"], "e": units[b]["e"],
                      "score": round(nwords / dur * bonus, 2), "text": text})
    cands.sort(key=lambda c: c["score"], reverse=True)
    picked = []
    for c in cands:
        if all(c["e"] <= o["s"] - 120 or c["s"] >= o["e"] + 120 for o in picked):
            picked.append(c)
        if len(picked) >= args.clips:
            break
    picked.sort(key=lambda c: c["s"])
    if not picked:
        raise RuntimeError("Tidak ada momen 30-60 detik yang layak jadi klip.")
    for i, c in enumerate(picked, 1):
        print(f"Klip {i}: {c['s']:.0f}-{c['e']:.0f} ({c['e'] - c['s']:.0f} dtk) "
              f"skor {c['score']} | {c['text'][:100]}", flush=True)

    # 4. Render via pipeline Klipku (face tracking ON) ----------------------
    print("== render ==", flush=True)
    db.init()
    sid = db.new_id()
    db.exec_(
        "INSERT INTO sessions(id, source_type, source_url, source_path, title, duration_s, width, height, fps,"
        " language, provider, model, transcribe_mode, clip_count, clip_duration, stage, output_dir, opts, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, "url", args.url, str(src), dl["title"], duration, width, height, float(fps),
         language, "groq", "openai/gpt-oss-120b", "offline", len(picked), "30-60",
         "render", str(outdir), json.dumps({"format": "face916", "resolution": "720p"}),
         db.now(), db.now()))
    db.exec_("INSERT INTO transcripts(session_id, engine, words, segments, created_at) VALUES(?,?,?,?,?)",
             (sid, tr["engine"], json.dumps(all_words), json.dumps(all_segments), db.now()))
    for rank, c in enumerate(picked, 1):
        title = c["text"][:60].strip()
        db.exec_(
            "INSERT INTO clips(id, session_id, rank, start_s, end_s, score_total, score_hook, score_flow, score_value,"
            " heat_score, reason, hook_title, format, face_tracking, subtitle_on, title_overlay, hook_clip_on,"
            " peak_s, segments, caption_style_id, gaming_split, resolution, status, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (db.new_id(), sid, rank, round(c["s"], 3), round(c["e"], 3), 80, 80, 80, 80, 0,
             "Momen dipilih heuristik dari transkrip offline (tanpa LLM Groq)", title,
             "face916", 1, 1, 1, 0, round(c["s"] + 5, 3), "[]", None, 0.40, "720p",
             "pending", db.now(), db.now()))

    pipeline.start_worker()
    pipeline.render_again(sid)
    ok = []
    for _ in range(120):  # maks 60 menit render
        time.sleep(30)
        rows = db.all_("SELECT rank, status, output_path, error FROM clips WHERE session_id=? ORDER BY rank", (sid,))
        print([(r["rank"], r["status"]) for r in rows], flush=True)
        if all(r["status"] in ("done", "failed") for r in rows):
            break
    rows = db.all_("SELECT rank, status, output_path, error FROM clips WHERE session_id=? ORDER BY rank", (sid,))
    for r in rows:
        print(r["rank"], r["status"], r["output_path"], (r["error"] or "")[:200], flush=True)
        if r["status"] == "done" and r["output_path"] and Path(r["output_path"]).exists():
            ok.append(r["output_path"])
    if not ok:
        raise RuntimeError("Semua klip gagal di-render.")
    print(f"SELESAI: {len(ok)}/{len(rows)} klip", flush=True)
    for p in ok:
        print(f"CLIP_OK {p}", flush=True)


if __name__ == "__main__":
    main()
