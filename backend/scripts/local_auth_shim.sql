-- LOCAL DEVELOPMENT ONLY. Stands in for the parts of Supabase the migration needs. Never run on Supabase.
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key, email text);
create or replace function auth.uid() returns uuid language sql stable as
  $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
do $$ begin create role authenticated nologin; exception when duplicate_object then null; end $$;
grant usage on schema auth, public to authenticated;
alter default privileges in schema public grant select on tables to authenticated;
