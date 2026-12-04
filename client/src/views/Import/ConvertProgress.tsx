/* Màn "AI đang nối cột" (H29). Máy chủ báo THẬT từng bước và từng cặp "cột mẫu <- cột nguồn" ngay khi quyết xong (analyze/stream).
   Trái: hai bảng nối nhau sát nhau, dưới là một dòng trạng thái ngắn. Phải: ô "AI đang đọc cột", số đếm và các bước ghi chung chung.
   Các cặp có thể đến dồn một lúc, nên giao diện nhả từng cặp một cho dễ theo dõi. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { ConvAnalysis, ConvEvent } from '@/lib/convert';
import type { ParsedFile } from '@/lib/xlsx';

export interface ProgressTable { name: string; heads: string[]; rows: number; cols: number; examples: Record<string, string> }
type Match = Extract<ConvEvent, { e: 'match' }>;

/** Dòng tiêu đề (trong 6 dòng đầu, dòng nhiều ô có chữ nhất) và một ví dụ đầu tiên của mỗi cột, đọc từ bản xem trước ở trình duyệt. */
export function tableOf(name: string, parsed: ParsedFile | 'loading' | 'err' | null, sheet: number): ProgressTable {
  const empty: ProgressTable = { name, heads: [], rows: 0, cols: 0, examples: {} };
  if (!parsed || parsed === 'loading' || parsed === 'err') return empty;
  const sh = parsed.sheets[Math.max(0, Math.min(sheet < 0 ? 0 : sheet, parsed.sheets.length - 1))];
  if (!sh || !sh.rows.length) return empty;
  const fill = (r: string[]): number => r.filter((c) => String(c ?? '').trim()).length;
  const top = sh.rows.slice(0, 6);
  const best = Math.max(...top.map(fill));
  const hi = Math.max(0, top.findIndex((r) => fill(r) >= Math.max(1, best * 0.6)));
  const heads = sh.rows[hi].map((c) => String(c ?? '').trim());
  const examples: Record<string, string> = {};
  heads.forEach((h, j) => {
    if (!h) return;
    const v = sh.rows.slice(hi + 1, hi + 12).map((r) => String(r[j] ?? '').trim()).find(Boolean);
    if (v) examples[h] = v;
  });
  return { name, heads: heads.filter(Boolean), rows: sh.nData, cols: sh.nCols, examples };
}

/** Máy chủ cũ chưa có luồng tiến độ: dựng các cặp nối từ kết quả cuối để màn này vẫn hiện được từng dòng. */
export function matchesOf(events: ConvEvent[], result: ConvAnalysis | null): Match[] {
  const raw = events.filter((e): e is Match => e.e === 'match');
  // AI tự kiểm sửa một cột thì máy chủ báo lại cặp nối đó: giữ vị trí cũ, lấy cách nối mới
  const last = new Map(raw.map((e) => [e.target, e]));
  const m = raw.filter((e, i) => raw.findIndex((x) => x.target === e.target) === i).map((e) => last.get(e.target)!);
  if (m.length || !result) return m;
  return result.proposals.map((p) => ({ e: 'match' as const, target: p.target, sources: p.sources?.length ? p.sources : p.source ? [p.source] : [], level: p.level as Match['level'], score: p.score,
    how: p.transform.kind === 'copy' ? 'lấy nguyên giá trị' : p.transform.kind, kind: p.transform.kind, convention: !!p.convention, reason: p.reason }));
}

const STEPS = ['Đọc hai file', 'Tìm hiểu các cột', 'So với mẫu', 'AI nối cột', 'Kiểm tra lại'];
const PAGE = 8;  // số cột mẫu hiện trên hai bảng cùng lúc (hết trang thì sang trang kế)

export function ConvertProgress({ src, tpl, events, result, onFinished }: { src: ProgressTable; tpl: ProgressTable; events: ConvEvent[]; result: ConvAnalysis | null; onFinished?: () => void }): JSX.Element {
  const all = useMemo(() => matchesOf(events, result), [events, result]);
  // nhả từng cặp: đến dồn thì nhanh hơn một chút, nhưng vẫn thấy từng cặp
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (shown >= all.length) return;
    const id = window.setTimeout(() => setShown((n) => n + 1), all.length - shown > 24 ? 55 : 130);
    return () => window.clearTimeout(id);
  }, [shown, all.length]);
  const drained = shown >= all.length;

  const fin = useRef(false);
  useEffect(() => {
    if (!result || !drained || fin.current) return;
    const id = window.setTimeout(() => { fin.current = true; onFinished?.(); }, 1100);
    return () => window.clearTimeout(id);
  }, [result, drained, onFinished]);

  const steps = events.filter((e): e is Extract<ConvEvent, { e: 'step' }> => e.e === 'step');
  const started = steps.filter((e) => e.status === 'start').map((e) => e.i);
  const aiOn = steps.find((e) => e.status === 'start' && e.i === 3)?.ai;
  const aiEvents = events.filter((e): e is Extract<ConvEvent, { e: 'ai' }> => e.e === 'ai');
  const understanding = aiEvents.length > 0 && aiEvents[aiEvents.length - 1].phase === 'hieu_cot';  // AI pha 1: đọc hiểu nghĩa từng cột
  const checking = !result && aiEvents.length > 0 && aiEvents[aiEvents.length - 1].phase === 'tu_kiem';  // AI đọc lại kết quả thật để bắt chỗ sai nghĩa
  const cur = result && drained ? 5 : Math.min(drained ? 4 : 3, started.length ? Math.max(...started) : 0);  // còn đang nhả các cặp nối thì vẫn là bước "AI nối cột"
  const total = result?.template_columns.length ?? (events.find((e): e is Extract<ConvEvent, { e: 'ai' }> => e.e === 'ai')?.total) ?? tpl.cols;
  const visible = all.slice(0, shown);
  const nOk = visible.filter((m) => m.level === 'ok').length, nWn = visible.filter((m) => m.level === 'wn').length, nBd = visible.filter((m) => m.level === 'bd').length;
  const waitingAi = cur === 3 && drained && !result;
  const finished = !!result && drained;

  const title = finished ? 'Xong' : checking ? 'AI đang tự kiểm kết quả' : cur === 3 && started.includes(3) && aiOn === false ? 'Đang nối cột' : cur === 3 && understanding ? 'AI đang tìm hiểu các cột' : STEPS[cur];
  const detail = finished ? `AI tự nối ${nOk} cột${nWn + nBd ? `, ${nWn + nBd} chỗ cần bạn xem` : ''}.`
    : checking ? 'AI đọc lại vài dòng kết quả của mỗi cột để bắt chỗ sai nghĩa và tự sửa.'
    : cur === 0 ? 'Đang mở file dữ liệu và mẫu báo cáo.'
    : cur === 1 ? 'Xem mỗi cột chứa loại dữ liệu gì.'
    : cur === 2 ? 'Đối chiếu với các cột của mẫu.'
    : cur === 3 && understanding ? 'AI đọc vài giá trị để hiểu mỗi cột nói gì.'
    : waitingAi ? 'Còn vài cột nữa, file lớn thì lâu hơn.' : 'Mỗi cột mẫu được nối với cột hợp nhất.';
  const nowLine = finished ? 'Xong, mở bảng duyệt…' : checking ? 'AI đang soát lại kết quả…' : cur === 0 ? 'Đang đọc file…' : cur === 1 ? 'Đang tìm hiểu các cột…' : cur === 2 ? 'Đang so với mẫu…'
    : understanding && !visible.length ? 'AI đang hiểu nghĩa các cột…' : visible.length ? `Đã nối ${visible[visible.length - 1].target}` : waitingAi ? 'AI đang đọc các cột còn lại…' : cur === 4 ? 'Đang kiểm tra lại…' : 'AI đang nối cột…';

  // hai bảng, mỗi trang PAGE cột mẫu. Trước khi có cặp nối: AI quét các cột nguồn (vệt sáng chạy xuống, từng cột sáng lên).
  // Khi có cặp nối: cột nguồn sắp được nối sáng lên, rồi đường nối kéo sang cột mẫu; đường đứt = chưa chắc. Hết trang thì sang trang kế.
  const scanning = !all.length || cur < 3;
  const [tick, setTick] = useState(0);
  useEffect(() => { if (!scanning) return; const id = window.setInterval(() => setTick((n) => n + 1), 420); return () => window.clearInterval(id); }, [scanning]);
  const pageStart = Math.floor(Math.max(shown - 1, 0) / PAGE) * PAGE;
  const pageAll = all.slice(pageStart, pageStart + PAGE);          // cặp của trang này (kể cả chưa nhả)
  const win = visible.slice(pageStart);                            // cặp đã nhả của trang này
  const srcHeads = src.heads.length ? src.heads : [];
  const left = scanning ? srcHeads.slice(0, PAGE) : [...new Set([...pageAll.flatMap((m) => m.sources), ...srcHeads])].slice(0, Math.max(PAGE - 1, new Set(pageAll.flatMap((m) => m.sources)).size));
  const rightNames = Array.from({ length: PAGE }, (_x, i) => (pageAll[i]?.target ?? (scanning ? tpl.heads[i] : tpl.heads[pageStart + i]) ?? ''));
  const nextSrc = new Set(pageAll[win.length]?.sources ?? []);     // cột nguồn của cặp sắp được nối
  const wkey = pageStart + ':' + win.map((m) => m.target).join('|');
  const boardRef = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState<{ k: string; d: string; lv: string }[]>([]);
  useLayoutEffect(() => {
    const root = boardRef.current;
    if (!root) return;
    const m = root.getBoundingClientRect(), out: { k: string; d: string; lv: string }[] = [];
    win.forEach((x, i) => {
      if (x.level === 'bd') return;
      const b = root.querySelector(`[data-t="${i}"]`)?.getBoundingClientRect();
      x.sources.forEach((sname) => {
        const j = left.indexOf(sname);
        const a = j < 0 ? null : root.querySelector(`[data-s="${j}"]`)?.getBoundingClientRect();
        if (!a || !b) return;
        const x1 = a.right - m.left, y1 = a.top + a.height / 2 - m.top, x2 = b.left - m.left, y2 = b.top + b.height / 2 - m.top, mx = (x1 + x2) / 2;
        out.push({ k: pageStart + x.target + '>' + sname, d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`, lv: x.level });
      });
    });
    setLines(out);
  }, [wkey, scanning]); // eslint-disable-line react-hooks/exhaustive-deps

  const readName = finished ? '' : scanning ? left[tick % Math.max(left.length, 1)] ?? '' : [...nextSrc][0] ?? '';
  const nextM = pageAll[win.length];
  const readSample = readName ? src.examples[readName] ?? '' : '';
  const readNote = finished ? 'Mở bảng duyệt để xem các chỗ AI chưa chắc.' : !readName ? 'Đang chờ tiêu đề cột…' : nextM && !scanning ? `Sẽ điền vào: ${nextM.target}` : 'AI đang tìm hiểu cột này.';
  const nWait = Math.max(0, total - nOk - nWn - nBd);
  const pct = finished ? 100 : cur < 3 ? (cur / 5) * 100 + 6 : Math.min(96, 60 + (total ? (shown / total) * 36 : 0));
  return (
    <div className="cp" role="status" aria-live="polite">
      <div className={'cp-head' + (finished ? ' done' : '')}>
        <span className="cp-spin" aria-hidden="true" />
        <b>{title}</b><p>{detail}</p><em>{`${Math.round(pct)}%`}</em>
      </div>
      <div className="cp-bar" aria-hidden="true"><i style={{ width: `${pct}%` }} /></div>
      <div className="cp-grid">
        <div className="cp-main">
          <div className="cp-map" ref={boardRef}>
            <svg aria-hidden="true">{lines.map((l) => <path key={l.k} d={l.d} className={'cp-ln ' + l.lv} pathLength={1} />)}</svg>
            <div className="cp-col" key={'l' + pageStart}>
              <h4>File dữ liệu</h4>
              {scanning && <div className="cp-scan" aria-hidden="true" />}
              {left.map((h, i) => {
                const used = win.some((m) => m.sources.includes(h));
                const read = scanning ? tick % Math.max(left.length, 1) === i : nextSrc.has(h) && !used;
                return <div key={h} data-s={i} className={'cp-cell' + (used ? ' ok' : '') + (read ? ' read' : '')} title={h}>{h}</div>;
              })}
              {!left.length && <div className="cp-cell dim">Đang đọc tiêu đề…</div>}
            </div>
            <div className="cp-col" key={'r' + pageStart}>
              <h4>Mẫu báo cáo</h4>
              {rightNames.map((name, i) => {
                const m = win[i];
                if (!name) return null;
                return (
                  <div key={name + i} data-t={i} className={'cp-cell' + (m ? ' ' + m.level : !scanning ? ' q' : '')} title={name + (m?.reason ? ' · ' + m.reason : '')}>
                    {name}{m && m.level !== 'bd' && <em>{Math.round(m.score * 100)}%</em>}
                  </div>
                );
              })}
              {!rightNames.some(Boolean) && <div className="cp-cell dim">Đang đọc tiêu đề…</div>}
            </div>
          </div>
          <div className="cp-now" aria-hidden="true"><i /><span key={nowLine}>{nowLine}</span></div>
        </div>
        <div className="cp-side">
          <div className="cp-read">
            <span className="cp-rh"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4 4" /></svg>AI đang đọc cột</span>
            <b key={readName}>{readName || (finished ? 'Đã đọc xong' : '…')}</b>
            {readSample && <code title={readSample}>{readSample}</code>}
            <span className="cp-rn">{readNote}</span>
          </div>
          <div className="cp-count">
            <span className="ok"><b>{nOk}</b>AI chắc</span><span className="wn"><b>{nWn + nBd}</b>cần xem</span><span><b>{nWait}</b>đang chờ</span>
          </div>
          <ul className="cp-steps">
            {STEPS.map((t, i) => {
              const st = i < cur || finished ? 'done' : i === cur ? 'on' : '';
              return <li key={t} className={st}><span className="cp-ic"><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 6.2l2.3 2.3L9.6 3.7" /></svg></span><span>{t}</span></li>;
            })}
          </ul>
        </div>
      </div>
    </div>
  );
}
