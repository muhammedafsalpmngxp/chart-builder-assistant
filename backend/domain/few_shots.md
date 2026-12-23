EXAMPLES.

The SCHEMA block above is the only authority on which tables and columns exist: if an example here
ever disagrees with it, the SCHEMA block wins.

================================================================================================
OUTPUT FORMAT EXAMPLE — copy the STRUCTURE and STYLE, never the business logic.
================================================================================================
This script was written for one specific KPI specification. Its conditions, flags, thresholds,
population and column names belong to THAT specification only — never carry any of them into a
different request. What to copy is how the mandatory blocks of the CHART SQL FORMAT fit together in
a multi-step script: header and #Periods, then #Pop (clean dates, cluster / plant filter), then the
flags, then ONE final SELECT.
ONE EXCEPTION: the figures of "Due wells and backlog" in the CHART BUSINESS RULES are built with exactly
this script. For those requests COPY it word for word, from the first DECLARE to the IX_Ranked index: do
not rewrite, rename, merge or shorten any step. Change only:
- the title, and @mode, @cluster, @plant or a date when the request names one;
- for "all time" only: take out the conditions on @start_date, never change its value;
- the final SELECT. #Ranked holds only the period, the well id, the flags and `priority_rank`: for a well
  name, cluster or any other column, join #Pop ON `well_key` there. Count by `priority_rank` (the group)
  and `is_completed`, e.g. plan due is `COUNT(CASE WHEN r.priority_rank = 6 THEN 1 END)`, and use the column
  names of that section.

```sql
-- Chart 1 Tile - Actual Due Wells Completed Tile

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Pop, #Ranked;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT
    wm.well_id,
    LTRIM(RTRIM(CONVERT(NVARCHAR(50), wm.well_id))) AS well_key,
    wm.cluster_code,
    wm.well_type_id,
    NULLIF(LTRIM(RTRIM(wm.well_name)), '') AS well_name,
    wm.over_all_progress_percentages AS overall_progress,   -- overall_progress was removed from well_master (DB team, 19 Dec 2026)
    d.rig_on_date,
    d.rig_off_date,
    d.eng_completion_date,
    d.flaf_issue_date,
    d.scr_date,
    d.hoist_off_date,
    d.wellpad_handover_date,
    CASE WHEN NULLIF(LTRIM(RTRIM(CONVERT(NVARCHAR(100), wm.ipm))), '') IS NULL
           OR LTRIM(RTRIM(CONVERT(NVARCHAR(100), wm.ipm))) = N'0' THEN 1 ELSE 0 END AS ipm_blank,
    wm.kpi_miss_reason,
    -- lift_type was removed from well_master; per the DB team, the type now comes from well_type_id (well.well_type)
    (SELECT TOP (1) wt.well_type_name FROM [AlTasnimBI].[well].[well_type] wt
     WHERE wt.well_type_id = wm.well_type_id) AS lift_type,
    loc.well_location
INTO #Pop
FROM [AlTasnimBI].[well].[well_master] wm
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(wm.rig_on_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_on_date,
        NULLIF(GREATEST(TRY_CAST(wm.rig_off_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.eng_completion_date AS DATE), '1900-01-01'), '1900-01-01') AS eng_completion_date,
        NULLIF(GREATEST(TRY_CAST(wm.flaf_issue_date AS DATE), '1900-01-01'), '1900-01-01') AS flaf_issue_date,
        NULLIF(GREATEST(TRY_CAST(wm.scr_date AS DATE), '1900-01-01'), '1900-01-01') AS scr_date,
        NULLIF(GREATEST(TRY_CAST(wm.hoist_off_date AS DATE), '1900-01-01'), '1900-01-01') AS hoist_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.wellpad_handover_date AS DATE), '1900-01-01'), '1900-01-01') AS wellpad_handover_date
) d
LEFT JOIN [AlTasnimBI].[well].[well_location] loc
    ON loc.well_location_id = wm.well_location_id
WHERE d.rig_off_date IS NOT NULL
  AND d.rig_off_date <= @end_date
  AND (d.rig_off_date >= @start_date
       OR d.eng_completion_date IS NULL
       OR d.eng_completion_date >= @start_date)
  AND (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))));

CREATE CLUSTERED INDEX IX_Pop_Key ON #Pop(well_key);

SELECT
    seq, period_label, period_end, well_id, well_key,
    f_flaf, f_scr, f_date, f_issues, f_susp, is_completed,
    CASE WHEN f_flaf   = 1 THEN 1
         WHEN f_scr    = 1 THEN 2
         WHEN f_date   = 1 THEN 3
         WHEN f_issues = 1 THEN 4
         WHEN f_susp   = 1 THEN 5
         ELSE 6 END AS priority_rank
INTO #Ranked
FROM (
    SELECT
        p.seq, p.period_label, p.period_end, w.well_id, w.well_key,
        MAX(CASE WHEN fs.eligible = 1
                  AND w.flaf_issue_date IS NOT NULL
                  AND DATEDIFF(DAY, w.flaf_issue_date, w.rig_on_date) < 90
                 THEN 1 ELSE 0 END) AS f_flaf,
        MAX(CASE WHEN fs.eligible = 1
                  AND w.scr_date IS NOT NULL
                  AND DATEDIFF(DAY, w.scr_date, w.rig_on_date) < 90
                 THEN 1 ELSE 0 END) AS f_scr,
        MAX(CASE WHEN lc.latest_complete_date IS NOT NULL
                  AND ((wc.non_standard = 1
                        AND DATEADD(DAY, 80, lc.latest_complete_date) > p.period_end)
                    OR (ISNULL(wc.non_standard, 0) = 0 AND w.ipm_blank = 0
                        AND DATEADD(DAY, 4, lc.latest_complete_date) > p.period_end)
                    OR (ISNULL(wc.non_standard, 0) = 0 AND w.ipm_blank = 1 AND wc.conventional = 1
                        AND DATEADD(DAY, 2, lc.latest_complete_date) > p.period_end))
                 THEN 1 ELSE 0 END) AS f_date,
        MAX(CASE WHEN w.kpi_miss_reason LIKE '%awaiting handover%'
                   OR w.kpi_miss_reason LIKE '%awaiting manifold%'
                   OR w.kpi_miss_reason LIKE '%msv%'
                   OR w.kpi_miss_reason LIKE '%material availability%'
                   OR w.kpi_miss_reason LIKE '%rsr%'
                   OR w.kpi_miss_reason LIKE '%hoist delay%'
                   OR w.kpi_miss_reason LIKE '%scope change%'
                   OR w.kpi_miss_reason LIKE '%operation issue%'
                   OR w.kpi_miss_reason LIKE '%appraisal well%'
                   OR w.kpi_miss_reason LIKE '%technical issue%'
                   OR w.kpi_miss_reason LIKE '%MOC%'
                   OR w.kpi_miss_reason LIKE '%EMOC%'
                 THEN 1 ELSE 0 END) AS f_issues,
        MAX(CASE WHEN w.kpi_miss_reason LIKE '%Suspended%' THEN 1 ELSE 0 END) AS f_susp,
        MAX(CASE WHEN w.eng_completion_date BETWEEN @start_date AND p.period_end
                 THEN 1 ELSE 0 END) AS is_completed
    FROM #Periods p
    INNER JOIN #Pop w
        ON w.rig_off_date BETWEEN @start_date AND p.period_end
        OR (w.rig_off_date < @start_date
            AND (w.eng_completion_date IS NULL OR w.eng_completion_date >= @start_date))
    LEFT JOIN [AlTasnimBI].[well].[well_classification] wc
        ON LTRIM(RTRIM(CONVERT(NVARCHAR(50), wc.well_id))) = w.well_key
    CROSS APPLY (
        SELECT MAX(v.d) AS latest_complete_date
        FROM (VALUES (w.rig_off_date), (w.hoist_off_date), (w.wellpad_handover_date)) v(d)
    ) lc
    CROSS APPLY (
        SELECT CASE WHEN w.rig_on_date IS NOT NULL
                     AND (w.eng_completion_date IS NULL OR w.eng_completion_date > p.period_end)
                     AND (w.lift_type IS NULL OR UPPER(LTRIM(RTRIM(w.lift_type))) NOT IN ('PI', 'POLYMER INJECTION'))
                     AND (w.kpi_miss_reason IS NULL OR w.kpi_miss_reason NOT LIKE '%Scope Change%')
                     AND (w.well_name IS NULL OR w.well_name NOT LIKE '%WSW%')
                     AND (w.well_location IS NULL OR w.well_location NOT LIKE '%WSW%')
                    THEN 1 ELSE 0 END AS eligible
    ) fs
    GROUP BY p.seq, p.period_label, p.period_end, w.well_id, w.well_key
) r;

CREATE CLUSTERED INDEX IX_Ranked ON #Ranked(seq, well_id);

SELECT
    p.period_label AS [Period],
    COUNT(r.well_id) AS [Actual_Due_Wells_Completed]
FROM #Periods p
LEFT JOIN #Ranked r
    ON r.seq = p.seq
   AND r.priority_rank = 6
   AND r.is_completed = 1
GROUP BY p.seq, p.period_label
ORDER BY p.seq;
```

================================================================================================
LOGIC EXAMPLES — question -> script. Every one carries the mandatory blocks of the CHART SQL FORMAT.
A dated event (completed, rig on, rig off ...) is limited to this year even when no period is named.
With no dated event, #Periods is built but not read, and no date filter is added.
================================================================================================
De-duplicate ONLY where the SCHEMA block marks a table "⚠ MANY ROWS PER <key>". Do not add a
GROUP BY to a table that carries no such marker. well.well_master is one row per well.

Q: How many wells are there?
```sql
-- Well Count

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT COUNT(*) AS [Well_Count]
FROM [AlTasnimBI].[well].[well_master] wm
WHERE (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))));
```
-- No dated event: @start_date / @end_date / @mode are declared but not used. well_master carries
-- cluster_code, so @cluster / @plant filter it.

Q: How many wells are completed?
```sql
-- Completed Wells

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Pop;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT wm.well_id, d.eng_completion_date
INTO #Pop
FROM [AlTasnimBI].[well].[well_master] wm
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(wm.rig_off_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.eng_completion_date AS DATE), '1900-01-01'), '1900-01-01') AS eng_completion_date
) d
WHERE d.eng_completion_date BETWEEN @start_date AND @end_date
  AND d.rig_off_date IS NOT NULL
  AND wm.cluster_code IS NOT NULL
  AND (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))));

SELECT
    p.period_label   AS [Period],
    COUNT(w.well_id) AS [Completed_Wells]
FROM #Periods p
LEFT JOIN #Pop w
    ON w.eng_completion_date BETWEEN @start_date AND p.period_end
GROUP BY p.seq, p.period_label
ORDER BY p.seq;
```
-- "Completed" is a dated event (eng_completion_date), so with no period named it means this year:
-- 1 January to today. Completed also needs rig_off_date and cluster_code to be set (business rules).
-- Both dates are tested cleaned, so a 1900-01-01 placeholder never counts. The cluster condition is for
-- completed wells only: never add it to another request.

Q: How many wells are there per project?
```sql
-- Wells per Project

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT p.project_id   AS [Project_Id],
       p.project_name AS [Project_Name],
       COUNT(*)       AS [Well_Count]
FROM [AlTasnimBI].[well].[well_master] wm
JOIN [AlTasnimBI].[project].[project_mstr] p
    ON p.project_id = wm.project_id
WHERE (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))))
GROUP BY p.project_id, p.project_name
ORDER BY [Well_Count] DESC, p.project_id;
```
-- Join on the declared FK column (project_id), and select the real label column (project_name).
-- GROUP BY the KEY as well as the label: project names are NOT unique here, so grouping by name
-- alone silently merges two different projects into one row.

Q: How many wells are in each cluster?
```sql
-- Wells per Cluster

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT c.cluster_name AS [Cluster],
       COUNT(*)       AS [Well_Count]
FROM [AlTasnimBI].[well].[well_master] wm
LEFT JOIN [AlTasnimBI].[ref].[cluster] c
    ON c.cluster_code = wm.cluster_code
WHERE (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))))
GROUP BY c.cluster_name
ORDER BY [Well_Count] DESC;
```
-- Follow the FK that actually exists: cluster_code is on well.well_master and points straight at
-- ref.cluster. LEFT JOIN keeps wells not yet mapped to a cluster; they group under NULL, so the
-- total still reconciles.

Q: List 5 wells with their names and rig-on and completion dates.
```sql
-- Five Wells with Rig-On and Completion Dates

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT TOP (5)
       wm.well_id             AS [Well_Id],
       wm.well_name           AS [Well_Name],
       d.rig_on_date          AS [Rig_On_Date],
       d.eng_completion_date  AS [Completion_Date]
FROM [AlTasnimBI].[well].[well_master] wm
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(wm.rig_on_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_on_date,
        NULLIF(GREATEST(TRY_CAST(wm.eng_completion_date AS DATE), '1900-01-01'), '1900-01-01') AS eng_completion_date
) d
WHERE (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))))
ORDER BY wm.well_id;
```
-- The dates are only shown, not asked about as an event, so no date filter is added.

Q: How many wells were completed each month this year?
```sql
-- Wells Completed per Month

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'monthly';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Pop;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_start < @start_date THEN @start_date ELSE period_start END AS period_start,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_start, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @start_date, @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT wm.well_id, d.eng_completion_date
INTO #Pop
FROM [AlTasnimBI].[well].[well_master] wm
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(wm.rig_off_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.eng_completion_date AS DATE), '1900-01-01'), '1900-01-01') AS eng_completion_date
) d
WHERE d.eng_completion_date BETWEEN @start_date AND @end_date
  AND d.rig_off_date IS NOT NULL
  AND wm.cluster_code IS NOT NULL
  AND (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))));

SELECT
    p.period_label   AS [Period],
    COUNT(w.well_id) AS [Wells_Completed]
FROM #Periods p
LEFT JOIN #Pop w
    ON w.eng_completion_date BETWEEN p.period_start AND p.period_end
GROUP BY p.seq, p.period_label
ORDER BY p.seq;
```
-- A time request: the date range limits the event date (eng_completion_date) and @mode makes the
-- periods. "each month" changes ONLY the @mode default to 'monthly'; 'total' would give one row.
-- Each period counts its own wells (period_start..period_end), so period_start is kept. The
-- cluster / plant filter sits in #Pop, before the LEFT JOIN, so empty periods still show 0.

Q: Show the latest weekly progress record for each well.
```sql
-- Latest Weekly Progress per Well

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Latest;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT wp.*,
       ROW_NUMBER() OVER (PARTITION BY wp.well_id ORDER BY d.time_stamp DESC, wp.row_id DESC) AS rn
INTO #Latest
FROM [AlTasnimBI].[well].[well_progress] wp
CROSS APPLY (
    SELECT NULLIF(GREATEST(TRY_CAST(wp.time_stamp AS DATE), '1900-01-01'), '1900-01-01') AS time_stamp
) d
WHERE NULLIF(LTRIM(RTRIM(wp.well_id)), '') IS NOT NULL
  AND (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wp.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wp.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))));

SELECT l.well_id     AS [Well_Id],
       l.well_name   AS [Well_Name],
       l.week_number AS [Week_Number],
       l.over_all_progress_percentages * 100.0 AS [Overall_Progress_Percent]
FROM #Latest l
WHERE l.rn = 1
ORDER BY l.well_id;
```
-- well.well_progress has many rows per well, also several in one week, so ROW_NUMBER() by time_stamp, then
-- row_id, picks one row per well and names WHICH row was chosen, unlike MAX(). Never order by week_number:
-- it does not separate the rows of one week, and it can be NULL. "Latest" is not a date range, so the date parameters stay unused.

Q: List employees named Amal (or any variation like "whose name is Amal").
```sql
-- Employees Named Amal

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT TOP (10)
       e.id       AS [Employee_Id],
       e.emp_name AS [Employee_Name]
FROM [AlTasnimBI].[ref].[employee] e
WHERE LOWER(e.emp_name) = 'amal'
   OR LOWER(e.emp_name) LIKE 'amal %'
   OR LOWER(e.emp_name) LIKE '% amal %'
   OR LOWER(e.emp_name) LIKE '% amal'
ORDER BY e.emp_name;
```
-- ref.employee has no link to a cluster, so Block 3 is left out; Block 1 is still complete.
-- When filtering by a person's name, DO NOT use a blanket LIKE '%name%' — it matches substrings
-- (e.g. 'Jamal' when searching for 'Amal'). Use word boundaries as shown.

Q: Count of rigs
```sql
-- Rig Count

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Actual, #Plan, #RigWell, #RigHome;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_start < @start_date THEN @start_date ELSE period_start END AS period_start,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_start, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @start_date, @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT n.rig_id, n.well_key, d.rig_on_date, d.rig_off_date
INTO #Actual
FROM (
    SELECT wp.rig_id, wp.rig_on_date, wp.rig_off_date, LTRIM(RTRIM(wp.well_id)) AS well_key,
           ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(wp.well_id))
                              ORDER BY wp.time_stamp DESC, wp.row_id DESC) AS rn
    FROM [AlTasnimBI].[well].[well_progress] wp
    WHERE NULLIF(LTRIM(RTRIM(wp.well_id)), '') IS NOT NULL
      AND wp.time_stamp < DATEADD(DAY, 1, @end_date)
) n
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(n.rig_on_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_on_date,
        NULLIF(GREATEST(TRY_CAST(n.rig_off_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_off_date
) d
WHERE n.rn = 1
  AND n.rig_id IS NOT NULL
  AND d.rig_on_date IS NOT NULL;

SELECT n.rig_id, n.well_key, d.earl_start_date AS window_start,
       CASE WHEN d.earl_end_date IS NULL OR d.earl_end_date < d.earl_start_date
            THEN d.earl_start_date ELSE d.earl_end_date END AS window_end
INTO #Plan
FROM (
    SELECT ds.rig_id, ds.earl_start_date, ds.earl_end_date, LTRIM(RTRIM(ds.well_id)) AS well_key,
           ROW_NUMBER() OVER (PARTITION BY LTRIM(RTRIM(ds.well_id)), NULLIF(LTRIM(RTRIM(ds.operation_short)), '')
                              ORDER BY ds.week_number DESC, ds.load_timestamp DESC, ds.id DESC) AS rn
    FROM [AlTasnimBI].[dsq].[drilling_sequence] ds
    WHERE NULLIF(LTRIM(RTRIM(ds.well_id)), '') IS NOT NULL
) n
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(n.earl_start_date AS DATE), '1900-01-01'), '1900-01-01') AS earl_start_date,
        NULLIF(GREATEST(TRY_CAST(n.earl_end_date AS DATE), '1900-01-01'), '1900-01-01') AS earl_end_date
) d
WHERE n.rn = 1
  AND n.rig_id IS NOT NULL
  AND d.earl_start_date IS NOT NULL;

SELECT x.figure, x.seq, x.rig_id, x.well_key, x.sort_date
INTO #RigWell
FROM (
    SELECT 1 AS figure, p.seq, a.rig_id, a.well_key, a.rig_on_date AS sort_date
    FROM #Periods p
    INNER JOIN #Actual a
        ON a.rig_on_date <= p.period_end
       AND (a.rig_off_date IS NULL OR a.rig_off_date > p.period_end)
    UNION ALL
    SELECT 2, p.seq, a.rig_id, a.well_key, a.rig_on_date
    FROM #Periods p
    INNER JOIN #Actual a
        ON a.rig_on_date <= p.period_end
       AND COALESCE(a.rig_off_date, @end_date) >= p.period_start
    UNION ALL
    SELECT 3, p.seq, s.rig_id, s.well_key, s.window_start
    FROM #Periods p
    INNER JOIN #Plan s
        ON s.window_start <= p.period_end
       AND s.window_end >= p.period_start
) x;

SELECT r.figure, r.seq, r.rig_id, wm.cluster_code
INTO #RigHome
FROM (
    SELECT figure, seq, rig_id, well_key,
           ROW_NUMBER() OVER (PARTITION BY figure, seq, rig_id ORDER BY sort_date DESC, well_key DESC) AS rn
    FROM #RigWell
) r
LEFT JOIN [AlTasnimBI].[well].[well_master] wm
    ON LTRIM(RTRIM(CONVERT(NVARCHAR(100), wm.well_id))) = r.well_key
WHERE r.rn = 1;

SELECT
    p.period_label AS [Period],
    COUNT(DISTINCT CASE WHEN h.figure = 1 THEN h.rig_id END) AS [Rig_Count],
    COUNT(DISTINCT CASE WHEN h.figure = 2 THEN h.rig_id END) AS [Active_In_Period_Count],
    COUNT(DISTINCT CASE WHEN h.figure = 3 THEN h.rig_id END) AS [Assigned_Count]
FROM #Periods p
LEFT JOIN #RigHome h
    ON h.seq = p.seq
  AND (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = h.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = h.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))))
GROUP BY p.seq, p.period_label
ORDER BY p.seq;
```
-- Figures 1 to 3 of "Rigs" in the CHART BUSINESS RULES. For those requests COPY this script word for word and
-- change only the title, @mode, @cluster, @plant or a date when the request names one, and, when the request
-- names a single figure, the columns of the final SELECT.

Q: Count of rigs without the required buffer location
```sql
-- Rigs Without the Required Buffer

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Seq, #Current, #RigCheck;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);

SELECT p.seq, p.period_end, ds.rig_id, wm.well_id, wm.cluster_code,
       MIN(s.earl_start_date) AS plan_start,
       MAX(CASE WHEN s.earl_end_date IS NULL OR s.earl_end_date < s.earl_start_date
                THEN s.earl_start_date ELSE s.earl_end_date END) AS plan_end,
       MAX(CASE WHEN d.rig_on_date <= p.period_end
                 AND (d.rig_off_date IS NULL OR d.rig_off_date > p.period_end) THEN 1 ELSE 0 END) AS is_on,
       MAX(CASE WHEN d.rig_on_date IS NULL OR d.rig_on_date > p.period_end THEN 1 ELSE 0 END) AS not_reached,
       MAX(CASE WHEN wm.location_prep_progress >= 1 THEN 1 ELSE 0 END) AS loc_complete,
       MAX(d.flaf_issue_date) AS flaf_issue_date,
       MAX(d.scr_date) AS scr_date
INTO #Seq
FROM #Periods p
INNER JOIN [AlTasnimBI].[dsq].[drilling_sequence] ds
    ON ds.week_number = (SELECT MAX(l.week_number) FROM [AlTasnimBI].[dsq].[drilling_sequence] l
                         WHERE l.week_number <= p.period_end)
INNER JOIN [AlTasnimBI].[well].[well_master] wm
    ON wm.well_id = ds.well_id
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(ds.earl_start_date AS DATE), '1900-01-01'), '1900-01-01') AS earl_start_date,
        NULLIF(GREATEST(TRY_CAST(ds.earl_end_date AS DATE), '1900-01-01'), '1900-01-01') AS earl_end_date
) s
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(wm.rig_on_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_on_date,
        NULLIF(GREATEST(TRY_CAST(wm.rig_off_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.flaf_issue_date AS DATE), '1900-01-01'), '1900-01-01') AS flaf_issue_date,
        NULLIF(GREATEST(TRY_CAST(wm.scr_date AS DATE), '1900-01-01'), '1900-01-01') AS scr_date
) d
WHERE ds.rig_id IS NOT NULL
  AND s.earl_start_date IS NOT NULL
  AND wm.cluster_code IS NOT NULL
  AND ds.well_name NOT LIKE '%RIG MOVE%'
  AND ds.well_name NOT LIKE '%MAINTENANC%'
GROUP BY p.seq, p.period_end, ds.rig_id, wm.well_id, wm.cluster_code;

SELECT x.seq, x.rig_id, x.cluster_code, x.plan_start AS current_start
INTO #Current
FROM (
    SELECT s.seq, s.rig_id, s.cluster_code, s.plan_start,
           ROW_NUMBER() OVER (PARTITION BY s.seq, s.rig_id
                              ORDER BY s.plan_start DESC, s.is_on DESC, s.well_id) AS rn
    FROM #Seq s
    WHERE s.is_on = 1
       OR (s.not_reached = 1 AND s.plan_start <= s.period_end AND s.plan_end >= s.period_end)
) x
WHERE x.rn = 1;

SELECT c.seq, c.rig_id, c.cluster_code, ISNULL(nxt.complete_wells, 0) AS complete_wells
INTO #RigCheck
FROM #Current c
OUTER APPLY (
    SELECT SUM(t.loc_complete) AS complete_wells
    FROM (
        SELECT TOP (3) s.loc_complete
        FROM #Seq s
        WHERE s.seq = c.seq AND s.rig_id = c.rig_id
          AND s.not_reached = 1
          AND s.plan_start >= c.current_start
          AND (s.flaf_issue_date IS NULL OR DATEDIFF(DAY, s.flaf_issue_date, s.plan_start) >= 90)
          AND (s.scr_date IS NULL OR DATEDIFF(DAY, s.scr_date, s.plan_start) >= 60)
        ORDER BY s.plan_start, s.well_id
    ) t
) nxt;

SELECT
    p.period_label AS [Period],
    COUNT(CASE WHEN h.complete_wells < 3 THEN h.rig_id END) AS [Rigs_Without_Buffer]
FROM #Periods p
LEFT JOIN #RigCheck h
    ON h.seq = p.seq
  AND (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = h.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = h.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))))
GROUP BY p.seq, p.period_label
ORDER BY p.seq;
```
-- Figure 4 of "Rigs" in the CHART BUSINESS RULES. COPY it word for word in the same way. For a list, select the
-- rigs of #RigCheck with complete_wells < 3 and join well.rig ON rig_id for the rig number.
