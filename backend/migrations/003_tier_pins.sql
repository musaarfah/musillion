-- A hand-set tier for one answer to one question on one day: the manual pass. The same answer can be
-- Mamooli on one question and Nayab on another, today and tomorrow. Unpinned answers score by position.
create table tier_pins (
  edition    text not null,
  day        date not null,
  position   int  not null,
  entity_id  int  not null references entities on delete cascade,
  points     int  not null check (points in (10, 30, 60, 85, 100)),
  note       text,
  created_at timestamptz not null default now(),
  primary key (edition, day, position, entity_id),
  foreign key (edition, day, position) references day_questions on delete cascade
);
