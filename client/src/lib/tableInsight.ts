/* Insight cho bảng bất kỳ, tính tại chỗ từ chính các cột đang có: cột phân loại (đếm theo giá trị), cột số, cột ngày, ô trống. */
export type ColInsight =
  | { kind: 'group'; col: string; items: [value: string, n: number][]; empty: number }
  | { kind: 'number'; col: string; sum: number; avg: number; min: number; max: number; empty: number }
  | { kind: 'date'; col: string; first: string; last: string; empty: number };

const asNumber = (s: string): number | null => {
  let t = s.replace(/\s|%|₫|\$/g, '');
  if (/^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$/.test(t)) t = t.replace(/\./g, '').replace(',', '.');
  else if (/^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) t = t.replace(/,/g, '');
  else t = t.replace(/^([+-]?\d+),(\d+)$/, '$1.$2');
  return /^[+-]?\d+(\.\d+)?$/.test(t) ? Number(t) : null;
};
const asDay = (s: string): number | null => { const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(s.trim()); return m ? +m[3] * 10000 + +m[2] * 100 + +m[1] : null; };

export function tableInsights(columns: readonly string[], rows: readonly string[][]): ColInsight[] {
  const out: ColInsight[] = [];
  columns.forEach((col, c) => {
    const all = rows.map((r) => (r[c] ?? '').trim()), v = all.filter(Boolean), empty = all.length - v.length;
    if (!v.length) return;
    if (v.every((x) => asDay(x) !== null)) {
      const sorted = [...v].sort((a, b) => asDay(a)! - asDay(b)!);
      out.push({ kind: 'date', col, first: sorted[0], last: sorted[sorted.length - 1], empty });
      return;
    }
    const nums = v.map(asNumber);
    if (c > 0 && nums.every((n) => n !== null)) {   // cột đầu là mã / STT, không cộng
      const n = nums as number[], sum = n.reduce((a, b) => a + b, 0);
      out.push({ kind: 'number', col, sum, avg: sum / n.length, min: Math.min(...n), max: Math.max(...n), empty });
      return;
    }
    const count = new Map<string, number>();
    v.forEach((x) => count.set(x, (count.get(x) ?? 0) + 1));
    if (count.size <= 12 && count.size < v.length) out.push({ kind: 'group', col, items: [...count].sort((a, b) => b[1] - a[1]).slice(0, 6), empty });
  });
  return out.slice(0, 8);
}
