# Deployment

## 1. Supabase

1. Create a project. In the SQL editor, run `supabase/migrations/20261227000001_init.sql`. Do not run the local auth shim.
2. Under Authentication, allow anonymous sign-ins so judges can continue as guests.
3. Copy the project URL, the anon key, the service role key, and the **session pooler** connection string (port 5432).

## 2. Backend on Railway

Create a service from this repository with the root directory `backend`. Set:

`GROQ_API_KEY`, `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SEARCH_PROVIDER`, `SEARCH_API_KEY`, `AUTH_MODE=supabase`, `CORS_ORIGINS=https://<your Vercel domain>`

Check that `/health` returns `{"ok":true}` and `/api/status` shows `groq` and `search` as true.

## 3. Frontend on Vercel

Import the repository with the root directory `frontend`. Set `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY`. Do not set `NEXT_PUBLIC_DEV_AUTH`.

## 4. Check the live site

Continue as guest, run the demo through to approval, then submit one real report and confirm that its sources open.
