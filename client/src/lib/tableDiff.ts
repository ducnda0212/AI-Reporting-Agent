/* So sánh hai bảng cùng bộ cột. Ghép dòng theo cột đầu khi cột đầu đủ và không trùng ở cả hai bảng, không thì theo vị trí. */
export interface TableDiff { added: string[]; removed: string[]; changed: { row: string; col: string; from: string; to: string }[] }

export function diffTables(columns: readonly string[], before: readonly string[][], after: readonly string[][]): TableDiff {
  const unique = (t: readonly string[][]): boolean => t.every((r) => r[0]?.trim()) && new Set(t.map((r) => r[0].trim())).size === t.length;
  const byFirst = unique(before) && unique(after);
  const keyed = (t: readonly string[][]): Map<string, readonly string[]> => new Map(t.map((r, i) => [byFirst ? r[0].trim() : 'Dòng ' + (i + 1), r]));
  const a = keyed(before), b = keyed(after), out: TableDiff = { added: [], removed: [], changed: [] };
  b.forEach((row, k) => {
    const old = a.get(k);
    if (!old) { out.added.push(k); return; }
    columns.forEach((col, c) => { const from = old[c] ?? '', to = row[c] ?? ''; if (from !== to) out.changed.push({ row: k, col, from, to }); });
  });
  a.forEach((_r, k) => { if (!b.has(k)) out.removed.push(k); });
  return out;
}
