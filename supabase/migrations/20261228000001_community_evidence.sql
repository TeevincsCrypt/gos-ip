-- Community evidence: anyone with an investigation's link can send an account, photos or a short video.
-- Additive. Nothing a stranger sends touches the investigation until its owner accepts it.

create table public.contribution_links (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  token text not null unique check (length(token) >= 32),
  title text not null, -- what strangers see; the report itself is never shown to them
  note text not null default '',
  created_at timestamptz not null default now(),
  closed_at timestamptz
);
create unique index one_open_link on public.contribution_links (investigation_id) where closed_at is null;

create table public.contributions (
  id uuid primary key default gen_random_uuid(),
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  link_id uuid references public.contribution_links(id) on delete set null,
  number int not null,
  status text not null default 'pending' check (status in ('pending','queued','processing','added','declined','failed')),
  basis text not null check (basis in ('witnessed','received')),
  statement text not null,
  place_text text,
  observed_date date,
  observed_time time,
  error_message text,
  -- What the agent read, once accepted
  analysis jsonb,
  place_name text,
  latitude double precision check (latitude between -90 and 90),
  longitude double precision check (longitude between -180 and 180),
  precision_level text,
  radius_km double precision,
  geocoder text,
  geocoded_at timestamptz,
  version int, -- the version it was added in
  attempts int not null default 0,
  lease_owner text,
  lease_until timestamptz,
  created_at timestamptz not null default now(),
  decided_at timestamptz,
  completed_at timestamptz,
  unique (investigation_id, number),
  check ((latitude is null) = (longitude is null)),
  check (not (latitude = 0 and longitude = 0))
);
create index on public.contributions (status, decided_at) where status in ('queued','processing');
create index on public.contributions (link_id, created_at);

create table public.contribution_files (
  id uuid primary key default gen_random_uuid(),
  contribution_id uuid not null references public.contributions(id) on delete cascade,
  investigation_id uuid not null references public.investigations(id) on delete cascade,
  position int not null,
  kind text not null check (kind in ('image','video')),
  media_type text not null,
  storage_path text not null,   -- a cleaned copy: location and device details are removed before anything is stored
  stills_path text,             -- video only
  duration_s double precision,
  embedded_date text,           -- as written in the file; easy to change, so never treated as proof
  content_hash text not null,   -- of the original upload, to notice the same file sent twice
  extracted jsonb not null default '{}',
  created_at timestamptz not null default now(),
  unique (contribution_id, position)
);
create index on public.contribution_files (investigation_id, content_hash);

alter table public.evidence add column contribution_id uuid references public.contributions(id) on delete cascade;
create index on public.evidence (contribution_id);
do $$
declare c text;
begin
  select conname into c from pg_constraint where conrelid = 'public.evidence'::regclass and contype = 'c'
    and pg_get_constraintdef(oid) like '%source_id IS NOT NULL%';
  execute format('alter table public.evidence drop constraint %I', c);
end $$;
alter table public.evidence add constraint evidence_has_origin
  check (source_id is not null or media_id is not null or contribution_id is not null);
-- The evidence rules never count community reports. This makes sure no code can record one as proof.
alter table public.evidence add constraint community_is_context_only
  check (contribution_id is null or relationship = 'context');

do $$
declare t text;
begin
  foreach t in array array['contribution_links','contributions','contribution_files'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('create policy owner_read on public.%I for select to authenticated using (exists (
      select 1 from public.investigations i where i.id = investigation_id and i.user_id = (select auth.uid())))', t);
  end loop;
end $$;

-- Counts submissions per sender for a day. It holds a keyed hash, not an address, and is not tied to any submission.
create table langgraph.contribution_senders (
  sender text not null,
  link_id uuid not null references public.contribution_links(id) on delete cascade,
  sent_at timestamptz not null default now()
);
create index on langgraph.contribution_senders (sender, link_id);
