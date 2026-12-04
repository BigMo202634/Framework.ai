# FRAMEWORK AI

An AI video editor for people who don't edit: upload raw footage, pick a style, get a professionally edited video back.

Products, in build order:
1. **Talking-head editor** (v0.1, in progress)
2. Real estate studio (photos and clips to a property tour)
3. Church media studio (sermon highlights, scripture overlays)

The AI decides the edit as a validated JSON plan. FFmpeg does the actual cutting and rendering, the same way every time. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Requirements

| Tool | Version | Check |
|---|---|---|
| Python | 3.11 or newer | `python --version` |
| Node.js | 20 or newer | `node --version` |
| FFmpeg (includes ffprobe) | 6 or newer | `ffmpeg -version` |
| Git | any | `git --version` |

Installing FFmpeg:
- **Windows:** `winget install Gyan.FFmpeg`, then open a new terminal.
- **macOS:** `brew install ffmpeg`
- **Ubuntu:** `sudo apt install ffmpeg`

## Run it locally

On Windows, after the first setup below, double-click `start.bat` in the project folder: it starts both parts and opens the browser.

Backend (terminal 1):

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/api/health. You should see `"ffprobe": true, "ffmpeg": true`. If either is `false`, FFmpeg isn't on your PATH.

Frontend (terminal 2):

```bash
cd frontend
npm install
cp .env.example .env.local  # Windows: copy .env.example .env.local
npm run dev
```

Open http://localhost:3000 and drop in a video. You'll see its duration, resolution, frame rate, codecs and colour tags. Then use **Auto edit**: pick a format, click **Preview plan** to see what will be cut, and **Edit my video** to render. The finished MP4 plays on the page and can be downloaded.

Then type changes into the **Editor chat**, for example "cut 0:12 to 0:18", "zoom in from 30 to 35", "make it 16:9" or "make it tighter", and render again. Without an API key the chat runs in a free mode that understands common phrasings. Add `ANTHROPIC_API_KEY=...` to `backend/.env` and restart the backend to use the Claude editor, which understands any wording.

Your files are stored in `backend/storage/<media id>/` (source, analysis, plans and exports).

API docs are generated automatically at http://localhost:8000/docs.

### Creative director (cut the ums and repeats)

"Cut fillers & repeats" is on by default. The first time you create an edit for a video, the backend transcribes it word by word with Whisper (free, on your own computer; the model downloads once, about 480 MB, and a 5-minute video takes 1 to 2 minutes). It then cuts "um", "uh", "em", stutters ("I, I knew"), false starts and lines said twice, and shows every cut under **What the director cut**. Repeats used for rhythm ("I tested the live, I tested the network, I tested everything") are kept.

With an API key the Claude director also works out your message and trims parts that don't serve it, but never jokes, suspense, reactions or lines that build momentum. Say "keep the ums" or "remove the ums" in the chat to switch it. Set `FRAMEWORK_WHISPER_MODEL=medium` in `backend/.env` for a bigger model, or leave it empty to turn transcription off.

### The editor

http://localhost:3000 is the landing page; **Start editing** opens the editor at `/editor`. After upload the first cut is made automatically, then:

- **Timeline (bottom):** V1 clips (blue = punch-in), A1 waveform, TEXT (the spoken words). Drag a clip's edge to trim; later clips move up. Ctrl+scroll or the slider zooms.
- **Shortcuts:** Space play/pause, S split at the playhead, Delete removes the selected clip, P punch-in on/off, ←/→ one frame (Shift: one second), Ctrl+Z / Ctrl+Shift+Z undo/redo.
- **Left panel:** "Cuts" lists what the director removed, with **Put back**; "Captions" turns on animated captions (Pop, Karaoke, Boxed, Clean) and sets position, size, colours and words per line; "Clip" adjusts zoom and framing of the selected clip.
- **Preview** plays the edit straight away from a light proxy copy; **Export MP4** renders the real file.

Your edit is saved in the browser, and `/editor?m=<media id>` reopens it.

### Copy the style of a video you like

Open the **Style** tab and paste a public YouTube or Instagram link. The backend downloads a small copy with yt-dlp (up to 15 minutes, 720p), measures how often it cuts and how long its pauses are, and shows a summary such as "a fast-paced vertical video: a new shot about every 1.8s". **Match this style** redoes the auto edit with that pacing and shape; Ctrl+Z brings your old edit back. Reference videos stay in `backend/storage/` and are never put into your export. Use them for study only, since YouTube's and Instagram's terms limit downloading. Change the limits with `FRAMEWORK_REFERENCE_MAX_MINUTES` and `FRAMEWORK_REFERENCE_MAX_HEIGHT`.

**Your taste.** Every video you study joins your taste profile (untick it in the Style tab to leave it out). The profile combines them into typical pacing, pauses and shape. New videos are edited with your taste automatically, and the Claude director reads it too, so it knows whether you like tight or relaxed edits. It is stored in `backend/storage/taste.json`.

**The director looks at your footage.** Before the Claude director decides what to cut, FRAMEWORK makes a contact sheet: 12 frames from across the video in one image. Claude sees it next to the transcript. You can see it in the **Clip** tab when no clip is selected.

**The auto edit runs in stages** (listening, transcribing, looking, deciding, building, checking) and the editor shows each one as it happens. Every run is logged in `backend/storage/<media id>/progress.jsonl`.

### Claude runs on the server's key

Users never need a Claude account. The Claude editor and director use the `ANTHROPIC_API_KEY` in `backend/.env`, which stays on the server and is never sent to the browser. `/api/health` shows `"claude": true` when it is set.

## API (v0.7)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/health` | Checks FFmpeg/FFprobe are installed and whether Claude is on |
| POST | `/api/references` | Fetch a YouTube/Instagram link and measure its style; returns a job |
| GET | `/api/references` | Reference videos that finished measuring |
| GET | `/api/references/{id}` | One reference: title, link and measured style |
| GET / PUT | `/api/taste` | Your taste profile, and which references make it up |
| POST | `/api/media/{id}/autoedit` | Make the first cut in stages, as a job (poll `/api/jobs/{job_id}`) |
| GET | `/api/media/{id}/autoedit/{job_id}` | The finished auto edit's plan |
| GET | `/api/media/{id}/contact.jpg` | 12 frames from across the video in one image |
| POST | `/api/media` | Upload and inspect a video |
| GET / DELETE | `/api/media/{id}` | Read or delete an import |
| POST | `/api/media/{id}/analyze` | Loudness and silence detection |
| GET | `/api/media/{id}/transcript` | Word-by-word transcript with timings |
| GET | `/api/media/{id}/proxy.mp4` | Light preview copy for the editor |
| GET | `/api/media/{id}/waveform` | Audio peaks for drawing the timeline |
| POST | `/api/media/{id}/captions` | Caption lines for a plan (edited-timeline times) |
| POST | `/api/media/{id}/timeline.otio` | Download the edit for DaVinci Resolve, Premiere, or another OTIO-aware NLE |
| POST | `/api/media/{id}/plan` | Get a validated edit plan (nothing rendered) |
| POST | `/api/media/{id}/render` | Render a plan in the background, returns a job |
| GET | `/api/jobs/{job_id}` | Job status and progress |
| POST | `/api/media/{id}/chat` | Plain-English instruction in, updated plan out |
| GET | `/api/media/{id}/exports/{file}` | Download the finished MP4 |

## Tests

```bash
cd backend
pytest -q
```

The tests generate their own small videos with FFmpeg, so you don't need sample files.

## Status

See [docs/ROADMAP.md](docs/ROADMAP.md).
