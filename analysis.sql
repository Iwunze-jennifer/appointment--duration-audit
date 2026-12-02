------- Join and leave times as epoch seconds, so the two candidate duration fields can be built side by side
DROP VIEW IF EXISTS ev;
CREATE VIEW ev AS
SELECT appointment_id,
       service,
       planned_minutes,
       pattern,
       strftime('%s', clinician_join)  AS cj,
       strftime('%s', clinician_leave) AS cl,
       strftime('%s', patient_join)    AS pj,
       strftime('%s', patient_leave)   AS pl
FROM meeting_events;


------- The published field: first join to last leave, ignoring whoever is missing, which is what LEAST and GREATEST do in Postgres
DROP VIEW IF EXISTS derived;
CREATE VIEW derived AS
SELECT e.*,
       -- earliest join, skipping nulls
       CASE WHEN cj IS NULL THEN pj
            WHEN pj IS NULL THEN cj
            ELSE MIN(cj, pj) END                                   AS first_join,
       -- latest leave, skipping nulls
       CASE WHEN cl IS NULL THEN pl
            WHEN pl IS NULL THEN cl
            ELSE MAX(cl, pl) END                                   AS last_leave,
       -- the overlap, which is only defined when both parties were present
       CASE WHEN cj IS NULL OR pj IS NULL OR cl IS NULL OR pl IS NULL
            THEN NULL
            ELSE MAX(0, MIN(cl, pl) - MAX(cj, pj)) END             AS overlap_secs
FROM ev e;


------- The two measures in minutes, with a flag for whether both people were ever in the room
DROP VIEW IF EXISTS duration;
CREATE VIEW duration AS
SELECT appointment_id,
       service,
       planned_minutes,
       pattern,
       CASE WHEN cj IS NOT NULL AND pj IS NOT NULL THEN 1 ELSE 0 END AS both_present,
       ROUND((last_leave - first_join) / 60.0, 1)                    AS published_minutes,
       ROUND(overlap_secs / 60.0, 1)                                 AS together_minutes
FROM derived;


------- What the published field looks like if nobody questions it, which is the whole problem: it looks fine
DROP VIEW IF EXISTS q1_looks_fine;
CREATE VIEW q1_looks_fine AS
SELECT service,
       COUNT(*)                            AS meetings,
       ROUND(AVG(planned_minutes), 1)      AS planned_mins,
       ROUND(AVG(published_minutes), 1)    AS published_mins,
       ROUND(100.0 * AVG(published_minutes) / AVG(planned_minutes), 1)
                                           AS published_pct_of_planned
FROM duration
GROUP BY service
ORDER BY service;


------- What is actually inside the rows the field is averaged over
DROP VIEW IF EXISTS q2_what_is_in_there;
CREATE VIEW q2_what_is_in_there AS
SELECT CASE
         WHEN both_present = 0 THEN 'Only one party ever joined'
         WHEN together_minutes < 5 THEN 'Both joined, together under 5 minutes'
         ELSE 'Both joined and overlapped'
       END                                               AS row_type,
       COUNT(*)                                          AS meetings,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM duration), 1) AS pct,
       ROUND(AVG(published_minutes), 1)                  AS avg_published_mins
FROM duration
GROUP BY row_type
ORDER BY meetings DESC;


------- The published field against time the two were actually together, on the rows where both measures exist
DROP VIEW IF EXISTS q3_overstatement;
CREATE VIEW q3_overstatement AS
SELECT service,
       COUNT(*)                                                  AS meetings,
       ROUND(AVG(published_minutes), 1)                          AS published_mins,
       ROUND(AVG(together_minutes), 1)                           AS together_mins,
       ROUND(AVG(published_minutes) - AVG(together_minutes), 1)  AS overstated_by_mins,
       ROUND(100.0 * (AVG(published_minutes) - AVG(together_minutes))
             / AVG(together_minutes), 1)                         AS overstated_pct
FROM duration
WHERE both_present = 1
GROUP BY service
ORDER BY overstated_pct DESC;


------- The same comparison over everything, which is the number that would have been reported
DROP VIEW IF EXISTS q4_headline;
CREATE VIEW q4_headline AS
SELECT (SELECT COUNT(*) FROM duration)                                          AS meetings,
       (SELECT ROUND(AVG(published_minutes), 1) FROM duration)                  AS published_all_rows,
       (SELECT ROUND(AVG(published_minutes), 1) FROM duration
         WHERE both_present = 1)                                                AS published_both_present,
       (SELECT ROUND(AVG(together_minutes), 1) FROM duration
         WHERE both_present = 1)                                                AS actually_together,
       (SELECT ROUND(100.0 * SUM(CASE WHEN both_present = 0 THEN 1 ELSE 0 END)
                     / COUNT(*), 1) FROM duration)                              AS pct_rows_one_party_only;


------- How much of the gap each behaviour contributes, so the fix can be aimed at the right one
DROP VIEW IF EXISTS q5_by_pattern;
CREATE VIEW q5_by_pattern AS
SELECT pattern,
       COUNT(*)                                       AS meetings,
       ROUND(AVG(published_minutes), 1)               AS published_mins,
       CASE WHEN AVG(both_present) = 0 THEN NULL
            ELSE ROUND(AVG(together_minutes), 1) END  AS together_mins,
       ROUND(SUM(published_minutes
                 - COALESCE(together_minutes, 0)) / 60.0, 0)
                                                      AS phantom_hours
FROM duration
GROUP BY pattern
ORDER BY phantom_hours DESC;
