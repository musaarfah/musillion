-- The catalog: names, aliases, answer lists, questions and plays. Idempotent (it predates the migration runner).
create extension if not exists pg_trgm;
create extension if not exists unaccent;
create extension if not exists fuzzystrmatch;  -- levenshtein(): counts letter edits, for short typos

-- The ONE definition of how a name is matched. Catalog aliases and player answers both go through it,
-- so Roman-Urdu spellings meet in the middle (Fawaad/Fawad, Hussain/Husain/Hussein, Mohammad/Muhammad).
-- Immutable so it can back a generated column; unaccent is called with an explicit dictionary for that reason.
create or replace function mus_norm(s text) returns text
language sql immutable parallel safe as $$
  select regexp_replace(
           replace(
             regexp_replace(
               regexp_replace(
                 btrim(regexp_replace(replace(lower(public.unaccent('public.unaccent'::regdictionary, coalesce(s, ''))), '&', ' and '),
                                      '[^a-z0-9]+', ' ', 'g')),
                 '\m(mohammad|mohammed|muhammed|mohamed|muhamad|mohd|md)\M', 'muhammad', 'g'),
               '([a-z])\1+', '\1', 'g'),          -- doubled letters: fawaad, hussain, saeed
             'ei', 'ai'),                         -- hussein -> husain
           '^the ', '')
$$;

-- A normalized name without the generic words people leave out when answering
-- ("mezan bank limited" -> "mezan", "batle of plasey" -> "plasey", "hum tv" -> "hum"). Empty -> null.
create or replace function mus_core(norm text) returns text
language sql immutable parallel safe as $$
  select nullif(btrim(regexp_replace(regexp_replace(norm,
           '\m(bank|limited|ltd|pvt|private|company|co|corporation|group|holdings|of|and|the|batle|war|siege|operation|conflict|tv|channel|network|band)\M',
           ' ', 'g'), ' +', ' ', 'g')), '')
$$;

create table if not exists entities (
  id          serial primary key,
  wiki_pageid int unique,            -- null for names found only as plain text (e.g. unlinked band members)
  name        text not null,
  description text
);
alter table entities add column if not exists pageviews int;  -- Wikipedia views, last 60 days: fame -> rarity points
alter table entities add column if not exists countries text[] not null default '{PK}';  -- ISO codes; {PK,IN} for pre-partition figures
create unique index if not exists entities_unlinked_name on entities (lower(name)) where wiki_pageid is null;

create table if not exists aliases (
  entity_id  int  not null references entities on delete cascade,
  alias      text not null,
  alias_norm text generated always as (mus_norm(alias)) stored,  -- what answers are matched against
  primary key (entity_id, alias)
);
-- Older databases computed alias_norm in Python: switch them to the generated column.
do $$ begin
  if exists (select 1 from information_schema.columns
             where table_name = 'aliases' and column_name = 'alias_norm' and is_generated = 'NEVER') then
    alter table aliases drop constraint if exists aliases_pkey;
    alter table aliases drop column alias_norm;
    delete from aliases a using aliases b where a.ctid > b.ctid and a.entity_id = b.entity_id and a.alias = b.alias;
    alter table aliases add column alias_norm text generated always as (mus_norm(alias)) stored;
    alter table aliases add primary key (entity_id, alias);
  end if;
end $$;
alter table aliases add column if not exists alias_core text generated always as (mus_core(mus_norm(alias))) stored;
create index if not exists aliases_norm_trgm on aliases using gin (alias_norm gin_trgm_ops);
create index if not exists aliases_norm on aliases (alias_norm);

-- An answer pool (music, films, ...). Which countries count is decided per question, not here.
create table if not exists categories (
  id   serial primary key,
  slug text unique not null,
  name text not null
);

create table if not exists category_entities (
  category_id int  not null references categories on delete cascade,
  entity_id   int  not null references entities on delete cascade,
  source      text not null,         -- 'wikipedia' | 'wikipedia-infobox' | later: 'llm', 'player', 'manual'
  primary key (category_id, entity_id)
);
create index if not exists category_entities_entity on category_entities (entity_id);

-- What the player sees. category_ids = the answer pools that count (a singer question also accepts
-- band members); countries = whose answers count; editions = which games may use it.
create table if not exists questions (
  id           serial primary key,
  prompt       text   not null unique,
  category_ids int[]  not null,
  countries    text[] not null default '{PK}',
  editions     text[] not null default '{pk}',
  active       boolean not null default true
);
-- Older databases had a single category_id.
do $$ begin
  if exists (select 1 from information_schema.columns where table_name = 'questions' and column_name = 'category_id') then
    alter table questions add column if not exists category_ids int[];
    update questions set category_ids = array[category_id] where category_ids is null;
    alter table questions alter column category_ids set not null;
    alter table questions drop column category_id;
  end if;
end $$;

-- Optional hand-picked set for a day. Days without one get a deterministic pick (see web/lib/game/daily.ts).
create table if not exists daily_sets (
  edition     text not null default 'pk',
  day         date not null,
  position    int  not null check (position between 1 and 7),
  question_id int  not null references questions on delete cascade,
  primary key (edition, day, position)
);

-- One play per browser per edition per day. client_id is a random id kept in an http-only cookie.
create table if not exists plays (
  id         bigserial primary key,
  edition    text not null,
  day        date not null,
  client_id  uuid not null,
  created_at timestamptz not null default now(),
  unique (edition, day, client_id)
);

-- One row per question served. served_at is the server's clock: the 25-second limit is enforced from it.
create table if not exists play_answers (
  play_id             bigint not null references plays on delete cascade,
  position            int    not null,
  question_id         int    not null references questions,
  served_at           timestamptz not null default now(),
  answered_at         timestamptz,
  answer              text,
  status              text not null default 'pending',  -- pending | maybe | correct | wrong | timeout
  entity_id           int references entities on delete set null,
  points              int not null default 0,
  suggested_entity_id int references entities on delete set null,  -- "did you mean" waiting for Haan/Nahi
  suggested_points    int,
  primary key (play_id, position)
);
create index if not exists play_answers_entity on play_answers (question_id, entity_id) where entity_id is not null;
