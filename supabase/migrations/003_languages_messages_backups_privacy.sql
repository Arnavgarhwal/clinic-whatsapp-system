alter table cms.contacts add column if not exists language text check (language in ('en','hi','mr'));
-- Admin's own wording; anything not listed here uses the built-in text.
create table cms.texts(key text not null, lang text not null check (lang in ('en','hi','mr')), body text not null, primary key (key, lang));
create table cms.backups(id bigint generated always as identity primary key, ts text not null, data bytea not null);
-- Data-principal requests under the DPDP Act.
create table cms.requests(id bigint generated always as identity primary key, phone text not null,
  kind text not null check (kind in ('access','correction','erasure','withdraw','grievance')),
  status text not null default 'open' check (status in ('open','done')), created text not null, due text not null,
  closed text, note text not null default '');
-- Erased identity and chats, held only for the one-year legal minimum and never shown in the dashboard.
create table cms.retained(id bigint generated always as identity primary key, patient_id bigint not null, data text not null,
  created text not null, purge_after text not null);

do $$ declare t text; begin
  foreach t in array array['texts','backups','requests','retained'] loop
    execute format('alter table cms.%I enable row level security', t);
    if exists (select 1 from pg_roles where rolname = 'clinic_app') then
      execute format('grant select, insert, update, delete on cms.%I to clinic_app', t);
      execute format('create policy app_all on cms.%I to clinic_app using (true) with check (true)', t);
    end if;
  end loop;
end $$;
