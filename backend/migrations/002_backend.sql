-- The backend's model: hand-made questions, scheduled days, list recipes, manual overrides and build history.

-- Questions are written by hand and never deleted: their days are the record of what ran.
alter table questions add column if not exists notes text;
alter table questions add column if not exists created_at timestamptz not null default now();
alter table questions drop column if exists editions;  -- which edition uses a question is now decided per day
alter table questions drop column if exists active;

-- A day's set: drafted, then published. The live set is the latest published day up to today,
-- so if no set is published for today, the previous one stays up.
create table if not exists days (
  edition      text not null,
  day          date not null,
  status       text not null default 'draft' check (status in ('draft', 'published')),
  published_at timestamptz,
  notes        text,
  primary key (edition, day)
);
create table if not exists day_questions (
  edition     text not null,
  day         date not null,
  position    int  not null check (position >= 1),
  question_id int  not null references questions,
  primary key (edition, day, position),
  foreign key (edition, day) references days on delete cascade
);
do $$ begin
  if to_regclass('daily_sets') is not null then
    insert into days (edition, day, status, published_at)
      select distinct edition, day, 'published', now() from daily_sets on conflict do nothing;
    insert into day_questions select edition, day, position, question_id from daily_sets on conflict do nothing;
    drop table daily_sets;
  end if;
end $$;

-- plays.day is the day of the SET played (not the calendar day): one play per set per browser.
-- The calendar day is still in created_at.

-- A list's recipe says how the builder fills it (Wikipedia categories, pages, cabinet tables, cricket SQL...).
alter table categories add column if not exists recipe jsonb not null default '{}';
alter table categories add column if not exists created_at timestamptz not null default now();

-- Hand fixes to a list, reapplied after every rebuild: add a missing answer or remove a wrong one.
create table if not exists list_overrides (
  id          serial primary key,
  category_id int  not null references categories on delete cascade,
  entity_id   int  not null references entities on delete cascade,
  action      text not null check (action in ('add', 'remove')),
  note        text,
  created_at  timestamptz not null default now(),
  unique (category_id, entity_id)
);

-- Where each alias came from; 'manual' ones are typed by an admin. Builds only ever add aliases.
alter table aliases add column if not exists source text not null default 'wikipedia';

-- Every list build, with what it changed.
create table if not exists build_runs (
  id            serial primary key,
  category_id   int  not null references categories on delete cascade,
  status        text not null default 'running' check (status in ('running', 'done', 'failed')),
  started_at    timestamptz not null default now(),
  finished_at   timestamptz,
  added         text[] not null default '{}',
  removed       text[] not null default '{}',
  total         int,
  error         text
);
create index if not exists build_runs_category on build_runs (category_id, started_at desc);
-- At most one build of a list at a time.
create unique index if not exists build_runs_one_running on build_runs (category_id) where status = 'running';
-- Each list's recipe: how the builder fills it (see app/catalog/build/recipe.py). Moved from the old seed.py.
insert into categories (slug, name, recipe) values ('music', 'Pakistani musicians & bands', '{"roots": {"Pakistani musical groups": 1, "Pakistani musicians": 2, "Pakistani singers": 2, "Pakistani qawwali singers": 0, "Pakistani rappers": 0}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('band_members', 'Members of Pakistani bands', '{"roots": {"Musicians by Pakistani band": 1}, "members_from": "music"}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('films', 'Pakistani films', '{"roots": {"Pakistani films": 3}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('television', 'Pakistani TV dramas & channels', '{"roots": {"Pakistani drama television series": 1, "Pakistani television series": 2, "Television stations in Pakistan": 1}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('tech_companies', 'Pakistani software & tech companies', '{"roots": {"Information technology companies of Pakistan": 2}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('finance_companies', 'Pakistani banks & finance companies', '{"roots": {"Financial services companies of Pakistan": 2}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('history_leaders', 'Pakistani leaders & Pakistan Movement figures', '{"roots": {"Prime ministers of Pakistan": 0, "Presidents of Pakistan": 0, "Leaders of the Pakistan Movement": 0, "Pakistan Movement activists": 0, "Governors-general of Pakistan": 0}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('history_wars', 'Wars & battles involving Pakistan', '{"roots": {"Wars involving Pakistan": 1, "Battles involving Pakistan": 1}, "keep": "pakistan|kashmir|bangladesh|indo-pak|kargil|siachen|waziristan|baloch|khyber|swat|bajaur|karachi|lahore|peshawar|quetta|islamabad|kalat|taliban|mukti bahini|razakar"}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('split_band_members', 'Members of Pakistani bands that split up', '{"members_from": "music", "bands_in": "disestablished in"}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('films_before_2010', 'Pakistani films released before 2010', '{"subset_of": "films", "in_categories": ["^Category:(1[89]\\d\\d|200\\d) films$", "Pakistani .*films|Pakistani films"]}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('mehmood_aslam_tv', 'TV shows starring Mehmood Aslam', '{"links_to": "Mehmood Aslam", "within": "television"}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('current_mnas', 'Members of the current National Assembly', '{"roots": {"Pakistani MNAs 2024–2029": 0}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('caretaker_ministers', 'Caretaker & interim federal ministers', '{"roots": {"Caretaker prime ministers of Pakistan": 0}, "cabinets": ["Jatoi caretaker government", "Mazari caretaker government", "Qureshi caretaker government", "Malik Meraj Khalid caretaker government", "Khosa caretaker government", "Mulk caretaker government", "Kakar caretaker government"], "pages": ["Mian Zahid Sarfraz", "Fateh Khan Bandial", "Omar Afridi", "Hamid Nawaz Khan", "Malik Habib", "Azam Suleman Khan", "Sarfraz Bugti", "Gohar Ejaz", "Rehm Dil Bhatti"]}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('olympic_medalists', 'Olympic medalists for Pakistan', '{"roots": {"Olympic gold medalists for Pakistan": 0, "Olympic silver medalists for Pakistan": 0, "Olympic bronze medalists for Pakistan": 0}}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('babar_dismissers', 'Bowlers who have dismissed Babar Azam (internationals)', '{"cricket": "select distinct b.dismissed_by_bowler_id, mp.team from cricket.batting_innings b join cricket.match_players mp on mp.match_id = b.match_id and mp.person_id = b.dismissed_by_bowler_id where b.name = ''Babar Azam'' and b.dismissal in (''bowled'', ''caught'', ''caught and bowled'', ''lbw'', ''stumped'', ''hit wicket'')"}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
insert into categories (slug, name, recipe) values ('pk_centuries_away', 'Pakistanis with an international century in ENG/AUS/NZ/SA since 2009', '{"cricket": "select distinct b.person_id, b.team from cricket.batting_innings b join cricket.matches m on m.id = b.match_id where b.team = ''Pakistan'' and b.runs >= 100 and m.start_date >= ''2009-01-01'' and coalesce(m.city, split_part(m.venue, '' '', 1)) in ( ''London'', ''Birmingham'', ''Manchester'', ''Nottingham'', ''Southampton'', ''Bristol'', ''Leeds'', ''Cardiff'', ''Chester-le-Street'', ''Taunton'', ''Adelaide'', ''Brisbane'', ''Hobart'', ''Melbourne'', ''Sydney'', ''Perth'', ''Canberra'', ''Auckland'', ''Christchurch'', ''Dunedin'', ''Hamilton'', ''Mount Maunganui'', ''Napier'', ''Wellington'', ''Nelson'', ''Cape Town'', ''Centurion'', ''Johannesburg'', ''Paarl'', ''Port Elizabeth'', ''Gqeberha'', ''Durban'', ''Bloemfontein'')"}'::jsonb)
  on conflict (slug) do update set name = excluded.name, recipe = excluded.recipe;
