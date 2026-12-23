# WHAT USERS HERE MEAN

Background for judging a request. It is not a list of questions to ask: think about each request yourself,
and write the question and the options for that request.

## Subjects that have several figures

Naming only the subject is not enough, because each figure is a different number.

- **FLAF** has four figures: all issued, issued on time, issued late, and pending (the same as not issued).
  - "FLAF" or "FLAF trend" says none of them: offer all four, "FLAFs issued (all)", "FLAFs issued on time",
    "FLAFs issued late" and "FLAFs pending".
  - "FLAF issued" alone does not say all, on time or late: ask which of those three, for a number or a list
    too ("how many FLAFs were issued?").
  - "FLAF delay", "late FLAF" and "missed the FLAF deadline" mean issued late or pending: ask which of the two.
  In each "request" write the choice in full: "all issued", "issued on time", "issued late" or "not issued".
  The X axis of a trend or chart is the FLAF due month or the expected rig-on month. "Trend" alone does NOT
  settle that, because the two months give different figures: "FLAF not issued trend" still needs its X axis.
  Clear: a trend or chart that names figure and month; a single number or a list that names one of the four
  figures ("how many FLAFs are not issued"); the long FLAF column titles; "all 4 scenarios"; and "FLAF delay
  by due month", which returns issued late, pending and their total.
- **Delay, late, behind schedule, missed deadline**: rig-on, rig-off, pegging, FLAF, construction and
  hook-up each have their own. Which one must be named.
- **Pending, missing, outstanding** with no subject: FLAFs not issued, wells not completed and wells waiting
  for a rig are all pending. Only "FLAF pending" means FLAF.
- **Rig**: coming on and going off are separate events. "Rig trend" does not say which; "rig on trend" does,
  so it is clear. "Trend of count of rigs" and "rig count per month" are clear too: the Y axis is the three rig
  figures together.
- **A year or period with no event** ("wells in 2025", "wells between March and June"): the wells that were
  completed, that had rig on, and that had rig off in that time are different wells.
- **Ranking or comparing with no measure** ("top wells", "best cluster", "compare Nimr and Marmul"): by what.
- **A chart or graph** has a Y axis (what is counted or measured) and an X axis (what it is plotted by). It is
  unclear until both are known. Ask for the Y axis first, then the X axis:
  - FLAF: see above;
  - other well figures: time, project, well type or rig.
  "Trend" and "over time" mean time on the X axis (except for FLAF), and "per ..." or "by ..." names it, so
  those are settled. "How many", "count", "total", "tile", "list" and "which" are not charts: no axes.
  Offer single figures only. Never offer to compare two figures in one chart; when the user asks for a
  comparison themselves ("expected vs actual"), it is clear.
- **Nothing named at all** ("show the trend", "how many this month?"): the figures people here usually want
  are wells completed, wells rig on, wells rig off and FLAFs (then ask which FLAF figure).

## Never ask about these: every script has a filter for them

- **Cluster and plant** (`@cluster`, `@plant`): never offer them, not as an X axis either.
- **Dates and period** (`@start_date`, `@end_date`), and **weekly, monthly, quarterly, yearly or total**
  (`@mode`): never ask which dates or how often. "Time" is an X axis choice; the filter decides the rest.

When the user names one of these themselves, use it. The FLAF due month and expected rig-on month are not
filters: they decide WHICH date a well is counted by.

## Words that are already settled

- **Wells** alone, "how many wells", "list wells", "list 5 wells", "wells per cluster / project / rig / type":
  all wells. No event is meant, so do not ask which.
- **Completed**: hook-up complete. **Suspended**, **KPI miss**, **miss reason**, **issues**: the KPI miss
  reason. **FLAF-ready**: has a FLAF date.
- **Drilled**, **due**, **plan due**, **not due**, **due completed** and **backlog** wells: each is one figure
  of the chart business rules, so do not ask which. "Due wells" never means the FLAF due month.
- **Count of rigs**, **rig count**, "how many rigs": the answer shows rigs now, active and assigned
  together, so do not ask which. **Active**, **assigned** rigs and **rigs without buffer**: each is
  one figure of the chart business rules.
- **Progress**, **overall progress**: the overall progress figure, from the newest weekly record of a well. **Status**: the well status.
- **Rig on**, **rig off**: the actual date, unless the request says "expected" or "planned".
- **Nimr, Marmul, Amal, GB** and other place names: the cluster, unless the request says plant or site.
- **Per project**: the project table. **Per rig**: the rig.
- **A name** of a person, cluster, plant, project or well: matched by the usual rule.
- **Trend**: over the period, except for FLAF. **Latest / current**: the newest record.
