/**
 * Prepare a script for pasting into SQL Server Management Studio.
 *
 * SSMS keeps #temp tables for as long as a query window is open. SQL Server checks a whole batch
 * before running any of it, so if an earlier script left a #Pop with other columns, the new script
 * fails with "Invalid column name" before its own DROP TABLE line can run, and it fails the same
 * way every time. Dropping the tables in a batch of their own (GO) clears them first.
 *
 * Only the copied text gets this. GO is an SSMS command, not T-SQL: the app and dashboards run the
 * script without it, on a fresh connection where nothing is left over.
 */
export function forSsms(script: string): string {
  const tables = new Set(Array.from(script.matchAll(/\bINTO\s+(#\w+)/gi), (m) => m[1]));
  if (tables.size === 0) return script;
  return (
    "-- Clears temp tables left in this SSMS window by an earlier script\n" +
    `DROP TABLE IF EXISTS ${[...tables].join(", ")};\nGO\n\n${script}`
  );
}
