-- Full system. Lives in its own private schema (cms); the version 1 "clinic" schema is left untouched.
create schema if not exists cms;

create table cms.settings(key text primary key, value text not null);
create table cms.doctors(id bigint generated always as identity primary key, name text not null, speciality text not null default '',
  fee numeric(10,2) not null default 0, active boolean not null default true);
create table cms.schedules(id bigint generated always as identity primary key, doctor_id bigint not null references cms.doctors,
  weekday int not null check (weekday between 0 and 6), start_time text not null, end_time text not null,
  slot_minutes int not null check (slot_minutes between 5 and 240), capacity int not null default 1 check (capacity between 1 and 50));
-- A holiday (no times) or blocked time. doctor_id null means the whole clinic.
create table cms.blocks(id bigint generated always as identity primary key, doctor_id bigint references cms.doctors,
  day text not null, start_time text, end_time text, reason text not null default '');
create table cms.users(id bigint generated always as identity primary key, username text not null unique, pw_hash text not null,
  role text not null check (role in ('admin','receptionist','doctor')), doctor_id bigint references cms.doctors,
  active boolean not null default true);
create table cms.patients(id bigint generated always as identity primary key, phone text not null, name text not null,
  age int, language text not null default 'en', created text not null);
create index on cms.patients(phone);
create table cms.contacts(phone text primary key, optout_reminders boolean not null default false,
  optout_promo boolean not null default false, paused boolean not null default false, urgent boolean not null default false,
  state text not null default '{}', failures int not null default 0, updated text, last_inbound text);
create table cms.consents(id bigint generated always as identity primary key, patient_id bigint not null references cms.patients,
  type text not null, status text not null, source text not null, ts text not null);
create table cms.appts(id bigint generated always as identity primary key, patient_id bigint not null references cms.patients,
  doctor_id bigint not null references cms.doctors, start text not null,
  status text not null check (status in ('held','booked','confirmed','checked_in','completed','cancelled','noshow','expired')),
  source text not null, seat int not null, override boolean not null default false, hold_until text,
  r24 int not null default 0, r2 int not null default 0, created text not null);
-- One row per seat: two requests for the last slot cannot both succeed.
create unique index appts_seat on cms.appts(doctor_id, start, seat) where status not in ('cancelled','expired');
create unique index appts_patient_day on cms.appts(patient_id, doctor_id, left(start,10))
  where status in ('booked','confirmed','checked_in') and not override;
create index on cms.appts(start);
create table cms.waitlist(id bigint generated always as identity primary key, patient_id bigint not null references cms.patients,
  doctor_id bigint not null references cms.doctors, date_from text not null, date_to text not null,
  time_pref text not null default 'any', status text not null default 'waiting', created text not null,
  appt_id bigint references cms.appts);
create table cms.offers(waitlist_id bigint not null references cms.waitlist on delete cascade, start text not null,
  primary key (waitlist_id, start));
create table cms.visits(appt_id bigint primary key references cms.appts, notes text not null default '',
  follow_up_date text, reminded boolean not null default false);
create table cms.invoices(id bigint generated always as identity primary key, appt_id bigint references cms.appts,
  patient_id bigint not null references cms.patients, description text not null default '', amount numeric(10,2) not null check (amount > 0),
  payment_mode text check (payment_mode in ('cash','upi','card')), status text not null default 'unpaid',
  created text not null, paid_at text);
create table cms.messages(id bigint generated always as identity primary key, wa_message_id text unique, phone text not null,
  direction text not null, template text, body text not null default '', payload text, status text not null,
  attempts int not null default 0, ts text not null);
create index on cms.messages(phone, id);
create table cms.audit(id bigint generated always as identity primary key, username text not null, action text not null,
  record text not null default '', ts text not null);

do $$ declare t text; begin
  for t in select tablename from pg_tables where schemaname = 'cms' loop
    execute format('alter table cms.%I enable row level security', t);
  end loop;
  if exists (select 1 from pg_roles where rolname = 'clinic_app') then
    grant usage on schema cms to clinic_app;
    grant select, insert, update, delete on all tables in schema cms to clinic_app;
    for t in select tablename from pg_tables where schemaname = 'cms' loop
      execute format('create policy app_all on cms.%I to clinic_app using (true) with check (true)', t);
    end loop;
  end if;
end $$;
