-- Pakistan men's international cricket from Cricsheet (2002 onward), ball by ball.
-- Every match keeps its untouched source JSON in matches.raw, so nothing Cricsheet publishes is lost;
-- the other tables are the same data split out for querying.
CREATE SCHEMA IF NOT EXISTS cricket;
SET search_path = cricket;

CREATE TABLE IF NOT EXISTS people (           -- Cricsheet people register: one row per person, all teams
    id          text PRIMARY KEY,             -- Cricsheet identifier, e.g. 'a8d4b6d2'
    name        text NOT NULL,                -- e.g. 'Babar Azam'
    unique_name text,
    cricinfo_id bigint,                       -- ESPNcricinfo player id: links back to ESPN
    other_keys  jsonb                         -- cricbuzz, cricketarchive, bcci... ids
);

CREATE TABLE IF NOT EXISTS venues (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    cricinfo_id bigint
);

CREATE TABLE IF NOT EXISTS matches (
    id                 integer PRIMARY KEY,   -- Cricsheet match id (= ESPNcricinfo match id for most matches)
    revision           integer NOT NULL,      -- Cricsheet's revision; the loader reloads a match when it changes
    match_type         text NOT NULL,         -- Test | ODI | T20 (T20 = T20 international here)
    match_type_number  integer,               -- e.g. Test no. 2345
    gender             text NOT NULL,
    team_type          text NOT NULL,
    season             text,
    start_date         date NOT NULL,
    end_date           date NOT NULL,
    event_name         text,
    event_stage        text,                  -- 'Final', 'Semi Final'...
    event_match_number integer,
    event_group        text,
    venue              text NOT NULL,
    venue_id           text REFERENCES venues,
    city               text,
    team1              text NOT NULL,
    team2              text NOT NULL,
    toss_winner        text,
    toss_decision      text,
    winner             text,                  -- null for draw / tie / no result
    result             text,                  -- 'draw' | 'tie' | 'no result' (null when someone won)
    by_runs            integer,
    by_wickets         integer,
    by_innings         boolean,
    method             text,                  -- e.g. 'D/L'
    eliminator         text,                  -- tie decided by super over
    bowl_out           text,
    overs              integer,               -- scheduled overs per side
    balls_per_over     integer NOT NULL,
    player_of_match    text[],                -- people ids
    raw                jsonb NOT NULL,        -- the full Cricsheet file
    loaded_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS matches_date ON matches (start_date);

CREATE TABLE IF NOT EXISTS match_players (    -- playing XIs (plus supersubs/replacements Cricsheet lists)
    match_id  integer REFERENCES matches ON DELETE CASCADE,
    team      text NOT NULL,
    person_id text REFERENCES people,
    name      text NOT NULL,                  -- name as written in this match
    PRIMARY KEY (match_id, person_id)
);

CREATE TABLE IF NOT EXISTS match_officials (
    match_id  integer REFERENCES matches ON DELETE CASCADE,
    role      text NOT NULL,                  -- umpires | tv_umpires | match_referees | reserve_umpires
    person_id text REFERENCES people,
    name      text NOT NULL,
    PRIMARY KEY (match_id, role, name)
);

CREATE TABLE IF NOT EXISTS innings (
    match_id         integer REFERENCES matches ON DELETE CASCADE,
    innings_no       integer,                 -- 1-based, super overs included in order
    team             text NOT NULL,
    super_over       boolean NOT NULL DEFAULT false,
    declared         boolean NOT NULL DEFAULT false,
    forfeited        boolean NOT NULL DEFAULT false,
    target_runs      integer,
    target_overs     numeric,
    absent_hurt      text[],
    penalty_runs     jsonb,
    powerplays       jsonb,
    miscounted_overs jsonb,
    PRIMARY KEY (match_id, innings_no)
);

CREATE TABLE IF NOT EXISTS deliveries (
    match_id       integer,
    innings_no     integer,
    over_no        integer,                   -- 0-based, as in Cricsheet: over_no 6 = the 7th over
    ball_seq       integer,                   -- position within the over, extras included (1-based)
    legal_ball_no  integer NOT NULL,          -- legal balls bowled so far in the over: 6.2 = over_no 6, legal_ball_no 2
    batter_id      text NOT NULL REFERENCES people,
    bowler_id      text NOT NULL REFERENCES people,
    non_striker_id text NOT NULL REFERENCES people,
    runs_batter    integer NOT NULL,
    runs_extras    integer NOT NULL,
    runs_total     integer NOT NULL,
    non_boundary   boolean NOT NULL DEFAULT false,  -- a 4 that was run, not hit to the rope
    wides          integer NOT NULL DEFAULT 0,
    noballs        integer NOT NULL DEFAULT 0,
    byes           integer NOT NULL DEFAULT 0,
    legbyes        integer NOT NULL DEFAULT 0,
    penalty        integer NOT NULL DEFAULT 0,
    review         jsonb,                     -- DRS review on this ball
    replacements   jsonb,                     -- concussion subs, impact players...
    PRIMARY KEY (match_id, innings_no, over_no, ball_seq),
    FOREIGN KEY (match_id, innings_no) REFERENCES innings ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS deliveries_batter ON deliveries (batter_id);
CREATE INDEX IF NOT EXISTS deliveries_bowler ON deliveries (bowler_id);

CREATE TABLE IF NOT EXISTS wickets (
    match_id      integer,
    innings_no    integer,
    over_no       integer,
    ball_seq      integer,
    wicket_seq    integer,                    -- a ball can (rarely) carry two dismissals
    player_out_id text NOT NULL REFERENCES people,
    kind          text NOT NULL,              -- caught | bowled | lbw | run out | stumped ...
    fielders      jsonb,                      -- [{"name": ..., "id": ..., "substitute": true}]
    PRIMARY KEY (match_id, innings_no, over_no, ball_seq, wicket_seq),
    FOREIGN KEY (match_id, innings_no, over_no, ball_seq) REFERENCES deliveries ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS wickets_player ON wickets (player_out_id);

-- One row per batter per innings: the scorecard, built from the balls.
CREATE OR REPLACE VIEW batting_innings AS
WITH appeared AS (  -- non-strikers count too: run out without facing is still an innings
    SELECT match_id, innings_no, batter_id AS person_id FROM deliveries
    UNION SELECT match_id, innings_no, non_striker_id FROM deliveries
    UNION SELECT match_id, innings_no, player_out_id FROM wickets
)
SELECT a.match_id, a.innings_no, i.team, i.super_over, a.person_id, p.name,
       coalesce(sum(d.runs_batter), 0)                                       AS runs,
       count(d.*) FILTER (WHERE d.wides = 0)                                 AS balls,
       count(d.*) FILTER (WHERE d.runs_batter = 4 AND NOT d.non_boundary)    AS fours,
       count(d.*) FILTER (WHERE d.runs_batter = 6)                           AS sixes,
       w.kind                                                                AS dismissal,  -- null = not out
       wd.bowler_id                                                          AS dismissed_by_bowler_id,
       m.match_type, m.start_date, m.venue, m.city,
       CASE WHEN m.team1 = i.team THEN m.team2 ELSE m.team1 END              AS opponent
FROM appeared a
JOIN innings i USING (match_id, innings_no)
JOIN matches m ON m.id = a.match_id
JOIN people p ON p.id = a.person_id
LEFT JOIN deliveries d ON d.match_id = a.match_id AND d.innings_no = a.innings_no AND d.batter_id = a.person_id
LEFT JOIN wickets w ON w.match_id = a.match_id AND w.innings_no = a.innings_no AND w.player_out_id = a.person_id
LEFT JOIN deliveries wd ON (wd.match_id, wd.innings_no, wd.over_no, wd.ball_seq)
                         = (w.match_id, w.innings_no, w.over_no, w.ball_seq)
GROUP BY a.match_id, a.innings_no, i.team, i.super_over, a.person_id, p.name, w.kind, wd.bowler_id,
         m.match_type, m.start_date, m.venue, m.city, m.team1, m.team2;

-- One row per bowler per innings.
CREATE OR REPLACE VIEW bowling_innings AS
SELECT d.match_id, d.innings_no, d.bowler_id AS person_id, p.name,
       count(*) FILTER (WHERE d.wides = 0 AND d.noballs = 0)                  AS balls,
       sum(d.runs_total - d.byes - d.legbyes - d.penalty)                    AS runs_conceded,
       coalesce(sum(w.n), 0)                                                 AS wickets,
       count(*) FILTER (WHERE d.runs_total = 0)                              AS dots,
       sum(d.wides) AS wides, sum(d.noballs) AS noballs
FROM deliveries d
JOIN people p ON p.id = d.bowler_id
LEFT JOIN (SELECT match_id, innings_no, over_no, ball_seq, count(*) AS n FROM wickets  -- per ball, so 2 wickets don't double the ball
           WHERE kind NOT IN ('run out', 'retired hurt', 'retired out', 'obstructing the field')
           GROUP BY 1, 2, 3, 4) w USING (match_id, innings_no, over_no, ball_seq)
GROUP BY d.match_id, d.innings_no, d.bowler_id, p.name;
