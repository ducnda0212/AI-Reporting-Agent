/* Hai mảnh nhỏ của màn chào Trợ lý (phương án C): chữ gợi ý tự gõ trong ô hỏi và Launchpad hai hàng biểu tượng.
   Mỗi mảnh giữ state hover / gõ chữ của riêng nó, để AssistantView không phải vẽ lại cả màn mỗi 55 ms. */
import { useEffect, useState, type CSSProperties } from 'react';
import { agExamples, exTT } from '@/lib/ai';
import { displayText, fieldById } from '@/lib/cell';
import type { WkItem } from '@/lib/weekInsight';
import { rowsOf } from '@/store';
import type { AppState, Row } from '@/types';

/** Chữ mờ trong ô hỏi: gõ từng chữ, giữ một nhịp, xoá, rồi sang câu kế. Tắt animation thì chỉ hiện câu mặc định. */
export function TypedPh({ phrases, fallback }: { phrases: string[]; fallback: string }): JSX.Element {
  const [t, setT] = useState(fallback), [on, setOn] = useState(false), key = phrases.join('\n');
  useEffect(() => {
    if (typeof window === 'undefined' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || !phrases.length) { setT(fallback); setOn(false); return; }
    let i = 0, c = 0, d = 1, hold = 0;
    setOn(true);
    const tm = setInterval(() => {
      if (hold > 0) { hold--; return; }
      c += d;
      if (c >= phrases[i].length) { c = phrases[i].length; d = -1; hold = 24; }
      if (c <= 0) { d = 1; c = 0; i = (i + 1) % phrases.length; }
      setT(phrases[i].slice(0, c));
    }, 55);
    return () => clearInterval(tm);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, fallback]);
  return <span className={'ah-ph' + (on ? ' typing' : '')} aria-hidden="true">{t || ' '}</span>;
}

export interface Tile { label: string; q: string; icon: string; a: string; b: string }

const svg = (d: string): JSX.Element => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;

export const ICON = {
  alert: 'M12 4l9 16H3zM12 10v4M12 17.5v.01',
  clock: 'M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z',
  doc: 'M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  edit: 'M4 20l4-1 11-11-3-3L5 16zM14 6l3 3',
  note: 'M5 4h14v12H9l-4 4zM8 9h8M8 12h5',
  check: 'M5 12l5 5 9-10',
  spark: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM18 16l.8 2.2L21 19l-2.2.8L18 22l-.8-2.2L15 19l2.2-.8z',
  layers: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5',
  flag: 'M5 21V4M5 4h11l-2 4 2 4H5',
  plus: 'M12 8v8M8 12h8M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z',
} as const;

/** Dữ liệu chung của màn chào (màn Trợ lý toàn trang và khung Trợ lý AI bên phải): Insight tuần tính từ bảng, hai hàng biểu tượng. */
/** Hỏi nhanh: nhãn ngắn, câu gửi cho Agent, biểu tượng, hai màu (màn toàn trang vẽ gradient từ hai màu này). */
export const QUICK: [string, string, string, string, string][] = [
  ['Tóm tắt tuần', 'Tóm tắt báo cáo tuần này', ICON.doc, '#8B5CF6', '#6D28D9'],
  ['Rủi ro lớn', 'Tuần vừa rồi có dự án nào có vấn đề rủi ro lớn?', ICON.alert, '#FB7185', '#E5389B'],
  ['Vấn đề lan rộng', '3 vấn đề nào ảnh hưởng đến nhiều dự án nhất?', ICON.layers, '#8B5CF6', '#6D28D9'],
  ['Dự án mới', 'Dự án nào mới xuất hiện hoặc không còn so với tuần trước?', ICON.plus, '#38BDF8', '#6D5BE8'],
];

export function homeData(s: AppState): { rows: Row[]; items: WkItem[]; groupName: (k: string) => string; Q: string[]; D: string[]; ask: Tile[]; edit: Tile[] } {
  const rows = rowsOf(s), prioF = fieldById('prio');
  const items: WkItem[] = rows.map((r) => ({
    i: r.i, ma: r.ma, name: r.viec, tt: exTT(r, s), g: r.g, prio: prioF ? displayText(r, prioF, s).trim() : '', rui: r.ai.rui?.text || '',
    pct: r.total > 0 ? Math.round((100 * r.done) / r.total) : null,
  }));
  const groupName = (k: string): string => s.groups.find((g) => g.k === k)?.name ?? k;
  /* bốn câu hỏi nhanh theo góc nhìn PMO điều hành tuần (Khuê chốt 30/11) */
  const Q = QUICK.map((x) => x[1]), D = agExamples(null, rows).slice(0, 3);   // gợi ý chung, không theo ô đang chọn trên bảng
  const ask: Tile[] = QUICK.map(([label, q, icon, a, b]) => ({ label, q, icon, a, b }));
  const edit: Tile[] = [
    { label: 'Đổi tiến độ', q: D[0], icon: ICON.edit, a: '#E5389B', b: '#8B3DE8' },
    { label: 'Điền Note', q: D[1], icon: ICON.note, a: '#C9276D', b: '#7C3AED' },
    { label: 'Duyệt nháp', q: D[2], icon: ICON.check, a: '#34D399', b: '#3B82F6' },
    { label: 'Nhận xét PMO', q: 'Soạn nhận xét PMO ngắn cho tuần này: tình hình chung, dự án chậm và rủi ro cần chú ý', icon: ICON.spark, a: '#FF7AB6', b: '#8B5CF6' },
  ];
  return { rows, items, groupName, Q, D, ask, edit };
}

export const HINT_IDLE = 'Chạm vào một biểu tượng để hỏi nhanh, hoặc gõ câu hỏi của bạn.';

/** Dòng gợi ý + hai hàng biểu tượng. Rê chuột hoặc Tab vào biểu tượng thì dòng gợi ý hiện đúng câu sẽ hỏi. */
export function Launchpad({ ask, edit, note, noteClass, onAsk }: { ask: Tile[]; edit: Tile[]; note?: string; noteClass?: string; onAsk: (q: string) => void }): JSX.Element {
  const [hv, setHv] = useState('');
  const cols = { gridTemplateColumns: 'repeat(' + Math.max(4, ask.length, edit.length) + ', minmax(0, 1fr))' };   // hai hàng cùng số cột để biểu tượng thẳng hàng
  const n = Math.max(4, ask.length, edit.length);
  /* rê chuột / Tab vào biểu tượng: bong bóng ngay trên biểu tượng cho biết câu sẽ gửi, để người dùng quyết định có hỏi không */
  const row = (list: Tile[], off: number, label: string, verb: string): JSX.Element => (
    <ul className="ah-lps" aria-label={label} style={cols}>
      {list.map((t, i) => {
        const id = 'ah-tip-' + (i + off), on = hv === t.q, side = i === 0 ? ' l' : i === n - 1 || i === list.length - 1 ? ' r' : '';
        return (
          <li key={t.label} className="ah-lpi">
            <button type="button" className="ah-lp" data-act="askIdea" data-q={t.q} style={{ '--i': i + off } as CSSProperties} aria-describedby={id}
              onClick={() => onAsk(t.q)} onMouseEnter={() => setHv(t.q)} onMouseLeave={() => setHv('')} onFocus={() => setHv(t.q)} onBlur={() => setHv('')}>
              <span className="ah-tl" style={{ background: 'linear-gradient(145deg,' + t.a + ',' + t.b + ')' }}>{svg(t.icon)}</span>
              <span>{t.label}</span>
            </button>
            <span id={id} role="tooltip" className={'ah-tip' + side + (on ? ' on' : '')}><small>{verb}</small>{t.q}</span>
          </li>
        );
      })}
    </ul>
  );
  return (
    <>
      <div className={'ah-hint' + (noteClass ? ' ' + noteClass : '')} role="status">{note || (hv ? 'Sẽ hỏi: ' + hv : HINT_IDLE)}</div>
      <div className="ah-lb"><span>Hỏi nhanh về số liệu</span></div>
      {row(ask, 0, 'Hỏi nhanh về số liệu', 'Bấm để hỏi')}
      <div className="ah-lb r2"><span>Nhờ Agent soạn thay đổi</span><span>Chỉ hiện bản xem trước, bạn duyệt rồi mới áp dụng</span></div>
      {row(edit, ask.length, 'Nhờ Agent soạn thay đổi', 'Bấm để nhờ Agent')}
    </>
  );
}
