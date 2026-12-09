-- Checks the loaded data: psql musillion -v ON_ERROR_STOP=1 -f cricket/test.sql
SET search_path = cricket;
DO $$
DECLARE r record;
BEGIN
    -- 2017 Champions Trophy final, known scorecard
    SELECT runs, balls, fours, sixes INTO r FROM batting_innings b JOIN matches m ON m.id = b.match_id
     WHERE m.start_date = '2017-06-18' AND b.name = 'Fakhar Zaman';
    ASSERT (r.runs, r.balls, r.fours, r.sixes) = (114, 106, 12, 3), format('Fakhar: %s', r);
    SELECT balls, runs_conceded, wickets INTO r FROM bowling_innings b JOIN matches m ON m.id = b.match_id
     WHERE m.start_date = '2017-06-18' AND b.name = 'Mohammad Amir';
    ASSERT (r.balls, r.runs_conceded, r.wickets) = (36, 16, 3), format('Amir: %s', r);
    -- every innings: batters' runs + extras = total
    ASSERT NOT EXISTS (
        SELECT 1 FROM innings i
        WHERE (SELECT coalesce(sum(runs), 0) FROM batting_innings b WHERE (b.match_id, b.innings_no) = (i.match_id, i.innings_no))
            + (SELECT coalesce(sum(runs_extras), 0) FROM deliveries d WHERE (d.match_id, d.innings_no) = (i.match_id, i.innings_no))
           <> (SELECT coalesce(sum(runs_total), 0) FROM deliveries d WHERE (d.match_id, d.innings_no) = (i.match_id, i.innings_no))
    ), 'an innings does not add up';
    RAISE NOTICE 'cricket data OK';
END $$;
