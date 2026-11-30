/* Số liệu cho panel "Insight tuần" ở màn chào của Trợ lý. Hàm thuần: nhận danh sách dòng đã rút gọn, trả số đếm theo
   tình trạng, nhóm, Priority, mức rủi ro và các dự án nên xem trước. Không gọi AI, không đọc store. */

export const TT_LATE = 'Chậm tiến độ';
export const TT_RISK = 'Có nguy cơ chậm';

export interface WkItem {
  i: number;
  ma: string;
  name: string;
  /** Tình trạng theo exTT: "Chậm tiến độ" / "Có nguy cơ chậm" / "Đúng tiến độ". */
  tt: string;
  /** Khóa nhóm của dòng (Row.g). */
  g: string;
  prio: string;
  rui: string;
  /** % việc đã xong; null khi dự án chưa có việc con để tính. */
  pct: number | null;
}

export interface WkBucket { k: string; label: string; n: number; late: number; risk: number; ok: number }
export type RuiLabel = 'Cao' | 'Trung bình' | 'Thấp' | 'Chưa có';
export interface WkFocus extends WkItem { gn: string }
export interface WkStats {
  n: number;
  late: number;
  risk: number;
  ok: number;
  groups: WkBucket[];
  prio: WkBucket[];
  rui: { label: RuiLabel; n: number }[];
  focus: WkFocus[];
}

const NONE = 'Chưa có';
export const RUI_ORDER: RuiLabel[] = ['Cao', 'Trung bình', 'Thấp', NONE];

export function riskLabel(v: string): RuiLabel {
  const t = (v || '').toLowerCase();
  if (/cao/.test(t)) return 'Cao';
  if (/trung/.test(t)) return 'Trung bình';
  if (/thấp|thap/.test(t)) return 'Thấp';
  return NONE;
}

const nat = (a: string, b: string): number => a.localeCompare(b, 'vi', { numeric: true });

function bump(m: Map<string, WkBucket>, k: string, label: string, tt: string): void {
  const b = m.get(k) ?? { k, label, n: 0, late: 0, risk: 0, ok: 0 };
  b.n++;
  if (tt === TT_LATE) b.late++; else if (tt === TT_RISK) b.risk++; else b.ok++;
  m.set(k, b);
}

export function weekStats(items: WkItem[], groupName: (k: string) => string, maxBuckets = 6): WkStats {
  const gs = new Map<string, WkBucket>(), ps = new Map<string, WkBucket>();
  const rui: Record<RuiLabel, number> = { Cao: 0, 'Trung bình': 0, Thấp: 0, [NONE]: 0 };
  let late = 0, risk = 0, ok = 0;
  for (const r of items) {
    if (r.tt === TT_LATE) late++; else if (r.tt === TT_RISK) risk++; else ok++;
    const gk = r.g || '(trống)';
    bump(gs, gk, groupName(r.g) || gk, r.tt);
    const p = (r.prio || '').trim() || NONE;
    bump(ps, p, p, r.tt);
    rui[riskLabel(r.rui)]++;
  }
  const groups = [...gs.values()].sort((a, b) => (b.late + b.risk) - (a.late + a.risk) || b.n - a.n || nat(a.label, b.label)).slice(0, maxBuckets);
  const prio = [...ps.values()].sort((a, b) => (a.label === NONE ? 1 : 0) - (b.label === NONE ? 1 : 0) || nat(a.label, b.label)).slice(0, maxBuckets);
  const prioRank = (p: string): string => ((p || '').trim() || '~');
  const focus: WkFocus[] = items
    .filter((r) => r.tt === TT_LATE || r.tt === TT_RISK)
    .sort((a, b) => (a.tt === TT_LATE ? 0 : 1) - (b.tt === TT_LATE ? 0 : 1) || nat(prioRank(a.prio), prioRank(b.prio)) || nat(a.ma, b.ma))
    .map((r) => ({ ...r, gn: groupName(r.g) || r.g }));
  return { n: items.length, late, risk, ok, groups, prio, rui: RUI_ORDER.map((label) => ({ label, n: rui[label] })), focus };
}
