-- Private schema: not exposed through Supabase's public Data API.
create schema if not exists clinic;
create table if not exists clinic.patients(phone text primary key, name text, optout int not null default 0, created text);
create table if not exists clinic.appts(id bigint generated always as identity primary key, phone text, doctor text, start text,
  status text not null default 'booked', r24 int, r2 int, created text);
create unique index if not exists one_per_slot on clinic.appts(doctor, start) where status <> 'cancelled';
create unique index if not exists one_per_patient_day on clinic.appts(phone, doctor, left(start, 10)) where status = 'booked';
create table if not exists clinic.chats(phone text primary key, data text, paused int not null default 0, updated text);
create table if not exists clinic.seen(id text primary key);
alter table clinic.patients enable row level security;
alter table clinic.appts enable row level security;
alter table clinic.chats enable row level security;
alter table clinic.seen enable row level security;
