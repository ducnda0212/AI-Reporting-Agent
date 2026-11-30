/* Panel "Insight tuần" ở màn chào của Trợ lý (phương án C đã chốt): donut tình trạng, rồi một biểu đồ đổi được dạng
   (cột xếp chồng theo nhóm / cột theo Priority / thanh mức rủi ro), rồi các dự án cần chú ý.
   Số liệu tính ngay trên trình duyệt từ bảng hiện tại, không gọi AI. Chỉ đọc: bấm vào một dự án mới hỏi Agent. */
import { useLayoutEffect, useMemo, useState, type CSSProperties } from 'react';
import { TT_LATE, weekStats, type RuiLabel, type WkBucket, type WkItem } from '@/lib/weekInsight';

const RED = '#D92D20', AMB = '#F5A524', GRN = '#12B76A', GREY = '#C9C4D6';
const RUI_COL: Record<RuiLabel, string> = { Cao: RED, 'Trung bình': AMB, Thấp: GRN, 'Chưa có': GREY };
const Q_LATE = 'Liệt kê các dự án chậm tiến độ và nói ngắn lý do', Q_RISK = 'Liệt kê các dự án có nguy cơ chậm';
const Q_ALL = 'Liệt kê các dự án chậm tiến độ và có nguy cơ chậm, nói ngắn lý do';
const SHOW = 3;

type Tab = 'nhom' | 'prio' | 'rui';
const TABS: [Tab, string][] = [['nhom', 'Theo nhóm'], ['prio', 'Priority'], ['rui', 'Mức rủi ro']];

/** 0 → 1 trong ~1,3 giây (chạy lại khi `key` đổi). Không chuyển động nếu người dùng tắt animation. */
function useRise(key: unknown): number {
  const [k, setK] = useState(1);
  useLayoutEffect(() => {
    if (typeof window === 'undefined' || typeof requestAnimationFrame === 'undefined' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setK(1); return; }
    let raf = 0;
    const t0 = performance.now();
    setK(0);
    const step = (t: number): void => { const p = Math.min(1, (t - t0) / 1300); setK(1 - Math.pow(1 - p, 3)); if (p < 1) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [key]);
  return k;
}

const pct = (n: number, t: number): number => (t > 0 ? (100 * n) / t : 0);

function Stack({ b, max, dir }: { b: WkBucket; max: number; dir: 'h' | 'v' }): JSX.Element {
  const size = (v: number): CSSProperties => (dir === 'h' ? { width: v + '%' } : { height: v + '%' });
  const seg = (n: number, c: string): JSX.Element | null => (n > 0 ? <i style={{ ...size(pct(n, b.n)), background: c }} /> : null);
  return <span className={'ah-stk ' + dir} style={size(pct(b.n, max))}>{seg(b.late, RED)}{seg(b.risk, AMB)}{seg(b.ok, GRN)}</span>;
}

function Bars({ list, k }: { list: WkBucket[]; k: number }): JSX.Element {
  const max = Math.max(1, ...list.map((b) => b.n));
  return (
    <ul className="ah-bars" aria-label="Số dự án theo nhóm">
      {list.map((b) => (
        <li key={b.k} title={b.label + ': ' + b.late + ' chậm, ' + b.risk + ' nguy cơ, ' + b.ok + ' đúng tiến độ'}>
          <span className="ah-bl">{b.label}</span>
          <span className="ah-bt"><Stack b={b} max={max} dir="h" /></span>
          <b>{Math.round(b.n * k)}</b>
        </li>
      ))}
    </ul>
  );
}

function Cols({ list, k }: { list: WkBucket[]; k: number }): JSX.Element {
  const max = Math.max(1, ...list.map((b) => b.n));
  return (
    <ul className="ah-cols" aria-label="Số dự án theo Priority">
      {list.map((b) => (
        <li key={b.k} title={b.label + ': ' + b.late + ' chậm, ' + b.risk + ' nguy cơ, ' + b.ok + ' đúng tiến độ'}>
          <b>{Math.round(b.n * k)}</b>
          <span className="ah-ct"><Stack b={b} max={max} dir="v" /></span>
          <span className="ah-cl">{b.label}</span>
        </li>
      ))}
    </ul>
  );
}

function Risk({ list, n, k }: { list: { label: RuiLabel; n: number }[]; n: number; k: number }): JSX.Element {
  return (
    <div className="ah-risk">
      <span className="ah-rb" role="img" aria-label={'Mức rủi ro: ' + list.map((x) => x.label + ' ' + x.n).join(', ')}>
        {list.filter((x) => x.n > 0).map((x) => <i key={x.label} style={{ width: pct(x.n, n) + '%', background: RUI_COL[x.label] }} />)}
      </span>
      <ul>
        {list.map((x) => (
          <li key={x.label}><span className="ah-dot" style={{ background: RUI_COL[x.label] }} />{x.label}<b>{Math.round(x.n * k)}</b><em>{Math.round(pct(x.n, n))}%</em></li>
        ))}
      </ul>
    </div>
  );
}

export interface WeekInsightProps {
  week: string;
  items: WkItem[];
  groupName: (k: string) => string;
  onAsk: (q: string) => void;
  /** khung Trợ lý AI hẹp bên phải: chỉ donut và "Cần chú ý", bỏ biểu đồ đổi dạng */
  compact?: boolean;
}

export function WeekInsight({ week, items, groupName, onAsk, compact = false }: WeekInsightProps): JSX.Element {
  const st = useMemo(() => weekStats(items, groupName), [items, groupName]);
  const [tab, setTab] = useState<Tab>('nhom'), [all, setAll] = useState(false);
  const k = useRise(tab + ':' + st.n);
  const N = (n: number): number => Math.round(n * k);
  if (!st.n) return <div className="asv-ie"><b>Chưa có số liệu {week.toLowerCase()}</b><p>Nhập file Jira ở màn Bảng, Insight sẽ hiện số dự án chậm, nguy cơ chậm và nhóm cần chú ý.</p></div>;
  const a = pct(st.late, st.n) * k, b = pct(st.late + st.risk, st.n) * k, c = 100 * k;
  const donut = 'conic-gradient(' + RED + ' 0 ' + a + '%,' + AMB + ' ' + a + '% ' + b + '%,' + GRN + ' ' + b + '% ' + c + '%,rgba(27,21,48,.08) ' + c + '% 100%)';
  const shown = all ? st.focus : st.focus.slice(0, SHOW);
  return (
    <div className={'ah-wk' + (compact ? ' compact' : '')}>
      <section className="ah-card ah-don" aria-label="Tình trạng tiến độ">
        <div className="ah-donut" style={{ background: donut }} role="img" aria-label={st.late + ' chậm tiến độ, ' + st.risk + ' có nguy cơ chậm, ' + st.ok + ' đúng tiến độ, trên ' + st.n + ' dự án'}>
          <div><b>{st.n}</b><small>dự án</small></div>
        </div>
        <ul className="ah-leg">
          <li><button type="button" disabled={!st.late} onClick={() => onAsk(Q_LATE)}><span className="ah-dot" style={{ background: RED }} />Chậm tiến độ <b>{N(st.late)}</b></button></li>
          <li><button type="button" disabled={!st.risk} onClick={() => onAsk(Q_RISK)}><span className="ah-dot" style={{ background: AMB }} />Nguy cơ chậm <b>{N(st.risk)}</b></button></li>
          <li><span><span className="ah-dot" style={{ background: GRN }} />Đúng tiến độ <b>{N(st.ok)}</b></span></li>
        </ul>
      </section>

      {!compact && <section className="ah-card ah-chart" aria-label="Biểu đồ theo nhóm, Priority hoặc mức rủi ro">
        <div className="ah-seg" role="tablist" aria-label="Dạng biểu đồ">
          {TABS.map(([id, t]) => <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{t}</button>)}
        </div>
        <div className="ah-cv" key={tab}>
          {tab === 'nhom' && <Bars list={st.groups} k={k} />}
          {tab === 'prio' && <Cols list={st.prio} k={k} />}
          {tab === 'rui' && <Risk list={st.rui} n={st.n} k={k} />}
        </div>
        {tab !== 'rui' && <div className="ah-key" aria-hidden="true"><span><i style={{ background: RED }} />Chậm</span><span><i style={{ background: AMB }} />Nguy cơ</span><span><i style={{ background: GRN }} />Đúng tiến độ</span></div>}
        {tab === 'rui' && <div className="ah-key"><span>Đọc từ cột Mức độ rủi ro</span></div>}
      </section>}

      <h3 className="ah-lab">Cần chú ý</h3>
      {st.focus.length === 0
        ? <p className="ah-ok">Chưa thấy dự án chậm hay có nguy cơ chậm.</p>
        : (
          <ul className="ah-prj">
            {shown.map((p) => (
              <li key={p.ma}>
                <button type="button" className="ah-pr" onClick={() => onAsk('Cho tôi biết tình hình ' + p.ma)} title={p.name}>
                  <span className="ah-pt"><span className="ah-pn"><b>{p.ma}</b> {p.name}</span><em className={p.tt === TT_LATE ? 'late' : 'risk'}>{p.tt === TT_LATE ? 'Chậm tiến độ' : 'Nguy cơ chậm'}</em></span>
                  <span className="ah-pg">{[p.gn && (/^nhóm/i.test(p.gn) ? p.gn : 'Nhóm ' + p.gn), p.prio && 'Priority ' + p.prio, p.pct !== null && 'Xong ' + p.pct + '%'].filter(Boolean).join(' · ') || 'Chưa có nhóm hay Priority'}</span>
                  {p.pct !== null && <span className="ah-pb"><i style={{ width: p.pct * k + '%' }} /></span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      {st.focus.length > SHOW && (
        <div className="ah-more">
          <button type="button" onClick={() => setAll((v) => !v)} aria-expanded={all}>{all ? 'Thu gọn danh sách' : 'Xem thêm ' + (st.focus.length - SHOW) + ' dự án'}</button>
          <button type="button" onClick={() => onAsk(Q_ALL)}>Nhờ Agent tóm tắt</button>
        </div>
      )}
      <p className="ah-foot">Số liệu tính từ bảng {week.toLowerCase()} hiện tại, không gọi AI.</p>
    </div>
  );
}
