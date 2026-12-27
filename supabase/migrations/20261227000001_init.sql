-- GOS-IP schema. Users come from Supabase Auth (auth.users); there is no duplicate users table.
create table public.investigations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null check (char_length(title) between 3 and 200),
  description text not null check (char_length(description) between 20 and 6000),
  category text not null default 'other',
  reported_location text,
  reported_latitude double precision check (reported_latitude between -90 and 90),
  reported_longitude double precision check (reported_longitude between -180 and 180),
  reported_at timestamptz,
  data_mode text not null default 'live' check (data_mode in ('live','synthetic_demo')),
  status text not null default 'draft'
    check (status in ('draft','queued','running','awaiting_review','completed','rejected','failed')),
  current_stage text not null default 'REPORT_SUBMITTED',
  overall_confidence text check (overall_confidence in ('HIGH','MODERATE','LOW','INSUFFICIENT')),
  error_message text,
  review_decision text check (review_decision in ('approved','rejected')),
  review_notes text,
  reviewed_at timestamptz,
  worker_id text,
  heartbeat_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz
);
create index on public.investigations (user_id, created_at desc);
create index on public.investigations (status, heartbeat_at);

create table public.claims (
  id uuid primary key,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  claim_key text not null,
  claim_text text not null,
  claim_type text not null,
  basis text not null,
  sensitive boolean not null default false,
  status text not null default 'UNVERIFIED' check (status in
    ('CORROBORATED','PARTIALLY_CORROBORATED','CONFLICTING','UNVERIFIED','CONTRADICTED','INSUFFICIENT_EVIDENCE')),
  explanation text,
  missing_evidence jsonb not null default '[]',
  confidence text not null default 'INSUFFICIENT' check (confidence in ('HIGH','MODERATE','LOW','INSUFFICIENT')),
  confidence_factors jsonb not null default '[]',
  created_at timestamptz not null default now(),
  unique (investigation_id, claim_key)
);

create table public.sources (
  id uuid primary key,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  source_key text not null,
  title text not null,
  publisher text,
  url text not null,
  domain text,
  published_at text,
  retrieved_at timestamptz not null,
  content_excerpt text,
  content_hash text,
  source_type text not null default 'other',
  page_retrieved boolean not null default false,
  same_incident text not null default 'uncertain',
  independence_group text,
  dependency_reason text,
  synthetic boolean not null default false,
  unique (investigation_id, source_key)
);

create table public.investigation_media (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  storage_path text not null,
  media_type text not null,
  original_filename text not null,
  uploader_description text,
  extracted jsonb not null default '{}',
  metadata_verified boolean not null default false,
  uploaded_at timestamptz not null default now()
);
create index on public.investigation_media (investigation_id);

create table public.evidence (
  id uuid primary key,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  claim_id uuid not null references public.claims(id) on delete cascade,
  source_id uuid references public.sources(id) on delete cascade,
  media_id uuid references public.investigation_media(id) on delete cascade,
  evidence_key text not null,
  evidence_type text not null,
  relationship text not null check (relationship in ('supports','contradicts','context')),
  description text,
  quote text,
  provenance jsonb not null default '{}',
  accepted boolean not null default true, -- false once the Verification Agent finds the link misread
  created_by_agent text not null,
  created_at timestamptz not null default now(),
  check (source_id is not null or media_id is not null)
);
create index on public.evidence (investigation_id);
create index on public.evidence (claim_id);

create table public.agent_runs (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  agent_name text not null,
  stage text not null,
  iteration int not null default 0,
  status text not null check (status in ('running','succeeded','failed','interrupted')),
  input_summary text,
  output_summary text,
  output_json jsonb,
  model_name text,
  tool_calls jsonb not null default '[]',
  prompt_tokens int not null default 0,
  completion_tokens int not null default 0,
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  duration_ms int,
  retry_count int not null default 0,
  error_message text
);
create index on public.agent_runs (investigation_id, started_at);

create table public.adversarial_reviews (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  claim_id uuid references public.claims(id) on delete cascade,
  iteration int not null default 0,
  challenge text not null,
  supporting_reasoning text,
  evidence_keys jsonb not null default '[]',
  missing_evidence text,
  recommendation text,
  should_revise boolean not null default false,
  created_at timestamptz not null default now()
);
create index on public.adversarial_reviews (investigation_id);

create table public.investigation_reports (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null unique references public.investigations(id) on delete cascade,
  report_json jsonb not null,
  report_markdown text not null,
  created_at timestamptz not null default now()
);

create table public.investigation_events (
  id bigint generated always as identity primary key,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  event_type text not null,
  message text not null,
  metadata jsonb not null default '{}',
  created_at timestamptz not null default now()
);
create index on public.investigation_events (investigation_id, id);

-- Row-level security: owners may read. All writes go through the backend.
alter table public.investigations enable row level security;
create policy owner_read on public.investigations for select to authenticated
  using (user_id = (select auth.uid()));
do $$
declare t text;
begin
  foreach t in array array['claims','sources','evidence','agent_runs','adversarial_reviews',
    'investigation_reports','investigation_events','investigation_media'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy owner_read on public.%I for select to authenticated using (exists (
      select 1 from public.investigations i where i.id = investigation_id and i.user_id = (select auth.uid())))', t);
  end loop;
end $$;

-- LangGraph checkpoints live outside the API-exposed schema.
create schema if not exists langgraph;
revoke all on schema langgraph from public;

-- Private media bucket (skipped on plain Postgres).
do $$ begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public) values ('investigation-media','investigation-media', false)
    on conflict (id) do nothing;
  end if;
end $$;
