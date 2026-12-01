/* Chế độ Thẻ ở Bước 2: mỗi dự án là một thẻ gọn, xếp cột theo Tiến độ / Trạng thái / Rủi ro / Nhóm / PIC, sắp xếp được.
   Màu chỉ nằm ở chấm đầu cột và vài biểu tượng nhỏ (hạn gần, rủi ro, cần sửa) để bảng thẻ không rối mắt.
   Dùng đúng các dòng đang hiện của bảng (cùng bộ lọc, tìm kiếm, "dòng cần sửa"); bấm thẻ thì mở chi tiết dự án
   như bấm Mã DA. Sửa ô vẫn làm ở dạng Bảng với đủ 49 cột. */
import { type CSSProperties, useEffect, useRef } from 'react';
import { LIVE_STEP, TODAY } from '@/data/constants';
import { displayText, fieldById } from '@/lib/cell';
import { needsFix } from '@/lib/grid';
import { useAppState } from '@/store';
import { goHitClear, gridRows } from '@/store/actions/grid';
import { poOpen } from '@/store/actions/popout';
import { type CardGroup, type CardSort, setCardView, useGridMode } from '@/store/gridMode';
import type { AppState, FieldId, Row } from '@/types';

type Tone = 'ok' | 'acc' | 'wrn' | 'err' | 'mut' | '';

const GROUP_LBL: Record<CardGroup, string> = { td: 'Tiến độ', tt: 'Trạng thái', rui: 'Mức độ rủi ro', g: 'Nhóm dự án', pic: 'PIC' };
const SORT_LBL: Record<CardSort, string> = { han: 'Hạn gần nhất', han_xa: 'Hạn xa nhất', ma: 'Mã DA', ten: 'Tên công việc A–Z', pic: 'PIC A–Z' };

const txt = (r: Row, id: FieldId, s: AppState): string => displayText(r, fieldById(id)!, s);

/** Màu của một giá trị (giữ bảng màu app): đúng / xong / thấp = xanh, rủi ro = hồng, chậm / trung bình = vàng, cao / quá hạn = đỏ. */
function toneOf(v: string): Tone {
  const t = v.toLowerCase();
  if (/hủy|huỷ|tạm dừng|not tracking|trống/.test(t)) return 'mut';
  if (/cao|quá hạn/.test(t)) return 'err';
  if (/rủi ro/.test(t)) return 'acc';
  if (/late|chậm|trễ|trung bình/.test(t)) return 'wrn';
  if (/đúng|hoàn thành|xong|thấp/.test(t)) return 'ok';
  return '';
}
/** Thứ tự cột: tốt trước, đáng chú ý giữa, tạm dừng / trống cuối. */
function rank(k: string): number {
  const t = toneOf(k);
  return k === '(trống)' ? 9 : t === 'ok' ? 0 : t === 'acc' ? 1 : t === 'wrn' ? 2 : t === 'err' ? 3 : t === 'mut' ? 8 : 5;
}

/** "10/12/2026" → số ngày tính từ ngày báo cáo của kỳ đang mở (âm = quá hạn); không đọc được thì null. */
function daysLeft(v: string): number | null {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(v.trim());
  if (!m) return null;
  const d = new Date(+m[3], +m[2] - 1, +m[1]), t = TODAY;
  return Math.round((d.getTime() - new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime()) / 86400000);
}
const initials = (name: string): string => {
  const w = name.replace(/\[|\]/g, '').trim().split(/\s+/).filter(Boolean);
  return w.length ? (w.length > 1 ? w[0][0] + w[w.length - 1][0] : w[0].slice(0, 2)).toUpperCase() : '?';
};

const sv = (d: string, size = 13): JSX.Element => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
const IC_CAL = 'M8 3v3M16 3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z';
const IC_WARN = 'M12 4 2.5 20h19L12 4zM12 10v4M12 17h.01';
const IC_FIX = 'M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4';
const IC_STEP = 'M5 12h14M13 6l6 6-6 6';

function Card({ r, s, k }: { r: Row; s: AppState; k: number }): JSX.Element {
  const tt = txt(r, 'tt', s), td = txt(r, 'td', s), end = txt(r, 'end', s), pic = txt(r, 'pic', s), rui = txt(r, 'rui', s);
  const grp = s.groups.find((g) => g.k === r.g)?.name || r.g, fix = needsFix(r, s), done = /hoàn thành|hủy|huỷ/i.test(tt) || LIVE_STEP.test(txt(r, 'buoc', s));
  const left = done ? null : daysLeft(end), due: Tone = left === null ? '' : left < 0 ? 'err' : left <= 14 ? 'wrn' : '';
  const riskTone = toneOf(rui), riskOn = riskTone === 'err' || riskTone === 'wrn';
  const dueTitle = left === null ? 'Hạn ' + (end || 'chưa có') : left < 0 ? 'Quá hạn ' + -left + ' ngày' : 'Còn ' + left + ' ngày tới hạn';
  return (
    <button className={'pcard' + (s.goHit?.i === r.i ? ' gohit' : '')} data-ri={r.i} style={{ '--i': Math.min(k, 12) } as CSSProperties} onClick={() => poOpen(r.i)} title={grp} aria-label={'Mở chi tiết dự án ' + r.ma + ': ' + r.viec}>
      <span className="pc-top">
        <span className="pc-ma">{r.ma}</span>
        {end && <span className={'pc-due ' + due} title={dueTitle}>{sv(IC_CAL, 12)}{end.replace(/\/\d{4}$/, '')}</span>}
      </span>
      <span className="pc-t">{r.viec || '(chưa có tên việc)'}</span>
      <span className="pc-ft">
        <span className="pc-av" aria-hidden="true">{pic ? initials(pic) : '–'}</span>
        <span className="pc-pic">{pic || 'Chưa có PIC'}</span>
        {fix && <span className="pc-ic err" title="Dòng còn ô bắt buộc trống hoặc lỗi">{sv(IC_FIX)}</span>}
        {riskOn && <span className={'pc-ic ' + riskTone} title={'Rủi ro: ' + rui}>{sv(IC_WARN)}</span>}
        <span className="pc-st" title={'Trạng thái: ' + (tt || 'trống') + ' · Tiến độ: ' + (td || 'trống')}>{sv(IC_STEP, 11)}{tt || 'Chưa rõ'}</span>
      </span>
    </button>
  );
}

function sorter(sort: CardSort, s: AppState): (a: Row, b: Row) => number {
  const due = (r: Row): number => daysLeft(txt(r, 'end', s)) ?? Number.POSITIVE_INFINITY;
  if (sort === 'han') return (a, b) => due(a) - due(b);
  if (sort === 'han_xa') return (a, b) => { const x = due(a), y = due(b); return (y === Infinity ? -Infinity : y) - (x === Infinity ? -Infinity : x); };
  if (sort === 'ten') return (a, b) => a.viec.localeCompare(b.viec, 'vi');
  if (sort === 'pic') return (a, b) => (txt(a, 'pic', s) || '~').localeCompare(txt(b, 'pic', s) || '~', 'vi');
  return (a, b) => a.ma.localeCompare(b.ma, 'vi', { numeric: true });
}

export function CardBoard(): JSX.Element {
  const s = useAppState((x) => x), { group, sort } = useGridMode(), list = gridRows(s);
  const keyOf = (r: Row): string => (group === 'g' ? s.groups.find((g) => g.k === r.g)?.name || r.g : txt(r, group, s)) || '(trống)';
  const cols = new Map<string, Row[]>();
  list.forEach((r) => { const k = keyOf(r); cols.set(k, [...(cols.get(k) || []), r]); });
  const keys = [...cols.keys()].sort((a, b) => (group === 'g' || group === 'pic' ? 0 : rank(a) - rank(b)) || a.localeCompare(b, 'vi', { numeric: true }));
  const cmp = sorter(sort, s), wrapRef = useRef<HTMLDivElement>(null);
  /* bấm mã dự án trong câu trả lời: cuộn thẻ vào giữa màn hình, nháy nổi bật ~3 giây rồi tắt */
  useEffect(() => {
    const h = s.goHit; if (!h) return;
    const el = wrapRef.current?.querySelector<HTMLElement>('[data-ri="' + h.i + '"]');
    if (el) el.scrollIntoView({ block: 'center', inline: 'center', behavior: typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    setTimeout(() => goHitClear(h), 3200);
  }, [s.goHit]);
  return (
    <div className="cbwrap" ref={wrapRef}>
      <div className="cb-bar">
        <label className="cb-ctl"><span>Chia cột theo</span>
          <select className="sel" value={group} onChange={(e) => setCardView({ group: e.target.value as CardGroup })}>
            {(Object.keys(GROUP_LBL) as CardGroup[]).map((k) => <option key={k} value={k}>{GROUP_LBL[k]}</option>)}
          </select></label>
        <label className="cb-ctl"><span>Sắp xếp</span>
          <select className="sel" value={sort} onChange={(e) => setCardView({ sort: e.target.value as CardSort })}>
            {(Object.keys(SORT_LBL) as CardSort[]).map((k) => <option key={k} value={k}>{SORT_LBL[k]}</option>)}
          </select></label>
        <span className="cb-n">{list.length + ' dự án · bấm thẻ để xem chi tiết'}</span>
      </div>
      {list.length ? (
        <div className="cboard" aria-label={'Dự án dạng thẻ, chia theo ' + GROUP_LBL[group].toLowerCase()}>
          {keys.map((k, ci) => {
            const rs = [...cols.get(k)!].sort(cmp), tone = group === 'g' || group === 'pic' ? '' : toneOf(k);
            return (
              <section key={group + k} className="ccol" style={{ '--c': Math.min(ci, 8) } as CSSProperties} aria-label={k}>
                <h3 className="ccol-h"><i className={'cdot ' + tone} aria-hidden="true" /><span title={k}>{k}</span><em>{rs.length}</em></h3>
                <div className="ccol-b">{rs.map((r, i) => <Card key={r.i} r={r} s={s} k={i} />)}</div>
              </section>
            );
          })}
        </div>
      ) : <p className="cb-empty">Không có dự án nào khớp bộ lọc.</p>}
    </div>
  );
}
