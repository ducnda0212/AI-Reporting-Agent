/* Panel Insight bên phải màn Trợ lý, dựng theo bản mô phỏng đã chốt: thanh chọn dạng, thẻ số đầu trang, rồi biểu đồ
   (donut / cột / bảng / timeline / ma trận / cột xếp chồng / cột theo tuần / dòng thời gian dự án). Một khối có thể hiện nhiều dạng một lúc (xếp dọc).
   Số liệu do server tính từ kết quả công cụ, không phải chữ AI viết. Chỉ đọc: không ghi gì vào bảng. Bấm mã dự án để mở bảng dự án (popup). */
import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { InsightBlock, InsightSlice, InsightTone, InsightView } from '@/lib/api';
import { VIEW_LABEL, pct, viewsFor, viewsOf } from '@/lib/insight';
import { isLongText, parseComments, plainText, splitIssue } from '@/lib/jiraText';

/* bảng màu chung với Insight tuần: đỏ / hổ phách / xanh lá cho tình trạng, tím - hồng - chàm cho phân loại */
const BLUE = '#4F5BE8', ORANGE = '#F5A524', RED = '#D92D20', GREEN = '#12B76A', GREY = '#B4AECB', MAG = '#C9276D';
const TONE: Record<InsightTone, string> = { ok: GREEN, warn: ORANGE, bad: RED, mute: GREY, '': '' };
const TINT: Record<InsightTone, string> = { ok: '#E1F6EA', warn: '#FEF1D8', bad: '#FDE4E1', mute: '#EEEBF5', '': '#F1ECFB' };
const CAT = ['#8B5CF6', '#E5389B', BLUE, '#38BDF8', ORANGE, '#14B8A6', RED, GREY];
const PRI_BG: Record<string, string> = { P1: RED, P2: ORANGE, P3: '#FBD76B', P4: '#DAD6F0' };
const T_RED = { background: '#FDE4E1', color: '#B42318' }, T_AMB = { background: '#FEF1D8', color: '#B54708' }, T_GRN = { background: '#E1F6EA', color: '#067647' }, T_IND = { background: '#EAF0FF', color: '#3B47C7' };
const colorOf = (t: InsightTone, i: number): string => TONE[t] || CAT[i % CAT.length];

const fold = (s: string): string => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd');

const DAY = 86400000;
const parseDate = (s: string): number | null => { const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(s); return m ? Date.UTC(+m[3], +m[2] - 1, +m[1]) : null; };
const dm = (t: number): string => { const d = new Date(t); return String(d.getUTCDate()).padStart(2, '0') + '/' + String(d.getUTCMonth() + 1).padStart(2, '0'); };
const signed = (n: number): string => (n > 0 ? '+' : n < 0 ? '−' : '') + Math.abs(n);
const CANH_BAO: Record<string, string> = { green: 'Xanh', yellow: 'Vàng', amber: 'Vàng', orange: 'Cam', red: 'Đỏ' };

export interface InsightPanelProps {
  blocks: InsightBlock[];
  /** các dạng người dùng đã chọn cho từng khối (theo vị trí khối); nhiều dạng thì xếp dọc theo thứ tự */
  picked: Record<number, InsightView[]>;
  onPick: (i: number, v: InsightView[]) => void;
  /** mã dự án có trong bảng hiện tại thì bấm được */
  known: (code: string) => boolean;
  onCode: (code: string) => void;
  /** tên dự án theo mã (từ bảng hiện tại) */
  nameOf?: (code: string) => string;
  /** tiến độ và rủi ro của một dự án trong bảng hiện tại, để dựng ma trận tiến độ × rủi ro */
  meta?: (code: string) => { tt: string; rui: string } | null;
}

interface Chip { chip: string; bg: string; fg?: string }
interface Dot { dot: string; t: string }
type Cell = string | number | Chip | Dot;
/** proj: hai ô đầu (mã, tên) gộp thành một cột "Dự án": tên đậm, mã nhỏ bên dưới. */
/** sub: ô chữ dài đưa xuống một dòng riêng dưới hàng (để cột không bị bóp hẹp); at = vị trí ô trong hàng. */
interface Tab { head: string[]; rows: Cell[][]; proj?: boolean; total?: Cell[]; sub?: { at: number; label: string }[] }
type VD = Extract<InsightBlock, { loai: 'van_de' }>['muc'];

const chip = (t: string, bg: string, fg?: string): Chip => ({ chip: t, bg, fg });
const leftChip = (d: number): Chip => (d < 0 ? chip('Quá ' + -d + ' ngày', '#FDE4E1', '#B42318') : d === 0 ? chip('Hôm nay', '#FEF1D8', '#B54708') : d <= 14 ? chip('Còn ' + d + ' ngày', '#FEF1D8', '#B54708') : chip('Còn ' + d + ' ngày', '#EAF0FF', '#3B47C7'));
const sevChip = (t: string): Chip => (fold(t).startsWith('nghiem') ? chip(t, '#FDE4E1', '#B42318') : chip(t || 'Nhỏ', '#FEF1D8', '#B54708'));
const priChip = (p: string): Chip | string => (PRI_BG[p] ? chip(p, PRI_BG[p], p === 'P1' ? '#fff' : '#251C23') : p);

const tabOf = (b: InsightBlock, nm: (c: string) => string): Tab => {
  switch (b.loai) {
    case 'phan_bo': case 'xep_hang': return { head: ['Nhóm', 'Số dự án', 'Tỉ lệ'], rows: b.muc.map((x, i) => [{ dot: colorOf(x.tone, i), t: x.nhan }, x.so, pct(x.so, b.tong) + '%']), total: ['Tổng', b.tong, '100%'] };
    case 'han': return { proj: true, head: ['Dự án', 'Hạn', 'Còn lại'], rows: b.muc.map((x) => [x.ma, x.ten, x.han, leftChip(x.con_ngay)]) };
    case 'danh_sach': {
      /* cột chữ dài (vấn đề, comment…) xuống dòng riêng dưới hàng, comment Jira bỏ mã tài khoản; cột ngắn giữ làm cột */
      const long = b.cot.filter((c) => b.hang.some((h) => isLongText(h.o[c.k]))), short = b.cot.filter((c) => !long.includes(c));
      return { proj: true, head: ['Dự án', ...short.map((c) => c.nhan)], sub: long.map((c, j) => ({ at: 2 + short.length + j, label: c.nhan })),
        rows: b.hang.map((h) => [h.ma, h.ten, ...short.map((c) => h.o[c.k] ?? ''), ...long.map((c) => plainText(h.o[c.k] ?? ''))]) };
    }
    case 'van_de': return { proj: true, head: ['Dự án', 'Mức'], sub: [{ at: 3, label: 'Nguyên nhân' }, { at: 4, label: 'Tóm tắt' }], rows: b.muc.map((x) => [x.ma, x.ten, sevChip(x.muc_do), x.nguyen_nhan, x.tom_tat]) };
    case 'uu_tien': return { proj: true, head: ['Dự án', 'Ưu tiên', 'Loại vấn đề'], sub: [{ at: 4, label: 'Hành động chuẩn' }], rows: b.muc.map((x) => [x.ma, nm(x.ma), priChip(x.priority), x.loai, x.hanh_dong]) };
    case 'xu_huong': return { head: ['Tuần', 'Có báo cáo', 'Ghi vấn đề'], rows: b.tuan.map((x) => ['Tuần ' + x.tuan, x.co_bao_cao, x.co_van_de]) };
    case 'ma_tran': return { head: ['Người', 'Dự án phụ trách', 'Trong đó có rủi ro'], rows: b.hang.map((h, i) => [h, (b.o[i]?.[0] ?? 0) + (b.o[i]?.[1] ?? 0), b.o[i]?.[0] ?? 0]) };
    case 'dien_bien': return { head: ['Tuần'], sub: [{ at: 1, label: 'Đã làm' }, { at: 2, label: 'Kế hoạch' }, { at: 3, label: 'Vấn đề' }], rows: b.tuan.map((x) => ['Tuần ' + x.tuan, x.da_lam, x.ke_hoach, x.van_de]) };
    case 'the_so': return { head: ['Chỉ số', 'Giá trị'], rows: b.the.map((x) => [x.nhan, x.gia_tri]) };
  }
};

interface BarItem { key: string; label: ReactNode; v: number; text: string; color: string }

/** Đoạn chữ dài: hiện tối đa 3 dòng, dài hơn thì có nút "Xem thêm". */
function Clamp({ text }: { text: string }): JSX.Element {
  const ref = useRef<HTMLParagraphElement>(null), [open, setOpen] = useState(false), [over, setOver] = useState(false);
  useEffect(() => { const el = ref.current; if (el && !open) setOver(el.scrollHeight > el.clientHeight + 1); }, [text, open]);
  return (
    <>
      <p ref={ref} className={'ix-clamp' + (open ? ' open' : '')}>{text}</p>
      {(over || open) && <button type="button" className="ix-more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Thu gọn' : 'Xem thêm'}</button>}
    </>
  );
}

/** Ô chữ dài trong thẻ dự án: tiêu đề cột, rồi từng comment (giờ · vai trò · người viết, nội dung) hoặc từng đoạn vấn đề (ngày, nội dung, khung Đề xuất). */
function LongField({ label, text }: { label: string; text: string }): JSX.Element {
  const cm = parseComments(text), parts = cm.length ? [] : splitIssue(text);
  return (
    <div className="ix-lf">
      <div className="ix-lfh">{label}{cm.length > 1 && <span title={cm.length + ' comment'}>{cm.length}</span>}</div>
      {cm.length > 0
        ? <ul className="ix-cm">{cm.map((x, i) => (
            <li key={i}>
              {(x.when || x.role || x.who) && <div className="ix-cmh">{x.when && <time>{x.when}</time>}{x.role && <b>{x.role}</b>}{x.who && <span>{x.who}</span>}</div>}
              {x.text && <Clamp text={x.text} />}
            </li>))}
          </ul>
        : parts.map((p, i) => (
            <div className="ix-is" key={i}>
              {p.date && <time>{p.date}</time>}
              {p.text && <Clamp text={p.text} />}
              {p.sug && <div className="ix-sg"><b>Đề xuất</b><p>{p.sug}</p></div>}
            </div>))}
    </div>
  );
}

export function InsightPanel({ blocks, picked, onPick, known, onCode, nameOf, meta }: InsightPanelProps): JSX.Element {
  const code = (c: string): ReactNode => (known(c)
    ? <button type="button" className="ix-cd" onClick={() => onCode(c)} title="Mở bảng dự án">{c}</button>
    : <span className="ix-cd off">{c}</span>);
  const nm = (c: string): string => nameOf?.(c) || '';

  const kpis = (items: { n: ReactNode; label: string; bg: string; fg?: string }[]): JSX.Element => (
    <div className="ix-kpis">{items.map((k, i) => <div key={i} className="ix-kpi" style={{ background: k.bg, color: k.fg }}><b className={typeof k.n === 'string' ? 'tx' : undefined}>{k.n}</b><span>{k.label}</span></div>)}</div>
  );

  const donut = (muc: InsightSlice[], total: number): JSX.Element => {
    let acc = 0;
    const stops = muc.map((x, i) => { const a = acc, share = total > 0 ? (100 * x.so) / total : 0; acc += share; return colorOf(x.tone, i) + ' ' + a.toFixed(2) + '% ' + acc.toFixed(2) + '%'; });
    const lead = muc.find((x) => x.tone === 'ok') ?? muc.reduce((m, x) => (x.so > m.so ? x : m), muc[0]);
    return (
      <div className="ix-dn-wrap">
        <div className="ix-dn" role="img" aria-label={'Biểu đồ donut, tổng ' + total + ' dự án'} style={{ background: 'conic-gradient(' + (stops.join(', ') || GREY + ' 0% 100%') + ')' }}>
          <div><b>{lead.so + '/' + total}</b><span>{'dự án ' + lead.nhan.toLowerCase()}</span></div>
        </div>
        <div className="ix-tiles">
          {muc.map((x, i) => (
            <div key={x.nhan + i} style={{ background: TINT[x.tone] }}>
              <span><i style={{ background: colorOf(x.tone, i) }} />{x.nhan}</span><b>{x.so}</b><small>{pct(x.so, total) + '% tổng số dự án'}</small>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const barList = (items: BarItem[]): JSX.Element => {
    const max = Math.max(1, ...items.map((x) => x.v));
    return (
      <div className="ix-bars">
        {items.map((x) => (
          <div key={x.key}>
            <div><span>{x.label}</span><b>{x.text}</b></div>
            <div className="ix-trk"><i style={{ width: Math.max(1, (100 * x.v) / max) + '%', background: x.color }} /></div>
          </div>
        ))}
      </div>
    );
  };
  const bars = (muc: InsightSlice[], total: number): JSX.Element => barList(muc.map((x, i) => ({ key: x.nhan + i, label: x.nhan, v: x.so, text: x.so + ' · ' + pct(x.so, total) + '%', color: colorOf(x.tone, i) })));

  /** Dạng cột cho các khối không có biểu đồ cột riêng: vẽ từ cùng số liệu. */
  const barsFor = (b: InsightBlock): JSX.Element | null => {
    switch (b.loai) {
      case 'han': return barList(b.muc.map((x) => ({ key: x.ma, label: <>{code(x.ma)}<small>{' ' + (x.ten || nm(x.ma))}</small></>, v: Math.abs(x.con_ngay), text: x.con_ngay < 0 ? 'Quá ' + -x.con_ngay + ' ngày' : x.con_ngay === 0 ? 'Hôm nay' : 'Còn ' + x.con_ngay + ' ngày', color: x.con_ngay < 0 ? RED : x.con_ngay <= 14 ? ORANGE : BLUE })));
      case 'van_de': {
        const g = new Map<string, number>(); b.muc.forEach((x) => { const k = x.nguyen_nhan || 'Chưa rõ nguyên nhân'; g.set(k, (g.get(k) ?? 0) + 1); });
        return barList([...g].sort((p, q) => q[1] - p[1]).map(([k, n], i) => ({ key: k, label: k, v: n, text: n + ' · ' + pct(n, b.muc.length) + '%', color: CAT[i % CAT.length] })));
      }
      case 'uu_tien': {
        const g = new Map<string, number>(); b.muc.forEach((x) => { const k = x.priority || 'Chưa xếp'; g.set(k, (g.get(k) ?? 0) + 1); });
        return barList([...g].sort((p, q) => p[0].localeCompare(q[0])).map(([k, n]) => ({ key: k, label: 'Ưu tiên ' + k, v: n, text: n + ' · ' + pct(n, b.muc.length) + '%', color: PRI_BG[k] || GREY })));
      }
      default: return null;
    }
  };

  /** Lưới nhiệt: số càng lớn ô càng đậm (màu magenta). */
  const heat = (corner: string, rowHead: ReactNode[], cols: string[], o: number[][], tips?: string[][]): JSX.Element => {
    const max = Math.max(1, ...o.flat()), tpl = 'minmax(96px,1.5fr) repeat(' + cols.length + ', minmax(52px,1fr))';
    return (
      <div className="ix-ht" role="table">
        <div className="ix-hr ix-hh" style={{ gridTemplateColumns: tpl }}><span>{corner}</span>{cols.map((c) => <span key={c}>{c}</span>)}</div>
        {rowHead.map((r, i) => (
          <div className="ix-hr" key={i} style={{ gridTemplateColumns: tpl }}>
            <b>{r}</b>
            {(o[i] ?? []).map((n, j) => <span key={j} title={tips?.[i]?.[j] || undefined} className={n ? '' : 'z'} style={n ? { background: 'rgba(139,61,232,' + (0.12 + (0.78 * n) / max).toFixed(2) + ')', color: n / max > 0.5 ? '#fff' : '#251C23' } : undefined}>{n}</span>)}
          </div>
        ))}
      </div>
    );
  };

  /** Dạng ma trận cho các khối: tiến độ × rủi ro (phân bố), nhóm hạn, tuần × loại, người × rủi ro. */
  const matrix = (b: InsightBlock): JSX.Element => {
    switch (b.loai) {
      case 'phan_bo': {
        const RK = ['Cao', 'Trung bình', 'Thấp', 'Chưa có'], rows = b.muc.filter((x) => x.ma?.length);
        if (!meta || !rows.length) return <p className="ix-note">Cần bảng dự án hiện tại để tính ma trận tiến độ × rủi ro.</p>;
        const key = (c: string): number => { const r = fold(meta(c)?.rui || ''); return r === 'cao' ? 0 : r.startsWith('trung') ? 1 : r === 'thap' ? 2 : 3; };
        const o = rows.map((x) => { const n = [0, 0, 0, 0]; (x.ma || []).forEach((c) => { n[key(c)] += 1; }); return n; });
        const cut = rows.some((x) => (x.ma?.length ?? 0) < x.so);
        return (
          <div className="ix-col">
            {heat('Tiến độ ↓ · Rủi ro →', rows.map((x) => x.nhan), RK, o, rows.map((x) => RK.map((_, j) => (x.ma || []).filter((c) => key(c) === j).join(', '))))}
            <p className="ix-note">{'Mức rủi ro lấy từ cột AC của bảng hiện tại. Rê chuột vào ô để xem mã dự án.' + (cut ? ' Mỗi nhóm chỉ tính tối đa 30 dự án đầu.' : '')}</p>
          </div>
        );
      }
      case 'han': {
        const BK: [string, (d: number) => boolean][] = [['Đã quá hạn', (d) => d < 0], ['Trong 7 ngày', (d) => d >= 0 && d <= 7], ['8 – 14 ngày', (d) => d > 7 && d <= 14], ['15 – 30 ngày', (d) => d > 14 && d <= 30], ['Trên 30 ngày', (d) => d > 30]];
        const hit = BK.map(([, f]) => b.muc.filter((x) => f(x.con_ngay)));
        return (
          <div className="ix-col">
            {heat('Khoảng thời gian', BK.map(([l]) => l), ['Số dự án'], hit.map((h) => [h.length]))}
            {BK.map(([l], i) => hit[i].length > 0 && <div className="ix-ch" key={l}><b>{l}</b><span>{hit[i].map((x) => <span key={x.ma}>{code(x.ma)}</span>)}</span></div>)}
          </div>
        );
      }
      case 'xu_huong': return heat('Tuần', b.tuan.map((x) => 'Tuần ' + x.tuan), ['Có báo cáo', 'Ghi vấn đề'], b.tuan.map((x) => [x.co_bao_cao, x.co_van_de]));
      case 'ma_tran': return heat('Người', b.hang, b.cot, b.o);
      default: return table(b);
    }
  };

  const timeline = (b: Extract<InsightBlock, { loai: 'han' }>): JSX.Element => {
    const ds = b.muc.map((x) => x.con_ngay), lo = Math.min(0, ...ds), hi = Math.max(0, ...ds), span = Math.max(1, hi - lo);
    const pos = (d: number): number => (100 * (d - lo)) / span;
    const first = b.muc[0], fromRow = first && parseDate(first.han) !== null ? (parseDate(first.han) as number) - first.con_ngay * DAY : null;
    const t0 = fromRow ?? parseDate(b.hom_nay || '') ?? Date.now();
    const ticks = [0, 1, 2, 3, 4].map((k) => dm(t0 + Math.round(lo + (span * k) / 4) * DAY));
    const soon = b.muc.filter((x) => x.con_ngay >= 0 && x.con_ngay <= 14).length, over = b.muc.filter((x) => x.con_ngay < 0).length;
    return (
      <div className="ix-col">
        {kpis([{ n: soon, label: 'đến hạn trong 14 ngày', bg: '#EAF0FF' }, { n: over, label: 'đã quá hạn', bg: '#FDE4E1', fg: '#B42318' }])}
        <div className="ix-tl">
          <div className="ix-tlax">{ticks.map((t, i) => <span key={i}>{t}</span>)}</div>
          {b.muc.map((x) => {
            const late = x.con_ngay < 0, far = x.con_ngay > 14, a = pos(0), e = pos(x.con_ngay), left = Math.min(a, e), width = Math.max(Math.abs(e - a), 3), narrow = width < 34;
            const tag = late ? 'Quá hạn ' + -x.con_ngay + ' ngày' : x.con_ngay === 0 ? 'Hôm nay' : 'Còn ' + x.con_ngay + ' ngày';
            return (
              <div className="ix-tlr" key={x.ma}>
                <div className="ix-tln">{code(x.ma)}<small title={x.ten || nm(x.ma)}>{x.ten || nm(x.ma)}</small></div>
                <div className="ix-tlt">
                  <div className="ix-tlb" style={{ left: left + '%', width: width + '%', background: late ? RED : far ? '#C7D0FF' : BLUE, color: far ? '#251C23' : '#fff' }}>{narrow ? '' : tag}</div>
                  {narrow && <span className="ix-tlo" style={left + width < 62 ? { left: left + width + 1 + '%' } : { right: 101 - left + '%' }}>{tag}</span>}
                  <i className="ix-tlnow" style={{ left: a + '%' }} />
                </div>
              </div>
            );
          })}
          <span className="ix-lg"><i />{'Hôm nay (' + dm(t0) + ')'}</span>
        </div>
        {!!b.ngay_don?.length && <p className="ix-note">{'Hạn dồn: ' + b.ngay_don.map((d) => d.ngay.slice(0, 5) + ' (' + d.ma.length + ' dự án)').join(', ')}</p>}
      </div>
    );
  };

  const weeks = (b: Extract<InsightBlock, { loai: 'xu_huong' }>, view: InsightView): JSX.Element => {
    const A = b.tuan.find((x) => x.tuan === b.tuan_a) ?? b.tuan[Math.max(0, b.tuan.length - 2)], B = b.tuan.find((x) => x.tuan === b.tuan_b) ?? b.tuan[b.tuan.length - 1];
    const max = Math.max(1, ...b.tuan.flatMap((x) => [x.co_bao_cao, x.co_van_de, x.moi ?? 0])), H = 140;
    const hasNew = b.tuan.some((x) => typeof x.moi === 'number'), appeared = b.thay_doi.xuat_hien ?? [], gone = b.thay_doi.chua_bao_cao;   // dự án mọc lên / không còn báo cáo giữa hai tuần
    const group = (title: string, ma: string[]): ReactNode => ma.length > 0 && <div className="ix-ch"><b>{title}</b><span>{ma.map((c) => <span key={c}>{code(c)}</span>)}</span></div>;
    return (
      <div className="ix-col">
        {A && B && kpis([
          { n: <span style={{ color: MAG }}>{signed(B.co_bao_cao - A.co_bao_cao)}</span>, label: 'dự án có báo cáo (' + A.co_bao_cao + ' → ' + B.co_bao_cao + ')', bg: '#F4EAFE' },
          { n: <span style={{ color: '#B54708' }}>{signed(B.co_van_de - A.co_van_de)}</span>, label: 'dự án ghi vấn đề (' + A.co_van_de + ' → ' + B.co_van_de + ')', bg: '#FEF1D8' },
          ...(hasNew ? [{ n: <span style={{ color: '#067647' }}>{'+' + appeared.length}</span>, label: 'dự án mới xuất hiện' + (gone.length ? ', ' + gone.length + ' dự án không còn báo cáo' : ''), bg: '#E1F6EA' }] : [])])}
        {hasNew && A && B && A.co_bao_cao + appeared.length - gone.length === B.co_bao_cao && (   // giải thích phép tính để không ai thắc mắc vì sao +4 mà chỉ tăng 3
          <p className="ix-eq">{'Tuần ' + B.tuan + ': ' + A.co_bao_cao + ' (tuần ' + A.tuan + ') + ' + appeared.length + ' mới xuất hiện' + (gone.length ? ' − ' + gone.length + ' không còn báo cáo' : '') + ' = ' + B.co_bao_cao + ' dự án có báo cáo'}</p>
        )}
        {view !== 'bang' && (
          <div className="ix-wk">
            <p className="ix-key"><span><i style={{ background: MAG }} />Có báo cáo</span><span><i style={{ background: ORANGE }} />Ghi vấn đề</span>{hasNew && <span><i style={{ background: GREEN }} />Mới xuất hiện</span>}</p>
            <div className={'ix-wkb' + (hasNew ? ' w3' : '')}>
              {b.tuan.map((x) => (
                <div key={x.tuan}>
                  <div><span>{x.co_bao_cao}</span><i style={{ height: Math.max(2, (H * x.co_bao_cao) / max), background: MAG }} /></div>
                  <div><span>{x.co_van_de}</span><i style={{ height: Math.max(2, (H * x.co_van_de) / max), background: ORANGE }} /></div>
                  {hasNew && <div><span>{x.moi ?? 0}</span><i style={{ height: Math.max(2, (H * (x.moi ?? 0)) / max), background: GREEN }} /></div>}
                </div>
              ))}
            </div>
            <div className="ix-wkl">{b.tuan.map((x) => <span key={x.tuan}>{'Tuần ' + x.tuan}</span>)}</div>
          </div>
        )}
        {group('Mới xuất hiện ở tuần ' + (b.tuan_b ?? ''), appeared)}{group('Mới phát sinh vấn đề', b.thay_doi.moi)}{group('Đã hết ghi vấn đề', b.thay_doi.het)}{group('Vẫn còn ghi vấn đề', b.thay_doi.con)}{group('Tuần mới chưa báo cáo', b.thay_doi.chua_bao_cao)}
      </div>
    );
  };

  const workload = (b: Extract<InsightBlock, { loai: 'ma_tran' }>): JSX.Element => {
    const rows = b.hang.map((h, i) => ({ h, risk: b.o[i]?.[0] ?? 0, rest: b.o[i]?.[1] ?? 0 })), tot = (r: { risk: number; rest: number }): number => r.risk + r.rest;
    const top = rows.reduce((m, r) => (tot(r) > tot(m) ? r : m), rows[0]), max = Math.max(1, ...rows.map(tot));
    const riskSum = rows.reduce((n, r) => n + r.risk, 0), riskPeople = rows.filter((r) => r.risk > 0).length;
    return (
      <div className="ix-col">
        {top && kpis([{ n: top.h, label: 'giữ nhiều dự án nhất (' + tot(top) + ')', bg: '#EAF0FF' }, { n: <span style={{ color: '#B54708' }}>{riskSum}</span>, label: 'dự án có rủi ro, ở ' + riskPeople + ' người', bg: '#FEF1D8' }])}
        <div className="ix-stk">
          <p className="ix-key"><span><i style={{ background: BLUE }} />Dự án phụ trách</span><span><i style={{ background: ORANGE }} />Trong đó có rủi ro</span></p>
          {rows.map((r) => (
            <div key={r.h}>
              <span title={r.h}>{r.h}</span>
              <div><div style={{ width: (100 * tot(r)) / max + '%' }}><i style={{ flex: r.rest + ' 1 0', background: BLUE }} /><i style={{ flex: r.risk + ' 1 0', background: ORANGE }} /></div></div>
              <b>{tot(r)}</b>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const risk = (b: Extract<InsightBlock, { loai: 'uu_tien' }>): JSX.Element => {
    const best = b.muc.map((x) => x.priority).filter((p) => PRI_BG[p]).sort()[0];
    const at = (i: number, u: number): typeof b.muc => b.muc.filter((x) => x.impact === i && x.urgency === u);
    return (
      <div className="ix-col">
        {kpis([{ n: b.muc.length, label: 'dự án cần xử lý theo bộ tiêu chí', bg: MAG, fg: '#fff' }, ...(best ? [{ n: best, label: 'mức ưu tiên cao nhất đang có', bg: PRI_BG[best], fg: best === 'P1' ? '#fff' : '#251C23' }] : [])])}
        <div className="ix-mx">
          <b>Ma trận tác động × độ cấp bách</b>
          <div><span className="ix-mxv">Tác động cao → thấp</span>
            <div className="ix-mxg">
              {b.luoi.map((row, r) => row.map((p, c) => {
                const here = at(4 - r, c + 1);
                return <div key={r + '-' + c} style={{ background: PRI_BG[p] || '#F1ECFB', color: p === 'P1' ? '#fff' : '#251C23' }}>{here.length ? <span className="ix-mk" title={here.map((x) => x.ma).join(', ')}>{here.length > 1 ? here.length : p}</span> : <span>{p}</span>}</div>;
              }))}
            </div></div>
          <small>Độ cấp bách thấp → cao</small>
        </div>
        {b.muc.map((x) => {
          const crit = /^C\d+/.exec(x.loai)?.[0], cb = CANH_BAO[x.canh_bao.toLowerCase()] ?? x.canh_bao;
          return (
            <div className="ix-pc" key={x.ma}>
              <div><small>{code(x.ma)}</small><b>{nm(x.ma) || x.loai}</b></div>
              <div className="ix-chips">
                {crit && <span className="ix-chip">{'Tiêu chí ' + crit}</span>}
                {x.priority && <span className="ix-chip" style={{ background: PRI_BG[x.priority] || '#F1ECFB', color: x.priority === 'P1' ? '#fff' : '#251C23' }}>{'Ưu tiên ' + x.priority}</span>}
                {cb && <span className="ix-chip">{'Cảnh báo ' + cb}</span>}
              </div>
              {x.hanh_dong && <p>{x.hanh_dong}</p>}
              {x.do_chac_chan === 'low' && <p className="ix-note">Độ chắc chắn thấp: cần PMO xác nhận.</p>}
            </div>
          );
        })}
      </div>
    );
  };

  const issues = (b: Extract<InsightBlock, { loai: 'van_de' }>): JSX.Element => {
    const sev = b.muc.filter((x) => fold(x.muc_do).startsWith('nghiem')), minor = b.muc.filter((x) => !fold(x.muc_do).startsWith('nghiem'));
    const part = (title: string, list: VD): ReactNode => list.length > 0 && (
      <div className="ix-grp"><b>{title + ' (' + list.length + ')'}</b>
        {list.map((x) => (
          <div className="ix-pc" key={x.ma}>
            <div><small>{code(x.ma)}</small><b>{x.ten || nm(x.ma)}</b></div>
            {/* chữ dài là đoạn có tiêu đề, không nhét vào chip (chip không xuống dòng được nên tràn khung) */}
            {x.nguyen_nhan && <div className="ix-why"><span>Nguyên nhân</span><Clamp text={plainText(x.nguyen_nhan)} /></div>}
            {x.tom_tat && <div className="ix-why"><span>Tóm tắt</span><Clamp text={plainText(x.tom_tat)} /></div>}
          </div>
        ))}
      </div>
    );
    return (
      <div className="ix-col">
        {kpis([{ n: b.dem?.nghiem_trong ?? sev.length, label: 'dự án có vấn đề nghiêm trọng', bg: '#FDE4E1', fg: '#B42318' }, { n: <span style={{ color: '#B54708' }}>{b.dem?.nho ?? minor.length}</span>, label: 'dự án có vấn đề nhỏ', bg: '#FEF1D8' }])}
        {!!b.nhom?.length && (
          <div className="ix-gl"><b>Vấn đề chung của nhiều dự án</b>
            <ul>{b.nhom.map((g) => (
              <li key={g.ten}>
                <span className="ix-gn" title={g.so_nghiem_trong ? g.so_nghiem_trong + ' dự án nghiêm trọng' : undefined}>{g.so_du_an}</span>
                <div><p>{g.ten}</p><small>{g.ma.join(' · ')}</small></div>
              </li>))}
            </ul>
          </div>
        )}
        {part('Nghiêm trọng', sev)}{part('Nhỏ', minor)}
      </div>
    );
  };

  /** Màu nhãn theo ý nghĩa: tiến độ / rủi ro / hạn; cột khác để màu trung tính. */
  const toneOf = (label: string, v: string): { background: string; color: string } | undefined => {
    const l = fold(label), x = fold(v);
    if (l.includes('tien do')) return x.includes('cham tien do') || x.startsWith('cham') ? T_RED : x.includes('nguy co') || x.includes('rui ro') ? T_AMB : x.includes('dung tien do') ? T_GRN : undefined;
    if (l.includes('rui ro')) return x === 'cao' ? T_RED : x.startsWith('trung') ? T_AMB : x === 'thap' ? T_GRN : undefined;
    if (l.includes('han')) return T_IND;
    return undefined;
  };
  const list = (b: Extract<InsightBlock, { loai: 'danh_sach' }>): JSX.Element => (
    <div className="ix-col">
      {b.hang.map((h) => {
        /* giá trị ngắn (tiến độ, rủi ro, hạn…) là chip; chữ dài (vấn đề, comment) là đoạn riêng có tiêu đề, không nhét vào chip */
        const vals = b.cot.filter((c) => { const v = h.o[c.k]; return v !== null && v !== undefined && String(v).trim() !== ''; });
        const short = vals.filter((c) => !isLongText(h.o[c.k])), long = vals.filter((c) => isLongText(h.o[c.k]));
        return (
          <div className="ix-pc" key={h.ma}>
            <div><small>{code(h.ma)}</small><b>{h.ten}</b></div>
            {short.length > 0 && <div className="ix-chips">{short.map((c) => <span key={c.k} className="ix-chip" style={toneOf(c.nhan, String(h.o[c.k]))} title={c.nhan}>{c.nhan + ': ' + h.o[c.k]}</span>)}</div>}
            {long.map((c) => <LongField key={c.k} label={c.nhan} text={String(h.o[c.k])} />)}
          </div>
        );
      })}
    </div>
  );

  const journey = (b: Extract<InsightBlock, { loai: 'dien_bien' }>): JSX.Element => (
    <div className="ix-col">
      <div className="ix-jh"><div><small>{code(b.ma)}</small><b>{nm(b.ma) || b.ma}</b></div></div>
      <div className="ix-jt">
        {b.tuan.map((t) => (
          <div key={t.tuan}>
            <div><i style={{ background: t.van_de ? ORANGE : BLUE }} /><span /></div>
            <div><b>{'Tuần ' + t.tuan}</b>
              {t.da_lam && <p><em style={{ color: BLUE }}>Đã làm:</em>{' ' + t.da_lam}</p>}
              {t.ke_hoach && <p><em style={{ color: '#4A3C47' }}>Kế hoạch:</em>{' ' + t.ke_hoach}</p>}
              {t.van_de && <p><em style={{ color: RED }}>Vấn đề:</em>{' ' + t.van_de}</p>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );

  /** Bảng dễ đọc: hàng cao, kẻ sọc, cột "Dự án" (tên đậm, mã nhỏ), số có thanh tỉ lệ, nhãn màu, hàng tổng khi có. */
  const table = (b: InsightBlock): JSX.Element => {
    const t = tabOf(b, nm), numCol = (j: number): boolean => t.rows.length > 0 && t.rows.every((r) => typeof r[j] === 'number');
    const colMax = (j: number): number => Math.max(1, ...t.rows.map((r) => (typeof r[j] === 'number' ? (r[j] as number) : 0)));
    const draw = (c: Cell, j: number, withBar: boolean): ReactNode => {
      if (typeof c === 'number') return <span className="ix-nb"><b>{c}</b>{withBar && <i><u style={{ width: Math.max(2, (100 * c) / colMax(j)) + '%' }} /></i>}</span>;
      if (typeof c === 'object') return 'chip' in c ? <span className="ix-tag" style={{ background: c.bg, color: c.fg }}>{c.chip}</span> : <span className="ix-dt"><i style={{ background: c.dot }} />{c.t}</span>;
      return c;
    };
    const subs = t.sub ?? [], isSub = (i: number): boolean => subs.some((x) => x.at === i);
    const main = (r: Cell[]): number[] => r.map((_, i) => i).filter((i) => !isSub(i));
    const ids = (r: Cell[]): number[] => { const m = main(r); return t.proj ? [0, ...m.slice(2)] : m; };   // vị trí ô ứng với từng cột đang hiện
    const cells = (r: Cell[], bar: boolean): ReactNode[] => ids(r).map((i, k) => {
      if (t.proj && k === 0) return <td key={0}><div className="ix-pj"><b>{(r[1] as string) || nm(r[0] as string) || (r[0] as string)}</b>{code(r[0] as string)}</div></td>;
      const c = r[i];
      const hd = fold(t.head[k] ?? ''), txt = typeof c === 'string' ? c : '', st = txt !== '' && (hd.includes('tien do') || hd.includes('rui ro')) ? toneOf(hd, txt) : undefined;
      return <td key={k} className={typeof c === 'number' ? 'n' : ''}>{st ? <span className="ix-tag" style={st}>{txt}</span> : draw(c, i, bar && numCol(i))}</td>;
    });
    const first = t.rows[0] ?? t.total ?? [], cols = ids(first);
    return (
      <div className="ix-tw"><table className="ix-tb">
        <thead><tr>{t.head.map((h, k) => <th key={k} className={k > 0 && numCol(cols[k]) ? 'n' : ''}>{h}</th>)}</tr></thead>
        {t.rows.map((r, i) => {
          const more = subs.filter((x) => String(r[x.at] ?? '').trim() !== '');
          return (
            <tbody key={i}>
              <tr>{cells(r, true)}</tr>
              {more.length > 0 && <tr className="sub"><td colSpan={t.head.length}>{more.map((x) => <p key={x.at}><em>{x.label + ':'}</em>{' ' + String(r[x.at])}</p>)}</td></tr>}
            </tbody>
          );
        })}
        {t.total && <tfoot><tr>{cells(t.total, false)}</tr></tfoot>}
      </table></div>
    );
  };

  const body = (b: InsightBlock, v: InsightView): JSX.Element => {
    if (v === 'bang' && b.loai !== 'xu_huong') return table(b);
    if (v === 'ma_tran' && b.loai !== 'uu_tien') return matrix(b);
    if (v === 'cot' && (b.loai === 'han' || b.loai === 'van_de' || b.loai === 'uu_tien')) return barsFor(b) ?? table(b);
    switch (b.loai) {
      case 'phan_bo': return v === 'cot' ? bars(b.muc, b.tong) : donut(b.muc, b.tong);
      case 'xep_hang': return bars(b.muc, b.tong);
      case 'han': return timeline(b);
      case 'xu_huong': return v === 'bang' ? <div className="ix-col">{weeks(b, v)}{table(b)}</div> : weeks(b, v);
      case 'ma_tran': return workload(b);
      case 'uu_tien': return risk(b);
      case 'van_de': return issues(b);
      case 'danh_sach': return list(b);
      case 'dien_bien': return journey(b);
      case 'the_so': return kpis(b.the.map((x) => ({ n: x.gia_tri, label: x.nhan + (x.phu ? ' · ' + x.phu : ''), bg: '#F4EAFE' })));
    }
  };

  return (
    <div className="ix-list">
      {blocks.map((b, i) => {
        const vs = viewsFor(b, picked[i]), all = viewsOf(b);
        return (
          <section className="ix-sec" key={i} aria-label={b.tieu_de}>
            {blocks.length > 1 && <h4>{b.tieu_de}</h4>}
            {all.length > 1 && (
              <div className="ix-seg" role="group" aria-label="Dạng hiển thị">
                {all.map((x) => <button key={x} type="button" className={vs.includes(x) ? 'on' : ''} aria-pressed={vs.includes(x)} onClick={() => onPick(i, [x])}>{VIEW_LABEL[x]}</button>)}
              </div>
            )}
            {vs.map((v) => (
              <div className="ix-vw" key={v}>
                {vs.length > 1 && <h5>{VIEW_LABEL[v]}</h5>}
                {body(b, v)}
              </div>
            ))}
          </section>
        );
      })}
      <p className="ix-foot">Số liệu do hệ thống tính từ bảng hiện tại, không phải AI tự viết.</p>
    </div>
  );
}
