import type { ReactNode } from "react";

const KEYWORDS =
  "ADD|ALL|AND|ANY|APPLY|AS|ASC|BETWEEN|BY|CASE|CLUSTERED|CREATE|CROSS|DATE|DECLARE|DESC|DISTINCT|DROP|ELSE|END|EXCEPT|EXISTS|FROM|FULL|GROUP|HAVING|IF|IN|INDEX|INNER|INTERSECT|INTO|IS|JOIN|LEFT|LIKE|MAXRECURSION|NOCOUNT|NONCLUSTERED|NOT|NULL|NVARCHAR|OFF|ON|OPTION|OR|ORDER|OUTER|OVER|PARTITION|RIGHT|SELECT|SET|TABLE|THEN|TOP|UNION|VALUES|VARCHAR|WHEN|WHERE|WITH";

/**
 * One pass over a T-SQL script. The order matters: a [bracketed name] is taken whole before strings
 * are looked for, because the chart titles contain apostrophes ("FLAF's pending").
 */
const TOKEN = new RegExp(
  [
    "(?<comment>--[^\\n]*|/\\*[\\s\\S]*?(?:\\*/|$))",
    "(?<name>\\[[^\\]\\n]*\\]?)",
    "(?<string>N?'(?:[^']|'')*'?)",
    "(?<variable>[@#]\\w+)",
    "(?<number>\\b\\d+(?:\\.\\d+)?\\b)",
    `(?<keyword>\\b(?:${KEYWORDS})\\b)`,
    "(?<call>\\b[A-Za-z_]\\w*(?=\\())",
  ].join("|"),
  "gi",
);

/** The script as coloured spans. Its text content stays exactly the script. */
export function highlightSql(sql: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const match of sql.matchAll(TOKEN)) {
    const kind = Object.entries(match.groups ?? {}).find(([, text]) => text !== undefined)?.[0];
    if (match.index > last) out.push(sql.slice(last, match.index));
    out.push(
      <span key={match.index} className={`sql-${kind}`}>
        {match[0]}
      </span>,
    );
    last = match.index + match[0].length;
  }
  out.push(sql.slice(last));
  return out;
}
