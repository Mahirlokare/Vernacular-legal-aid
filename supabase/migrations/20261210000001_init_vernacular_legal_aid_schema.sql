-- Vernacular Legal Aid & Judgment Simplifier (NyayaSetu)
-- Initial Supabase Postgres + pgvector + RLS + Storage Schema

create extension if not exists vector with schema extensions;

create table if not exists public.documents (
  document_id text primary key,
  owner_id uuid not null,
  filename text not null,
  file_size_bytes bigint not null,
  page_count int not null default 0,
  storage_object_path text not null,
  status text not null default 'processing',
  error_message text,
  ocr_pages int[] not null default '{}',
  detected_language text not null default 'en',
  created_at timestamptz not null default now()
);

create table if not exists public.document_chunks (
  chunk_id text primary key,
  document_id text not null references public.documents(document_id) on delete cascade,
  owner_id uuid not null,
  page_number int not null,
  paragraph_id text not null,
  section_type text not null default 'unknown',
  section_heading text,
  original_text text not null,
  document_type text not null default 'court_judgment',
  language text not null default 'en',
  legal_citations text[] not null default '{}',
  embedding extensions.vector(768),
  tsv tsvector generated always as (to_tsvector('english', original_text)) stored,
  created_at timestamptz not null default now()
);

create table if not exists public.external_legal_sources (
  provision_id text primary key,
  act_name text not null,
  section_number text not null,
  section_title text not null,
  section_text text not null,
  amendment_info text not null default '',
  effective_date text,
  source_url text not null,
  source_category text not null default 'statute',
  verification_status text not null default 'verified_official_reference',
  last_verified_date date not null default current_date,
  tsv tsvector generated always as (
    to_tsvector('english', act_name || ' ' || section_number || ' ' || section_title || ' ' || section_text)
  ) stored
);

create table if not exists public.nalsa_rules (
  rule_key text primary key,
  rules_json jsonb not null,
  updated_at timestamptz not null default now()
);

create table if not exists public.reminders (
  reminder_id text primary key,
  owner_id uuid not null,
  document_id text not null references public.documents(document_id) on delete cascade,
  date_id text,
  title text not null,
  reminder_date date not null,
  notes text not null default '',
  confirmed_at timestamptz not null default now()
);

create table if not exists public.complaint_drafts (
  draft_id text primary key,
  owner_id uuid not null,
  document_id text references public.documents(document_id) on delete set null,
  template_id text not null,
  title text not null,
  draft_text text not null,
  confirmed_fields jsonb not null default '{}'::jsonb,
  missing_fields text[] not null default '{}',
  is_preliminary boolean not null default true,
  updated_at timestamptz not null default now()
);

-- Indexes on owner_id, foreign keys, and full-text search vectors
create index if not exists documents_owner_id_idx on public.documents (owner_id);
create index if not exists document_chunks_owner_id_idx on public.document_chunks (owner_id);
create index if not exists document_chunks_document_id_idx on public.document_chunks (document_id);
create index if not exists document_chunks_tsv_idx on public.document_chunks using gin (tsv);
create index if not exists external_legal_sources_tsv_idx on public.external_legal_sources using gin (tsv);
create index if not exists reminders_owner_id_idx on public.reminders (owner_id);
create index if not exists reminders_document_id_idx on public.reminders (document_id);
create index if not exists complaint_drafts_owner_id_idx on public.complaint_drafts (owner_id);
create index if not exists complaint_drafts_document_id_idx on public.complaint_drafts (document_id);

-- Enable Row Level Security on every exposed table
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.external_legal_sources enable row level security;
alter table public.nalsa_rules enable row level security;
alter table public.reminders enable row level security;
alter table public.complaint_drafts enable row level security;

-- Owner-scoped policies for documents
drop policy if exists "documents_select_own" on public.documents;
create policy "documents_select_own" on public.documents
  for select to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists "documents_insert_own" on public.documents;
create policy "documents_insert_own" on public.documents
  for insert to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists "documents_update_own" on public.documents;
create policy "documents_update_own" on public.documents
  for update to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists "documents_delete_own" on public.documents;
create policy "documents_delete_own" on public.documents
  for delete to authenticated
  using ((select auth.uid()) = owner_id);

-- Owner-scoped policies for document_chunks
drop policy if exists "document_chunks_select_own" on public.document_chunks;
create policy "document_chunks_select_own" on public.document_chunks
  for select to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists "document_chunks_insert_own" on public.document_chunks;
create policy "document_chunks_insert_own" on public.document_chunks
  for insert to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists "document_chunks_update_own" on public.document_chunks;
create policy "document_chunks_update_own" on public.document_chunks
  for update to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists "document_chunks_delete_own" on public.document_chunks;
create policy "document_chunks_delete_own" on public.document_chunks
  for delete to authenticated
  using ((select auth.uid()) = owner_id);

-- Owner-scoped policies for reminders
drop policy if exists "reminders_select_own" on public.reminders;
create policy "reminders_select_own" on public.reminders
  for select to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists "reminders_insert_own" on public.reminders;
create policy "reminders_insert_own" on public.reminders
  for insert to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists "reminders_update_own" on public.reminders;
create policy "reminders_update_own" on public.reminders
  for update to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists "reminders_delete_own" on public.reminders;
create policy "reminders_delete_own" on public.reminders
  for delete to authenticated
  using ((select auth.uid()) = owner_id);

-- Owner-scoped policies for complaint_drafts
drop policy if exists "complaint_drafts_select_own" on public.complaint_drafts;
create policy "complaint_drafts_select_own" on public.complaint_drafts
  for select to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists "complaint_drafts_insert_own" on public.complaint_drafts;
create policy "complaint_drafts_insert_own" on public.complaint_drafts
  for insert to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists "complaint_drafts_update_own" on public.complaint_drafts;
create policy "complaint_drafts_update_own" on public.complaint_drafts
  for update to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists "complaint_drafts_delete_own" on public.complaint_drafts;
create policy "complaint_drafts_delete_own" on public.complaint_drafts
  for delete to authenticated
  using ((select auth.uid()) = owner_id);

-- Public read-only reference policies (writes restricted to service_role)
drop policy if exists "external_legal_sources_public_read" on public.external_legal_sources;
create policy "external_legal_sources_public_read" on public.external_legal_sources
  for select to anon, authenticated
  using (true);

drop policy if exists "nalsa_rules_public_read" on public.nalsa_rules;
create policy "nalsa_rules_public_read" on public.nalsa_rules
  for select to anon, authenticated
  using (true);

-- Private Storage bucket for uploaded PDFs (15 MB limit, PDF mime type only)
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('legal-documents', 'legal-documents', false, 15728640, array['application/pdf'])
on conflict (id) do nothing;

drop policy if exists "legal_docs_storage_select" on storage.objects;
create policy "legal_docs_storage_select" on storage.objects
  for select to authenticated
  using (
    bucket_id = 'legal-documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "legal_docs_storage_insert" on storage.objects;
create policy "legal_docs_storage_insert" on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'legal-documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "legal_docs_storage_update" on storage.objects;
create policy "legal_docs_storage_update" on storage.objects
  for update to authenticated
  using (
    bucket_id = 'legal-documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  )
  with check (
    bucket_id = 'legal-documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "legal_docs_storage_delete" on storage.objects;
create policy "legal_docs_storage_delete" on storage.objects
  for delete to authenticated
  using (
    bucket_id = 'legal-documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );
