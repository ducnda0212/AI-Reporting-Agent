/* Bước 2 của luồng "mẫu báo cáo khác": bảng rà soát nối cột (thiết kế H5).
   AI đã đề xuất sẵn; người dùng chỉ xem chỗ chưa chắc, đổi cột nguồn hoặc cách đổi, rồi xem ngay kết quả chạy thử nhanh. */
import { useEffect, useMemo, useRef, useState } from 'react';
import { PanelShell, PnExpand } from '@/components/panels/PanelShell';
import {
  assistConvert, AUTO_SHEETS, type ChatMsg, type ColumnRun, type ConvAnalysis, type ConvAssistChange, LEVEL_LABEL, type MappingItem,
  previewConvert, type PreviewResult, type ReviewItem, type SavedConvert, type Sheets, TRANSFORM_LABEL
} from '@/lib/convert';
import type { ConvertDraft } from '@/store/convertUi';

export type { ReviewItem } from '@/lib/convert';

export const toItems = (r: ConvAnalysis): ReviewItem[] => r.proposals.map((p) => ({
  target: p.target, source: p.source, transform: p.transform, level: p.level, reason: p.reason, candidates: p.candidates, state: 'ai'
}));
export const toMapping = (items: ReviewItem[]): MappingItem[] => items.map((i) => ({ target: i.target, source: i.source, transform: i.transform }));

/** Dùng lại cách chuyển đã lưu: cột nào còn khớp (cột nguồn vẫn có trong file) thì lấy đúng như lần trước và coi là đã xác nhận. */
export function withSaved(items: ReviewItem[], saved: SavedConvert, sourceCols: string[]): ReviewItem[] {
  const by = new Map(saved.mapping.map((m) => [m.target, m]));
  return items.map((it) => {
    const m = by.get(it.target);
    return m && (m.source === null || sourceCols.includes(m.source)) ? { ...it, source: m.source, transform: m.transform, state: 'confirmed' as const } : it;
  });
}

/** Cột còn cần người xem: AI chưa chắc, hoặc chắc cột nhưng phép đổi đang có cảnh báo, và người dùng chưa xác nhận hay sửa. */
export const needsAttention = (it: ReviewItem, run?: ColumnRun): boolean => it.state === 'ai' && (it.level !== 'ok' || (run?.warn_count ?? 0) > 0);

const EDIT_KINDS = Object.keys(TRANSFORM_LABEL).filter((k) => k !== 'join');

function effLevel(it: ReviewItem, run?: ColumnRun): { cls: string; label: string } {
  if (it.state === 'edited') return { cls: 'ok', label: 'Bạn đã chọn' };
  if (it.state === 'confirmed') return { cls: 'ok', label: 'Đã xác nhận' };
  if (it.level === 'ok' && (run?.warn_count ?? 0) > 0) return { cls: 'wn', label: LEVEL_LABEL.wn };
  return { cls: it.level, label: LEVEL_LABEL[it.level] };
}

const fold = (t: string): string => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/gi, 'd').toLowerCase().trim();
const longest = (text: string, names: string[]): string | null => names.filter((n) => fold(n) && text.includes(fold(n))).sort((a, b) => b.length - a.length)[0] ?? null;

interface Props {
  res: ConvAnalysis; src: File; tpl: File; sheets?: Sheets; saved?: SavedConvert | null; initial?: ConvertDraft | null;
  onDraft?: (d: ConvertDraft) => void; onNext?: (m: MappingItem[]) => void; onBack: () => void;
}

export function ConvertReview({ res, src, tpl, sheets = AUTO_SHEETS, saved = null, initial = null, onDraft, onNext, onBack }: Props): JSX.Element {
  const [items, setItems] = useState<ReviewItem[]>(() => initial?.items ?? (saved ? withSaved(toItems(res), saved, res.source_columns) : toItems(res)));
  const [past, setPast] = useState<ReviewItem[][]>([]);
  const [filter, setFilter] = useState<'need' | 'all'>('need');
  const [run, setRun] = useState<PreviewResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const logEnd = useRef<HTMLDivElement>(null);
  const [msgs, setMsgs] = useState<ChatMsg[]>(initial?.msgs ?? []);
  const [assisted, setAssisted] = useState(initial?.assisted ?? false);
  const [aiBusy, setAiBusy] = useState(false);
  const [draft, setDraft] = useState('');
  const sig = JSON.stringify(toMapping(items));

  useEffect(() => { onDraft?.({ items, msgs, assisted }); }, [items, msgs, assisted]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let dead = false;
    setBusy(true);
    const t = setTimeout(() => {
      previewConvert(src, JSON.parse(sig) as MappingItem[], sheets.src)
        .then((r) => { if (!dead) { setRun(r); setErr(''); } })
        .catch((e: Error) => { if (!dead) setErr(e.message); })
        .finally(() => { if (!dead) setBusy(false); });
    }, 300);
    return () => { dead = true; clearTimeout(t); };
  }, [sig, src]);

  const runs = useMemo(() => new Map((run?.columns ?? []).map((c) => [c.target, c])), [run]);
  /** Mọi thay đổi của người dùng đi qua đây để "Hoàn tác" quay lại được (tối đa 30 bước). */
  const apply = (f: (L: ReviewItem[]) => ReviewItem[]): void => { setPast((P) => [...P.slice(-29), items]); setItems(f(items)); };
  const undo = (): void => { const last = past[past.length - 1]; if (!last) return; setPast((P) => P.slice(0, -1)); setItems(last); };
  const patch = (target: string, p: Partial<ReviewItem>): void => apply((L) => L.map((i) => (i.target === target ? { ...i, ...p } : i)));
  const pickSource = (it: ReviewItem, val: string): void => {
    if (!val) return patch(it.target, { source: null, transform: { kind: 'empty' }, state: 'edited' });
    const c = it.candidates.find((x) => x.source === val);
    patch(it.target, { source: val, transform: c?.transform ?? { kind: 'copy' }, state: 'edited' });
  };
  const pickKind = (it: ReviewItem, kind: string): void => patch(it.target, { transform: it.transform.kind === kind ? it.transform : { kind }, state: 'edited' });
  const confirmWn = (): void => apply((L) => L.map((i) => (i.state === 'ai' && i.level === 'wn' ? { ...i, state: 'confirmed' } : i)));
  const emptyAll = (): void => apply((L) => L.map((i) => (i.state === 'ai' && !i.source ? { ...i, state: 'confirmed' } : i)));

  const push = (...m: ChatMsg[]): void => { setMsgs((M) => [...M, ...m]); setTimeout(() => logEnd.current?.scrollIntoView({ block: 'end' }), 0); };

  /** Câu lệnh đơn giản hiểu ngay trên máy, dùng khi chưa gọi được AI: "… lấy từ …", "… để trống", "xác nhận hết". Trả về câu trả lời, hoặc null nếu không hiểu. */
  const local = (t: string): string | null => {
    const q = fold(t);
    const target = longest(q, items.map((i) => i.target));
    if (/xac nhan (het|tat ca)/.test(q)) { confirmWn(); return 'Đã xác nhận các cột "Nên xem". Cột chưa có nguồn bạn vẫn cần chọn hoặc để trống.'; }
    if (target && /(de|bo) trong/.test(q)) { pickSource(items.find((i) => i.target === target)!, ''); return `Đã để trống cột ${target}.`; }
    if (target && /\b(tu|lay)\b/.test(q)) {
      const source = longest(q.slice(q.search(/\b(tu|lay)\b/)), res.source_columns);
      const col = source ? res.source_columns.find((c) => fold(c) === fold(source)) : undefined;
      if (!col) return `Mình không thấy cột nào trong file khớp với câu của bạn. Cột có sẵn: ${res.source_columns.slice(0, 6).join(', ')}…`;
      pickSource(items.find((i) => i.target === target)!, col);
      return `Đã nối ${target} ← ${col}. Kết quả chạy thử đang tính lại.`;
    }
    return null;
  };

  /** Gửi cho trợ lý. "xác nhận hết" làm ngay trên máy; còn lại V-LLM đọc giá trị các cột và đề xuất (chưa đổi gì cho tới khi bấm Áp dụng). */
  const ask = (text: string, shown?: string): void => {
    const t = text.trim();
    if (aiBusy || (!t && !shown)) return;
    setDraft('');
    push({ who: 'me', text: shown ?? t });
    if (/xac nhan (het|tat ca)/.test(fold(t))) return push({ who: 'ai', text: local(t) ?? '' });
    setAiBusy(true);
    const hist = msgs.filter((m) => m.text).slice(-6).map((m) => ({ role: m.who === 'me' ? 'user' as const : 'assistant' as const, text: m.text }));
    assistConvert(src, tpl, toMapping(items), t, hist, sheets)
      .then((r) => push({ who: 'ai', text: r.reply, changes: r.changes, st: r.changes.length ? 'open' : undefined }))
      .catch((e: Error) => push({ who: 'ai', text: (local(t) ?? 'Mình chưa hiểu câu này. Thử: "Mã DA lấy từ Epic Key", "Ngân sách để trống" hoặc "xác nhận hết".') + ` (Chưa gọi được AI: ${e.message})` }))
      .finally(() => setAiBusy(false));
  };

  const setSt = (i: number, st: 'applied' | 'dropped'): void => setMsgs((M) => M.map((m, k) => (k === i ? { ...m, st } : m)));
  const applyChanges = (i: number, changes: ConvAssistChange[]): void => {
    const by = new Map(changes.map((c) => [c.target, c]));
    apply((L) => L.map((it) => { const c = by.get(it.target); return c ? { ...it, source: c.source, transform: c.transform, state: 'edited' as const } : it; }));
    setSt(i, 'applied');
  };

  // Còn cột chưa nối thì trợ lý tự đọc giá trị và đề xuất một lần khi mở màn này (không chạy lại khi quay về từ bước 3)
  const started = useRef(false);   // React StrictMode chạy effect hai lần ở bản dev: không được hỏi AI hai lần
  useEffect(() => {
    if (assisted || started.current) return;
    started.current = true;
    setAssisted(true);
    if (!saved && items.some((i) => i.state === 'ai' && i.level === 'bd')) ask('', 'Đọc giá trị các cột và đề xuất giúp mình');
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const need = items.filter((i) => needsAttention(i, runs.get(i.target)));
  const shown = filter === 'need' ? need : items;
  const lvs = items.map((i) => effLevel(i, runs.get(i.target)).cls);
  const nOk = lvs.filter((c) => c === 'ok').length, nWarn = lvs.filter((c) => c === 'wn').length, nBd = lvs.filter((c) => c === 'bd').length;
  const chips: { t: string; go: () => void }[] = [
    ...(items.some((i) => i.state === 'ai' && i.level === 'bd') ? [{ t: 'Nhờ AI đề xuất cho cột chưa nối', go: () => ask('', 'Đề xuất giúp mình cho các cột chưa nối') }] : []),
    ...(items.some((i) => i.state === 'ai' && i.level === 'wn') ? [{ t: 'Xác nhận hết cột nên xem', go: () => ask('xác nhận hết') }] : [])
  ];
  const used = new Set(items.map((i) => i.source));
  const unused = res.source_columns.filter((c) => !used.has(c));
  const nWn = items.filter((i) => i.state === 'ai' && i.level === 'wn').length;
  const nNo = items.filter((i) => i.state === 'ai' && !i.source).length;

  return (
    <><div className="gridwrap gut iv cr-iv"><div className="cr-wrap">
      <header className="cr-head">
        <p className="cr-step"><button type="button" className="cr-back" onClick={onBack}>← Đổi file</button><span>{`Bước 2 · Rà soát nối cột · ${res.template_columns.length} cột mẫu · ${res.source_rows} dòng dữ liệu`}</span></p>
        <h1 className="cr-h1">{need.length ? `Còn ${need.length} chỗ cần bạn xác nhận` : 'Đã xem hết, sẵn sàng chạy thử'}</h1>
      </header>

      <div className="cr-note">{saved
        ? <><b>Đã dùng lại cách chuyển “{saved.name}”</b>{` (dùng ${saved.use_count} lần). Hai file có cùng bố cục cột nên AI không phải hỏi lại, bạn chỉ cần xem kết quả rồi chạy.`}</>
        : <><b>Lần sau nhanh hơn:</b> sau khi chạy thử bạn lưu cách chuyển này. File giống thế này sẽ tự dùng lại và đi thẳng tới bước chạy, AI chỉ hỏi phần thay đổi.</>}</div>

      <section className="cr-card" aria-label="Bảng đối chiếu">
        <div className="cr-tool">
          <b className="cr-ttl">Bảng đối chiếu</b>
          <span className="cv-lv ok">{`${nOk} chắc chắn`}</span><span className="cv-lv wn">{`${nWarn} nên xem`}</span><span className="cv-lv bd">{`${nBd} chưa có nguồn`}</span>
          <span className="cr-sp" />
          <div className="cr-seg" role="group" aria-label="Lọc cột">
            <button type="button" className={filter === 'need' ? 'on' : ''} onClick={() => setFilter('need')}>{`Cần xem (${need.length})`}</button>
            <button type="button" className={filter === 'all' ? 'on' : ''} onClick={() => setFilter('all')}>{`Tất cả (${items.length})`}</button>
          </div>
          <button type="button" className="cr-qa" disabled={!past.length} onClick={undo} title="Quay lại trước thay đổi gần nhất">↶ Hoàn tác</button>
          {nNo > 1 && <button type="button" className="cr-qa" onClick={emptyAll}>{`Để trống ${nNo} cột chưa có nguồn`}</button>}
          {nWn > 0 && <button type="button" className="cr-qa" onClick={confirmWn}>{`Xác nhận ${nWn} cột "Nên xem"`}</button>}
        </div>
        <div className="cr-tb" role="table">
          <div className="cr-tr hd" role="row"><span>Cột trong mẫu</span><span>Lấy từ file</span><span>Trước → sau</span><span>AI đánh giá</span></div>
          <div className="cr-body">
            {shown.map((it) => {
              const col = runs.get(it.target), ex = col?.preview.find((p) => p.before || p.after) ?? col?.preview[0], lv = effLevel(it, col);
              const others = res.source_columns.filter((c) => !it.candidates.some((x) => x.source === c));
              const alt = it.state === 'ai' ? it.candidates.find((c) => c.source !== it.source) : undefined;
              const why = it.state === 'ai' ? (col?.warn_count ? `${col.warn_count} dòng cảnh báo: ${col.warn_examples[0] ?? ''}` : it.reason) : it.reason;
              return (
                <div className="cr-tr" role="row" key={it.target}>
                  <b className="cr-t">{it.target}</b>
                  <span className="cr-pick">
                    <select className="sel" aria-label={'Cột file cho ' + it.target} value={it.source ?? ''} onChange={(e) => pickSource(it, e.target.value)}>
                      <option value="">Để trống</option>
                      {it.candidates.length > 0 && <optgroup label="AI gợi ý">{it.candidates.map((c) => <option key={c.source} value={c.source}>{`${c.source} · ${Math.round(c.score * 100)}%`}</option>)}</optgroup>}
                      <optgroup label="Các cột khác">{others.map((c) => <option key={c} value={c}>{c}</option>)}</optgroup>
                    </select>
                    {it.source && (
                      <select className="sel sm" aria-label={'Cách đổi cho ' + it.target} value={it.transform.kind} onChange={(e) => pickKind(it, e.target.value)}>
                        {EDIT_KINDS.map((k) => <option key={k} value={k}>{TRANSFORM_LABEL[k]}</option>)}
                      </select>
                    )}
                  </span>
                  <span className="cr-ex">
                    {it.source && ex ? <>{ex.before || '(trống)'} → <b>{ex.after || '(trống)'}</b></> : <em>{it.source ? '…' : '—'}</em>}
                    {col && it.source && !col.warn_count && <small>{`đủ ${res.source_rows ? Math.round((col.filled / res.source_rows) * 100) : 0}% dòng`}</small>}
                  </span>
                  <span className="cr-lv-cell">
                    <span className="cr-why"><span className={'cv-lv ' + lv.cls}>{lv.label}</span><span className={col?.warn_count ? 'cr-warn' : ''}>{why}</span></span>
                    {it.state === 'ai' && lv.cls !== 'ok' && (
                      <span className="cr-acts">
                        <button type="button" className="cr-qa" onClick={() => patch(it.target, { state: 'confirmed' })}>{it.source ? 'Xác nhận' : 'Để trống'}</button>
                        {alt && <button type="button" className="cr-qa" onClick={() => pickSource(it, alt.source)}>{`Dùng ${alt.source}`}</button>}
                      </span>
                    )}
                  </span>
                </div>
              );
            })}
            {!shown.length && <p className="iv-empty cr-none">Không còn cột nào cần xem.</p>}
          </div>
        </div>
      </section>

      {unused.length > 0 && (
        <div className="cr-unused" aria-label="Cột của file dữ liệu chưa dùng">
          <b>{`Cột của file dữ liệu chưa dùng (${unused.length}/${res.source_columns.length}):`}</b>
          {unused.slice(0, 14).map((c) => <span key={c} className="cr-chip" title={c}>{c}</span>)}
          {unused.length > 14 && <span className="cr-chip more">{`+${unused.length - 14}`}</span>}
        </div>
      )}

      <div className="cr-bar" role="region" aria-label="Chạy thử nhanh">
        <span className="cr-dot" aria-hidden="true" />
        <span className="cr-run" role="status">
          {err ? <span className="cr-warn">{err}</span> : run
            ? <><b>Chạy thử nhanh ở nền:</b>{` ${run.rows_in} dòng → ${run.rows_out} dòng · ${run.warnings_total} cảnh báo. Mỗi lần bạn duyệt một chỗ, kết quả chạy lại ngay.`}{busy ? ' Đang tính lại…' : ''}</>
            : 'Đang chạy thử nhanh…'}
        </span>
        <button type="button" className="btn pri cv-go" disabled={!run || !!err || !onNext} title={need.length ? `Còn ${need.length} cột chưa xem, các cột đó giữ theo đề xuất của AI` : undefined} onClick={() => onNext?.(toMapping(items))}>Tiếp: chạy thử đầy đủ &amp; lưu</button>
      </div>
    </div></div>
    <PanelShell k="cvai" cls="phub phai" label="Trợ lý AI">
      <div className="ph2"><b className="phtitle">Trợ lý AI</b><PnExpand k="cvai" /></div>
      <div className="hbd"><div className="aiwrap">
        <div className="askai">{`Mình đã nối ${items.length} cột. AI đọc giá trị từng cột để đề xuất; bạn sửa ở bảng bên trái hoặc gõ ở đây đều được, hai bên luôn khớp nhau.`}</div>
        {msgs.map((m, i) => (m.who === 'me' ? <div key={i} className="askme">{m.text}</div> : (
          <div key={i} className="askai">
            {m.text}
            {m.changes && m.changes.length > 0 && (
              <div className="cr-prop">
                <ul>{m.changes.slice(0, 12).map((c) => (
                  <li key={c.target}>
                    <div className="cr-ph"><b>{c.target}</b><span>←</span><b>{c.source ?? 'Để trống'}</b>{c.source && <small>{TRANSFORM_LABEL[c.transform.kind] ?? c.transform.kind}</small>}</div>
                    {(c.before || c.after) && <div className="cr-pv">{c.before || '(trống)'} → <b>{c.after || '(trống)'}</b></div>}
                    {c.reason && <em>{c.reason}</em>}
                    {c.warn_count > 0 && <span className="cr-warn">{c.warn_count} dòng cảnh báo</span>}
                  </li>
                ))}</ul>
                {m.changes.length > 12 && <small>{`…và ${m.changes.length - 12} thay đổi khác`}</small>}
                {m.st === 'open'
                  ? <div className="cr-propa"><button type="button" className="btn sm pri" onClick={() => applyChanges(i, m.changes ?? [])}>{`Áp dụng ${m.changes.length} thay đổi`}</button><button type="button" className="btn sm" onClick={() => setSt(i, 'dropped')}>Bỏ</button></div>
                  : <small className="cr-propd">{m.st === 'applied' ? `✓ Đã áp dụng ${m.changes.length} thay đổi` : 'Đã bỏ đề xuất này'}</small>}
              </div>
            )}
          </div>
        )))}
        {aiBusy && <div className="askai cr-think" role="status">Đang đọc giá trị các cột…</div>}
        <div ref={logEnd} />
      </div></div>
      {chips.length > 0 && <div className="aisug" role="group" aria-label="Gợi ý"><div className="aisugs">{chips.map((c) => <button key={c.t} type="button" className="aisp" title={c.t} disabled={aiBusy} onClick={c.go}><span>{c.t}</span></button>)}</div></div>}
      <div className="aiin">
        <textarea rows={1} aria-label="Hỏi hoặc sửa cách nối bằng lời" placeholder="Ví dụ: Mã DA lấy từ Epic Key" value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(draft); } }} />
        <div className="r"><small>AI chỉ đề xuất. Bạn bấm Áp dụng thì bảng mới đổi.</small><button type="button" aria-label="Gửi" disabled={aiBusy || !draft.trim()} onClick={() => ask(draft)}>↑</button></div>
      </div>
    </PanelShell></>
  );
}
