/* Màn Nhập file, luồng mới "Chuyển sang mẫu báo cáo khác" + khung chọn luồng (thiết kế H18).
   Luồng này tách riêng với luồng Jira → 49 cột: state cục bộ, API /api/v1/convert/*, không dùng chung store báo cáo. */
import { type ChangeEvent, type DragEvent, useEffect, useRef, useState } from 'react';
import { FileIcon, IcExpand } from '@/components/common/Icons';
import { analyzeConvertStream, type ConvAnalysis, type ConvEvent, type ConvSheet, deleteSaved, listSaved, type SavedConvert, sheetsOf, type Sheets, useSaved } from '@/lib/convert';
import { ConvertProgress, tableOf } from './ConvertProgress';
import { type ParsedFile, pvBytes, pvCol, pvNum, pvParse } from '@/lib/xlsx';

export type Flow = 'jira' | 'any';
const ACCEPT = '.csv,.tsv,.xlsx,.xlsm';
const kindOf = (name: string): 'csv' | 'xls' => (/\.(xlsx|xlsm)$/i.test(name) ? 'xls' : 'csv');

const L = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;
const IcTable = (): JSX.Element => (<svg width="24" height="24" viewBox="0 0 24 24" {...L} aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5" /><path d="M3.5 9.8h17M9.3 9.8v9.7" /></svg>);
const IcLink = (): JSX.Element => (<svg width="24" height="24" viewBox="0 0 24 24" {...L} aria-hidden="true"><circle cx="6.2" cy="6.8" r="2.4" /><circle cx="17.8" cy="17.2" r="2.4" /><path d="M8.6 6.8h3.4a3.2 3.2 0 0 1 3.2 3.2v4.8" /></svg>);
const IcSpark = (): JSX.Element => (<svg width="18" height="18" viewBox="0 0 24 24" {...L} aria-hidden="true"><path d="M11 3.8l1.6 4.4 4.4 1.6-4.4 1.6L11 15.8l-1.6-4.4L5 9.8l4.4-1.6z" /><path d="M18 14.8l.7 1.9 1.9.7-1.9.7-.7 1.9-.7-1.9-1.9-.7 1.9-.7z" /></svg>);

/** Hình minh họa ngắn của mỗi luồng, chỉ hiện khi khung đang thu nhỏ. */
function Art({ kind }: { kind: Flow }): JSX.Element {
  const cells = (x: number, y: number, n: number, fill: string): JSX.Element[] => Array.from({ length: n }, (_v, i) => <rect key={i} x={x + i * 30} y={y} width="26" height="9" rx="3" fill={fill} />);
  return kind === 'jira' ? (
    <svg className="cv-art" viewBox="0 0 300 92" aria-hidden="true">
      <rect x="6" y="22" width="64" height="48" rx="10" fill="var(--bg)" stroke="var(--line)" /><path d="M20 38h36M20 48h26M20 58h32" stroke="var(--line)" strokeWidth="3" strokeLinecap="round" />
      <path d="M80 46h30m0 0l-7-7m7 7l-7 7" stroke="var(--accent)" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="124" y="8" width="170" height="76" rx="10" fill="var(--bg)" stroke="var(--line)" />
      {cells(132, 16, 5, 'var(--accentSoft)')}{cells(132, 31, 5, 'var(--line2)')}{cells(132, 46, 5, 'var(--line2)')}{cells(132, 61, 3, 'var(--line2)')}
    </svg>
  ) : (
    <svg className="cv-art" viewBox="0 0 300 92" aria-hidden="true">
      <rect x="4" y="6" width="58" height="34" rx="8" fill="var(--bg)" stroke="var(--line)" /><path d="M14 18h30M14 27h20" stroke="var(--line)" strokeWidth="3" strokeLinecap="round" />
      <rect x="4" y="52" width="58" height="34" rx="8" fill="var(--bg)" stroke="var(--ai)" strokeOpacity=".4" />{cells(10, 60, 3, 'var(--aiBg)')}
      <path d="M66 23c26 0 20 23 44 23M66 69c26 0 20-23 44-23" stroke="var(--ai)" strokeOpacity=".7" strokeWidth="2" fill="none" strokeLinecap="round" />
      <circle cx="128" cy="46" r="17" fill="var(--aiBg)" stroke="var(--ai)" strokeOpacity=".6" /><path d="M127 37l2.4 6.6 6.6 2.4-6.6 2.4-2.4 6.6-2.4-6.6-6.6-2.4 6.6-2.4z" fill="var(--ai)" />
      <path d="M148 46h26m0 0l-6-6m6 6l-6 6" stroke="var(--ai)" strokeOpacity=".7" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="182" y="14" width="112" height="64" rx="10" fill="var(--bg)" stroke="var(--ai)" strokeOpacity=".4" />{cells(190, 22, 3, 'var(--aiBg)')}{cells(190, 37, 3, 'var(--line2)')}{cells(190, 52, 3, 'var(--line2)')}
    </svg>
  );
}

const HEAD = {
  jira: { t: 'Báo cáo PMO từ Jira', tag: 'Quen thuộc', d: 'Thả file export Jira, hệ thống đổ vào bảng 49 cột như hiện nay để bạn duyệt và xuất.', ic: <IcTable /> },
  any: { t: 'Chuyển sang mẫu báo cáo khác', tag: 'Mới · AI nối cột', d: 'Thả file dữ liệu bất kỳ cùng mẫu muốn ra. AI nối cột, bạn chỉ duyệt chỗ chưa chắc.', ic: <IcLink /> }
} as const;

/** Đầu khung: bấm để chọn luồng; khung thu nhỏ thì hiện thêm hình minh họa và nút "Chọn luồng này". */
export function FlowHead({ kind, on, onPick }: { kind: Flow; on: boolean; onPick: () => void }): JSX.Element {
  const h = HEAD[kind];
  return (
    <>
      <button type="button" className="cv-hd" onClick={onPick} aria-expanded={on}>
        <span className={'cv-tile ' + kind} aria-hidden="true">{h.ic}</span>
        <span className="cv-ht"><span className="cv-tt"><b>{h.t}</b><span className={'cv-tag ' + kind}>{h.tag}</span></span><span className="cv-dd">{h.d}</span></span>
      </button>
      {!on && <><Art kind={kind} /><button type="button" className="btn cv-pickbtn" onClick={onPick}>Chọn luồng này</button></>}
    </>
  );
}

/** Xem trước toàn màn hình: cả bảng (tối đa 500 dòng đầu) để kiểm tra dòng tiêu đề và sheet trước khi nối cột. */
function FullPv({ sh, sheets, sheet, onSheet, onClose }: { sh: ParsedFile['sheets'][number]; sheets: ConvSheet[]; sheet: number; onSheet?: (i: number) => void; onClose: () => void }): JSX.Element {
  const C = Math.min(Math.max(sh.nCols, 1), 80), cs = Array.from({ length: C }, (_x, j) => j), R = Math.min(sh.rows.length, 500);
  return (
    <div className="cv-fs" role="dialog" aria-modal="true" aria-label="Xem trước toàn màn hình" onClick={onClose}>
      <div className="cv-fsb" onClick={(e) => e.stopPropagation()}>
        <div className="cv-fsh"><b>{sh.name}</b><span>{pvNum(sh.nData)} dòng · {pvNum(sh.nCols)} cột{sh.rows.length > R ? ` · hiện ${R} dòng đầu` : ''}</span><span className="pvsp" />
          {sheets.length > 1 && onSheet && <select className="sel pvsel" aria-label="Chọn sheet" value={sheet} onChange={(e) => onSheet(Number(e.target.value))}>{sheets.map((x) => <option key={x.index} value={x.index}>{x.name}</option>)}</select>}
          <button type="button" className="btn" onClick={onClose}>Đóng</button></div>
        <div className="cv-fst"><table>
          <tbody>
            <tr><th className="rn" />{cs.map((j) => <th key={j}>{pvCol(j)}</th>)}</tr>
            {sh.rows.slice(0, R).map((row, i) => <tr key={i} className={i === 0 ? 'hr' : undefined}><th className="rn">{i + 1}</th>{cs.map((j) => <td key={j}>{String(row[j] ?? '')}</td>)}</tr>)}
          </tbody>
        </table></div>
      </div>
    </div>
  );
}

/** Xem trước ngay khi nhập file (cùng kiểu khung xem trước ở luồng Jira): thu nhỏ, mờ dần phía dưới, chọn sheet ở chân khung. Đọc ở trình duyệt, chưa gửi gì lên máy chủ. */
function Thumb({ parsed, sheet, sheets, onSheet }: { parsed: ParsedFile | 'loading' | 'err'; sheet: number; sheets: ConvSheet[]; onSheet?: (i: number) => void }): JSX.Element {
  const [fs, setFs] = useState(false);
  useEffect(() => { if (!fs) return; const h = (e: KeyboardEvent): void => { if (e.key === 'Escape') setFs(false); }; window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h); }, [fs]);
  if (parsed === 'loading') return <div className="cv-pv empty" role="status"><span className="spin" aria-hidden="true" />Đang đọc để xem trước…</div>;
  if (parsed === 'err') return <div className="cv-pv empty">Chưa xem trước được file này.</div>;
  const k = Math.max(0, Math.min(sheet < 0 ? 0 : sheet, parsed.sheets.length - 1)), sh = parsed.sheets[k];
  if (!sh || !sh.rows.length) return <div className="cv-pv empty">Sheet này đang trống.</div>;
  const C = Math.min(Math.max(sh.nCols, 1), 14), cs = Array.from({ length: C }, (_x, j) => j), R = Math.min(sh.rows.length, 40);
  return (
    <section className="pvc cv-pv" aria-label="Xem trước file">
      <div className="pvscreen" style={{ height: Math.min(170, Math.max(100, Math.round((Math.min(sh.rows.length, 12) + 1) * 26 * 0.6) + 16)) }}>
        <div className="pvmini"><table style={{ width: 34 + C * 104 }}>
          <colgroup><col style={{ width: 34 }} />{cs.map((j) => <col key={j} style={{ width: 104 }} />)}</colgroup>
          <tbody>
            <tr><th className="rn" />{cs.map((j) => <th key={j}>{pvCol(j)}</th>)}</tr>
            {sh.rows.slice(0, R).map((row, i) => <tr key={i} className={i === 0 ? 'hr' : undefined}><th className="rn">{i + 1}</th>{cs.map((j) => <td key={j}>{String(row[j] ?? '').slice(0, 40)}</td>)}</tr>)}
          </tbody>
        </table></div>
        <button type="button" className="pvhit" onClick={() => setFs(true)} aria-label="Mở xem trước toàn màn hình"><span className="pvopen"><IcExpand />Toàn màn hình</span></button>
      </div>
      {fs && <FullPv sh={sh} sheets={sheets} sheet={sheet} onSheet={onSheet} onClose={() => setFs(false)} />}
      <div className="pvft">
        <span><b>{pvNum(sh.nData)}</b> dòng · <b>{pvNum(sh.nCols)}</b> cột</span><span className="pvsp" />
        {sheets.length > 1 && onSheet && (
          <select className="sel pvsel" aria-label="Chọn sheet" value={sheet} onChange={(e) => onSheet(Number(e.target.value))}>
            {sheets.map((x) => <option key={x.index} value={x.index}>{`${x.name} · ${x.cols} cột`}</option>)}
          </select>
        )}
      </div>
    </section>
  );
}

/** Một ô thả file của luồng mới (file dữ liệu hoặc mẫu báo cáo). */
function Slot({ n, title, hint, file, onFile, sheets = [], sheet = -1, onSheet, parsed }: {
  n: number; title: string; hint: string; file: File | null; onFile: (f: File | null) => void; sheets?: ConvSheet[]; sheet?: number; onSheet?: (i: number) => void; parsed?: ParsedFile | 'loading' | 'err' | null;
}): JSX.Element {
  const id = 'cv-file-' + n;
  const pick = (e: ChangeEvent<HTMLInputElement>): void => { const f = e.target.files?.[0] ?? null; e.target.value = ''; if (f) onFile(f); };
  const over = (e: DragEvent<HTMLDivElement>): void => { e.preventDefault(); e.currentTarget.classList.add('over'); };
  const leave = (e: DragEvent<HTMLDivElement>): void => { e.currentTarget.classList.remove('over'); };
  const drop = (e: DragEvent<HTMLDivElement>): void => { e.preventDefault(); e.currentTarget.classList.remove('over'); const f = e.dataTransfer?.files?.[0]; if (f) onFile(f); };
  return (
    <div className={'cv-slot' + (file ? ' has' : '')} onDragOver={over} onDragLeave={leave} onDrop={drop}>
      <input id={id} type="file" accept={ACCEPT} style={{ position: 'absolute', width: 1, height: 1, opacity: 0 }} onChange={pick} />
      {file ? (
        <>
          <FileIcon kind={kindOf(file.name)} />
          <b title={file.name}>{file.name}</b><small>{pvBytes(file.size)}</small>
          {parsed ? <Thumb parsed={parsed} sheet={sheet} sheets={sheets} onSheet={onSheet} /> : sheets.length > 1 && onSheet && (
            <label className="cv-sheet">Sheet
              <select className="sel" value={sheet} aria-label={'Chọn sheet của ' + file.name} onChange={(e) => onSheet(Number(e.target.value))}>
                {sheets.map((x) => <option key={x.index} value={x.index}>{`${x.name} · ${x.cols} cột, ${x.rows} dòng`}</option>)}
              </select>
            </label>
          )}
          <label className="iv-change" htmlFor={id}>Đổi file</label>
        </>
      ) : (
        <>
          <span className="cv-num">{n}</span><b>{title}</b><small>{hint}</small>
          <label className="btn cv-pick" htmlFor={id}>Chọn file</label>
        </>
      )}
    </div>
  );
}

/** Nội dung khung "Chuyển sang mẫu báo cáo khác": hai ô thả file → AI nối cột → màn rà soát. Cặp file có bố cục cột giống một cách chuyển đã lưu thì dùng lại luôn. */
export function ConvertPanel({ onAnalyzed, initial = null }: { onAnalyzed: (r: ConvAnalysis, src: File, tpl: File, saved: SavedConvert | null, sheets: Sheets) => void; initial?: { src: File; tpl: File; sheets: Sheets } | null }): JSX.Element {
  const [src, setSrc] = useState<File | null>(null);
  const [tpl, setTpl] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [sh, setSh] = useState<{ src: ConvSheet[]; tpl: ConvSheet[] }>({ src: [], tpl: [] });
  const [pick, setPick] = useState<Sheets>({ src: -1, tpl: -1 });
  const [pv, setPv] = useState<{ src: ParsedFile | 'loading' | 'err' | null; tpl: ParsedFile | 'loading' | 'err' | null }>({ src: null, tpl: null });
  /** Chọn file xong thì hỏi máy chủ các sheet; mặc định chọn sheet giống bảng nhất (không để trang ghi chú đứng trước bị lấy nhầm). */
  const srcRef = useRef<File | null>(null), tplRef = useRef<File | null>(null);
  srcRef.current = src; tplRef.current = tpl;
  const want = useRef<Sheets | null>(null);
  const onFile = (which: 'src' | 'tpl') => (f: File | null): void => {
    (which === 'src' ? setSrc : setTpl)(f); (which === 'src' ? srcRef : tplRef).current = f; setErr('');
    setSh((s) => ({ ...s, [which]: [] })); setPick((p) => ({ ...p, [which]: -1 }));
    setPv((v) => ({ ...v, [which]: f ? 'loading' : null }));
    if (f) {
      void f.arrayBuffer().then(pvParse).then((r) => setPv((v) => (which === 'src' ? srcRef.current : tplRef.current) === f ? { ...v, [which]: r } : v)).catch(() => setPv((v) => ({ ...v, [which]: 'err' })));
    }
    if (f && /\.(xlsx|xlsm)$/i.test(f.name)) {
      sheetsOf(f).then((r) => {
        const w = want.current?.[which] ?? -1;   // sheet người dùng đã chọn trước khi quay lại
        if (want.current) want.current = { ...want.current, [which]: -1 };
        setSh((s) => ({ ...s, [which]: r.sheets }));
        setPick((p) => ({ ...p, [which]: r.sheets.some((x) => x.index === w) ? w : r.sheets.find((x) => x.best)?.index ?? 0 }));
      }).catch(() => undefined);
    }
  };
  /* quay lại từ bước rà soát: nạp lại đúng hai file và sheet đã chọn, giữ nguyên màn xem trước */
  useEffect(() => {
    if (!initial) return;
    want.current = { ...initial.sheets };
    onFile('src')(initial.src); onFile('tpl')(initial.tpl);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const [result, setResult] = useState<ConvAnalysis | null>(null);  // có kết quả và đã nhả hết các cặp nối thì mới sang màn duyệt
  const [events, setEvents] = useState<ConvEvent[]>([]);
  const pending = useRef<{ r: ConvAnalysis; saved: SavedConvert | null } | null>(null);
  const go = (): void => {
    if (!src || !tpl || busy) return;
    setBusy(true); setErr(''); setResult(null); setEvents([]); pending.current = null;
    analyzeConvertStream(src, tpl, pick, (e) => setEvents((p) => [...p, e]))
      .then(async (r) => {
        // kho cách chuyển chỉ là tiện ích: lỗi đọc kho không được chặn việc chuyển
        const saved = await listSaved().then((L) => L.find((x) => x.fingerprint === r.fingerprint) ?? null).catch(() => null);
        if (saved) void useSaved(saved.id).catch(() => undefined);
        pending.current = { r, saved };
        setResult(r);
      })
      .catch((e: Error) => { setErr(e.message); setBusy(false); });
  };
  const finished = (): void => {
    const p = pending.current;
    if (!p || !src || !tpl) return;
    pending.current = null;
    setBusy(false);
    onAnalyzed(p.r, src, tpl, p.saved, pick);
  };
  return (
    <div className="cv-body any">
      {busy && src && tpl ? <ConvertProgress src={tableOf(src.name, pv.src, pick.src)} tpl={tableOf(tpl.name, pv.tpl, pick.tpl)} events={events} result={result} onFinished={finished} /> : <>
      <div className="cv-slots">
        <Slot n={1} title="File dữ liệu" hint="CSV hoặc Excel bất kỳ, không cần là file Jira" file={src} onFile={onFile('src')} sheets={sh.src} sheet={pick.src} parsed={pv.src} onSheet={(i) => setPick((p) => ({ ...p, src: i }))} />
        <Slot n={2} title="Mẫu báo cáo muốn ra" hint="File có dòng tiêu đề các cột cần điền" file={tpl} onFile={onFile('tpl')} sheets={sh.tpl} sheet={pick.tpl} parsed={pv.tpl} onSheet={(i) => setPick((p) => ({ ...p, tpl: i }))} />
      </div>
      {err ? (
        <div className="cv-fail" role="alert">
          <b>Chưa đọc được file</b><p>{err}</p>
          <p className="cv-fail-h">Kiểm tra file có dòng tiêu đề ở đầu, đúng định dạng .csv, .tsv, .xlsx hoặc .xlsm và không bị khóa mật khẩu. Hai file có thể đang bị đặt ngược: ô 1 là dữ liệu, ô 2 là mẫu muốn ra.</p>
          <div className="cv-fail-a"><button type="button" className="btn" onClick={() => { setSrc(null); setErr(''); }}>Chọn lại file dữ liệu</button><button type="button" className="btn" onClick={() => { setTpl(null); setErr(''); }}>Chọn lại mẫu</button>
            {src && tpl && <button type="button" className="btn" onClick={() => { const a = src, b = tpl; onFile('src')(b); onFile('tpl')(a); }}>Đổi chỗ hai file</button>}</div>
        </div>
      ) : (
        <div className="cv-act">
          <span className="cv-hint">AI đọc giá trị từng cột và các ví dụ trong mẫu để đề xuất. Chưa có gì được ghi vào báo cáo cho tới khi bạn duyệt.</span>
          <button type="button" className="btn pri cv-go" disabled={!src || !tpl || busy} onClick={go}><IcSpark />{busy ? 'Đang nối cột…' : 'Để AI nối cột'}</button>
        </div>
      )}
      </>}
    </div>
  );
}

/** Cột "Gần đây" của luồng mới: các cách chuyển đã lưu. Thả cặp file có cùng bố cục cột là tự dùng lại. */
export function ConvertSaved(): JSX.Element {
  const [list, setList] = useState<SavedConvert[] | null>(null);
  useEffect(() => { let dead = false; listSaved().then((L) => { if (!dead) setList(L); }).catch(() => { if (!dead) setList([]); }); return () => { dead = true; }; }, []);
  const del = (id: string): void => { void deleteSaved(id).then(() => setList((L) => (L ?? []).filter((x) => x.id !== id))).catch(() => undefined); };
  return (
    <section className="iv-card" aria-labelledby="cv-saved-h">
      <h2 id="cv-saved-h" className="iv-h2">Cách chuyển đã lưu</h2>
      {!list?.length
        ? <p className="iv-empty">Chưa có cách chuyển nào. Sau khi chạy thử, bạn sẽ lưu được để lần sau thả file giống thế này là dùng lại ngay.</p>
        : <ul className="cv-sv">{list.slice(0, 6).map((x) => (
          <li key={x.id}><span><b title={x.name}>{x.name}</b><small>{`${x.mapping.length} cột · dùng ${x.use_count} lần`}</small></span>
            <button type="button" className="cv-svx" aria-label={'Xóa cách chuyển ' + x.name} title="Xóa" onClick={() => del(x.id)}>✕</button></li>
        ))}</ul>}
    </section>
  );
}
