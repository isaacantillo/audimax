# Audimax

Record university lectures and get: a transcript with English translation (English lectures are only transcribed), a study summary, a title written from the content if you give none, and a search box over everything.

FastAPI + Postgres + a Procrastinate worker on the backend; React, TanStack Router/Query, shadcn on the front. Front and back are separate containers: the built frontend is served by nginx, which also forwards `/api` to FastAPI. Deployed with Docker Compose on a VPS, with Caddy doing HTTPS.

## Run it

```bash
cp .env.example .env        # then fill in OPENROUTER_API_KEY, ADMIN_PASSWORD, R2_* …
docker compose up -d --build
```

Open <http://localhost:3000> and log in as `ADMIN_USERNAME` / `ADMIN_PASSWORD` from `.env`. Five containers: `db`, `migrate` (one-shot, creates the tables), `app` (the API, also on <http://localhost:8000/docs>), `worker` (all background jobs) and `web` (the UI: nginx serving the built frontend and forwarding `/api` to `app`).

This is the same `docker-compose.yml` the server runs, with `docker-compose.override.yml` merged in for local use: it publishes the ports, runs the backend with hot reload (`backend/app` is mounted) and turns off HTTPS-only cookies. The frontend is the real production build behind the real nginx config, so routing, caching and the WebSocket behave as on the server. After changing frontend code run `docker compose up -d --build web`, or use `pnpm dev` (below) for hot reload.

**No credit / no keys?** Set `AI_STUB=true` in `.env`. Transcription, translation and the LLM are replaced by deterministic fakes, so the whole pipeline and UI work offline and for free (the text is obviously fake).

### What happens to an upload

`uploaded → transcribing → transcribed → translating → summarizing → ready`. The spoken language (German or English) is detected from the transcript; an English lecture skips the translation, and its download offers only the English original. Watch it on the **Activity** page; failed steps show the reason and can be retried. A lecture recorded in several files (`SE1_L1_1.m4a`, `SE1_L1_2.m4a`) is uploaded together and treated as one lecture, joined in the order you arrange the files in the upload form. Apple Voice Memos in QuickTime audio (`.qta`) are converted to `.m4a` on upload, so they play in every browser.

### Import from a link (m3u8)

On a course, **Import from a link** takes an HLS stream (`.m3u8`, e.g. the u:stream/Opencast link of a recorded lecture) or a direct video/audio URL. The worker downloads only the audio with ffmpeg (a 75-minute u:stream lecture is ~36 MB), then the lecture goes through the normal pipeline; it shows as **Downloading** meanwhile. The link must work without logging in (a token inside the URL is fine) and must point to a public host. Also available as `POST /api/lectures/import` with `course_id`, `url` and an optional `title`.

## Live subtitles

The **Live** page (or **Go live** on a course) shows subtitles of what the lecturer is saying, a second or two behind, in the browser on an iPad or MacBook. Press Start, allow the microphone, and use the size and full-screen buttons for a readable view. When you stop, **Save as lecture** turns the recording into a normal lecture (accurate transcript, translation, summary); **Discard** throws it away.

- Needs `OPENAI_API_KEY` (OpenAI's realtime transcription; OpenRouter has no streaming speech-to-text). Model and language: `LIVE_TRANSCRIBE_MODEL` (default `gpt-live-transcribe`), `LIVE_LANGUAGE` (default `de`). With `AI_STUB=true` the subtitles are fake and nothing leaves the machine.
- The browser streams the audio to the app (`/api/live/ws`), which passes it on to OpenAI and keeps a copy until it is saved or discarded (unsaved copies are deleted after three days).
- Microphone access needs HTTPS (or `localhost`). To try it on the iPad before deploying, give your local stack a temporary HTTPS address: `cloudflared tunnel --url http://localhost:3000` (no account needed) prints a `https://….trycloudflare.com` URL to open on the iPad. Stop it when done: anyone with the URL reaches your login page. On the iPad keep Safari in front: the screen is kept awake, but switching apps pauses the microphone. A dropped connection reconnects by itself and keeps up to a minute of audio meanwhile.

## Download transcripts

On a lecture's Transcript tab, **Download as .txt** saves the transcript as a UTF-8 text file: the German original, the English translation, or both (each German sentence followed by its translation). Every sentence starts with its time in the lecture, and a lecture recorded in several files gets one continuous clock (the header lists where each file starts). Also available as `GET /api/lectures/<id>/transcript.txt?version=original|translation|both&timestamps=true|false`.

## Search

The **Search** page finds a word or phrase in the transcripts and their English translations (case-insensitive, matches inside words too). Each hit opens the lecture at that moment. It is plain Postgres text matching: no AI, no cost.

## Cloudflare R2

Your recordings go to R2 when `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` are set (dashboard → R2 → Manage R2 API Tokens → Object Read & Write, scoped to the bucket). Otherwise they are stored in a Docker volume, which is fine for trying it out.

## Develop

```bash
docker compose up -d db                 # Postgres on :5432
cd backend && uv run alembic upgrade head
uv run fastapi dev app/main.py          # API on :8000
uv run procrastinate --app=app.jobs.queue.task_queue worker   # background jobs
cd frontend && pnpm install && pnpm dev # UI on :5173, proxies /api to :8000
```

- Changed an API shape? `cd frontend && pnpm gen` re-exports the OpenAPI schema and regenerates the typed client in `src/client/`; TypeScript then points at every screen that no longer matches.
- Tests (`cd backend && uv run pytest`) run against a real Postgres (`audimax_test`, created on the fly) with the offline stubs and a temp object store. They never touch OpenRouter, DeepL or R2.

## Production (Docker Compose on a VPS)

Everything runs on one VPS: Postgres, the API, the worker, nginx and Caddy, which gets the HTTPS certificate by itself. Only ports 80 and 443 are open.

1. Point your domain's DNS A record at the VPS. Install Docker on it.
2. Put the repository in `/srv/audimax` and create `.env` there from `.env.example` with real values, including `DOMAIN`. Leave `COOKIE_SECURE` out: the compose file makes cookies HTTPS-only.
3. Start it, always naming both files (so the local dev override is never used):
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
   ```
   The same command deploys an update after you change the code.
4. Backups: cron runs `scripts/backup.sh` nightly (`0 3 * * *`). It dumps the database to `backups/` (keeps 14) and copies each dump to R2 under `backups/`. Recordings are in R2 already; the database is the part a dead disk would take.
5. Users: `./scripts/users.sh add <name>` creates one with a random password, `./scripts/users.sh reset <name>` gives a new one (and logs them out of every browser), `./scripts/users.sh list` lists them. The password is printed once. Each user sees only the courses they added (and everything in them); the admin (the user created from `ADMIN_USERNAME` on first start) sees every course, and each course card says who added it. To move a course to another user: `UPDATE courses SET user_id = (SELECT id FROM users WHERE username = '<name>') WHERE name = '<course>'`.
6. Sessions: the **Sessions** page lists where each user is signed in (device, approximate location from the IP, last active) and logs any of them out; users see their own, the admin everyone's. Locations come from the free DB-IP Lite database on the server (`python -m app.services.geoip` in the app container downloads it; cron refreshes it on the 3rd of each month), so IPs are never sent to a third party.

## Layout

```
backend/app/
  routers/    HTTP endpoints (all under /api, everything but /health and /auth/login needs a login)
  jobs/       pipeline.py = the stages, tasks.py = queue tasks that chain them
  services/   transcription, language, stream (link import), summary, llm, live, stub
  models/     SQLAlchemy tables      schemas/   API shapes (source of the TypeScript client)
backend/Dockerfile     the API / migrate / worker image (Python only)
frontend/src/routes/   screens (file-based routing)    hooks/   audio player, live subtitles
frontend/Dockerfile    Vite build served by nginx      frontend/nginx.conf   static files, caching, /api → app
```

Design notes and decisions: `IMPLEMENTATION_PLAN.md`.
