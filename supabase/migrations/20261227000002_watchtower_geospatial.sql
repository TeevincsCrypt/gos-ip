-- WATCHTOWER (continuous monitoring) and geospatial records. Additive: no existing data is changed.

-- When the incident happened, as stated by the evidence. Local time, because sources rarely give an offset.
alter table public.investigations
  add column event_at_local timestamp,
  add column event_basis text check (event_basis in ('sources','report')),
  add column event_has_hour boolean not null default false,
  add column current_version int not null default 1;

-- Every conclusion ever reached. Version 1 is the original investigation.
create table public.investigation_versions (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  version int not null check (version > 0),
  reason text not null,
  changes jsonb not null default '[]',
  report_json jsonb not null,
  report_markdown text not null,
  overall_confidence text,
  execution_id uuid,
  review_decision text check (review_decision in ('approved','rejected')),
  review_notes text,
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  unique (investigation_id, version)
);
create function public.keep_version_immutable() returns trigger language plpgsql set search_path = '' as $$
begin
  if (new.investigation_id, new.version, new.reason, new.changes, new.report_json, new.report_markdown,
      new.overall_confidence, new.execution_id, new.created_at)
     is distinct from
     (old.investigation_id, old.version, old.reason, old.changes, old.report_json, old.report_markdown,
      old.overall_confidence, old.execution_id, old.created_at) then
    raise exception 'investigation versions are immutable; only the review may be recorded';
  end if;
  return new;
end $$;
create trigger immutable before update on public.investigation_versions
  for each row execute function public.keep_version_immutable();

create table public.monitoring_sessions (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  status text not null default 'active' check (status in ('active','paused','stopped','expired')),
  status_reason text,
  interval_minutes int not null check (interval_minutes between 15 and 1440),
  scope text[] not null check (cardinality(scope) > 0 and scope <@ array['news','official','web','reports']),
  queries jsonb not null default '[]',
  query_cursor int not null default 0,
  started_at timestamptz not null default now(),
  ends_at timestamptz not null,
  next_run_at timestamptz,
  last_success_at timestamptz,
  cycles int not null default 0,
  consecutive_failures int not null default 0,
  -- A lease, not a flag: if the worker dies, the lease runs out and another worker takes over.
  lease_owner text,
  lease_until timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index one_open_session on public.monitoring_sessions (investigation_id) where status in ('active','paused');
create index on public.monitoring_sessions (next_run_at) where status = 'active';
create index on public.monitoring_sessions (user_id, created_at desc);

create table public.monitoring_executions (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.monitoring_sessions(id) on delete cascade,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  scheduled_for timestamptz not null,
  status text not null default 'running' check (status in ('running','updated','no_change','deferred','failed')),
  attempts int not null default 1,
  worker_id text,
  queries jsonb not null default '[]',
  results_found int not null default 0,
  duplicates int not null default 0,
  irrelevant int not null default 0,
  new_sources int not null default 0,
  findings int not null default 0,
  searches int not null default 0,
  ai_calls int not null default 0,
  summary text,
  error_message text,
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  unique (session_id, scheduled_for) -- one execution per scheduled check, whatever happens to the worker
);
create index on public.monitoring_executions (investigation_id, started_at desc);
create index on public.monitoring_executions (started_at);

create table public.monitoring_log (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.monitoring_sessions(id) on delete cascade,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  execution_id uuid references public.monitoring_executions(id) on delete cascade,
  level text not null default 'info' check (level in ('info','change','warning','error')),
  message text not null,
  created_at timestamptz not null default clock_timestamp()
);
create index on public.monitoring_log (investigation_id, id desc);

create table public.monitoring_findings (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  session_id uuid not null references public.monitoring_sessions(id) on delete cascade,
  execution_id uuid not null references public.monitoring_executions(id) on delete cascade,
  finding_key text not null,
  version int,
  category text not null check (category in ('NEW_INFORMATION','CORROBORATION','CONTRADICTION','CORRECTION',
    'LOCATION_UPDATE','TIMELINE_UPDATE','DEVELOPMENT')),
  statement text not null,
  material boolean not null,
  factors jsonb not null default '[]',
  claim_key text,
  source_id uuid references public.sources(id) on delete set null,
  source_keys text[] not null default '{}',
  quote text,
  before jsonb,
  after jsonb,
  created_at timestamptz not null default now(),
  unique (execution_id, finding_key)
);
create index on public.monitoring_findings (investigation_id, created_at desc);

-- Every address a check has looked at, and why it was or was not used.
create table public.monitoring_seen (
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  url_key text not null,
  title text,
  url text not null,
  outcome text not null check (outcome in ('added','copy','irrelevant','unreadable')),
  reason text,
  execution_id uuid references public.monitoring_executions(id) on delete set null,
  seen_at timestamptz not null default now(),
  primary key (investigation_id, url_key)
);

-- Places. A row is never deleted when knowledge changes: it is superseded, so the history stays on the map.
create table public.investigation_locations (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  original_text text not null,
  normalized_name text,
  latitude double precision not null check (latitude between -90 and 90),
  longitude double precision not null check (longitude between -180 and 180),
  precision_level text not null check (precision_level in
    ('EXACT_LOCATION','APPROXIMATE_LOCATION','AREA_LEVEL','CITY_LEVEL','REGION_LEVEL','AMBIGUOUS')),
  radius_km double precision not null check (radius_km >= 0),
  place_type text,
  origin text not null check (origin in ('extracted','supplied')),
  stated_by_report boolean not null default false,
  source_keys text[] not null default '{}',
  independent_groups int not null default 0,
  verification text not null check (verification in ('stated_by_several','stated_by_one','report_only')),
  conflicts boolean not null default false,
  is_primary boolean not null default false, -- the best supported place at that version
  geocoder text not null,
  geocoded_at timestamptz,
  first_version int not null,
  last_version int, -- null while current
  created_at timestamptz not null default now(),
  check (not (latitude = 0 and longitude = 0)) -- "null island" is a geocoding failure, not a place
);
create index on public.investigation_locations (investigation_id, last_version);
create index on public.investigation_locations (latitude, longitude);

-- A possible relationship between two incidents. Only a person can confirm one.
create table public.incident_links (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  investigation_a uuid not null references public.investigations(id) on delete cascade,
  investigation_b uuid not null references public.investigations(id) on delete cascade,
  status text not null default 'possible' check (status in ('possible','confirmed','dismissed')),
  distance_km double precision not null,
  hours_apart double precision,
  factors jsonb not null default '[]',
  decided_at timestamptz,
  created_at timestamptz not null default now(),
  check (investigation_a < investigation_b),
  unique (investigation_a, investigation_b)
);
create index on public.incident_links (user_id);
create index on public.incident_links (investigation_b);

create table public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  investigation_id uuid references public.investigations(id) on delete cascade,
  finding_id uuid references public.monitoring_findings(id) on delete cascade,
  kind text not null,
  title text not null,
  body text not null default '',
  dedupe_key text not null,
  read_at timestamptz,
  created_at timestamptz not null default now(),
  unique (user_id, dedupe_key) -- the same event can never alert twice
);
create index on public.notifications (user_id, created_at desc);
create index on public.notifications (investigation_id);
create index on public.notifications (finding_id);

create index on public.monitoring_log (session_id);
create index on public.monitoring_log (execution_id);
create index on public.monitoring_findings (session_id);
create index on public.monitoring_findings (source_id);
create index on public.monitoring_seen (execution_id);

-- Owners may read. All writes go through the backend, as for the existing tables.
do $$
declare t text;
begin
  foreach t in array array['monitoring_sessions','notifications','incident_links'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy owner_read on public.%I for select to authenticated using (user_id = (select auth.uid()))', t);
  end loop;
  foreach t in array array['investigation_versions','monitoring_executions','monitoring_log','monitoring_findings',
    'monitoring_seen','investigation_locations'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy owner_read on public.%I for select to authenticated using (exists (
      select 1 from public.investigations i where i.id = investigation_id and i.user_id = (select auth.uid())))', t);
  end loop;
end $$;

-- Proof of life for the scheduler, and working memory for checks. Not exposed through Supabase's API.
create table langgraph.scheduler_workers (
  worker_id text primary key,
  started_at timestamptz not null default now(),
  last_seen timestamptz not null default now()
);
create table langgraph.watch_state (
  investigation_id uuid primary key references public.investigations(id) on delete cascade,
  version int not null,
  state jsonb not null,
  updated_at timestamptz not null default now()
);
