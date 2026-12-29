# Deployment

## 1. Supabase

1. Create a project. In the SQL editor, run the files in `supabase/migrations` in order. Do not run the local auth shim.
2. Under Authentication, allow anonymous sign-ins so judges can continue as guests.
3. Copy the project URL, the anon key, the service role key, and the **session pooler** connection string (port 5432).

## 2. Backend on Railway

Create a service from this repository with the root directory `backend`. Set:

`GROQ_API_KEY`, `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SEARCH_PROVIDER`, `SEARCH_API_KEY`, `AUTH_MODE=supabase`, `CORS_ORIGINS=https://<your Vercel domain>`

Optional: `EXAMPLE_INVESTIGATION_ID`, the id of one approved investigation that anyone may read at `/example`. Read all of it before you publish it.

The Watchtower scheduler starts with the API. Keep one replica awake (serverless sleep off), or nothing is monitored. To run it as its own service, add a second service from `backend` with the start command `python -m app.worker`, and set `RUN_SCHEDULER=false` on the API. The optional limits are listed in `.env.example`.

Accepted community reports are read by the same scheduler. Video needs no system package: `imageio-ffmpeg` brings its own `ffmpeg`.

Check that `/health` returns `{"ok":true}` and `/api/status` shows `groq` and `search` as true.

## 3. Frontend on Vercel

Import the repository with the root directory `frontend`. Set `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY`. Do not set `NEXT_PUBLIC_DEV_AUTH`.

## 4. Check the live site

Continue as guest, run the demo through to approval, then submit one real report and confirm that its sources open. Approve it and activate Watchtower: the first check should start within seconds. Restart the backend, and check that monitoring is still active.
