/* Bước 2 của luồng "mẫu báo cáo khác". AI làm hết những gì nó chắc (playbook B0–B3: hồ sơ hai file, giả thuyết, giá trị thật, chấm điểm),
   và tự gọi trợ lý AI đọc giá trị cho các cột còn lại. Màn này CHỈ hiện những chỗ AI vẫn chưa chắc sau B4–B7 (dưới ngưỡng, quy ước cần xác nhận,
   không có nguồn, phép đổi có cảnh báo). Không còn chỗ nào thì tự sang bảng tính. Các cột AI đã tự nối nằm gọn trong một mục thu lại, vẫn sửa được. */
import { useEffect, useMemo, useRef, useState } from 'react';
import { PanelShell, PnExpand } from '@/components/panels/PanelShell';
import {
  assistConvert, AUTO_SHEETS, type ChatFocus, type ChatMsg, type ColumnRun, type JournalEntry, type JournalEvent, type ConvAnalysis, type ConvAssistChange, type ConvRelation, type ConvRule, LEVEL_LABEL,
  listRules, type MappingItem, previewConvert, type PreviewResult, RELATION_LABEL, type ReviewItem, type SavedConvert, type Sheets, TRANSFORM_LABEL, AI_TASK_LABEL
} from '@/lib/convert';
import type { ConvertDraft } from '@/store/convertUi';

export type { ReviewItem } from '@/lib/convert';

export const toItems = (r: ConvAnalysis): ReviewItem[] => r.proposals.map((p) => ({
  target: p.target, source: p.source, transform: p.transform, level: p.level, reason: p.reason, candidates: p.candidates, state: 'ai', evidence: p.evidence,
  sources: p.sources && p.sources.length > 1 ? p.sources : undefined, relation: p.relation, category: p.category, convention: p.convention
}));
export const toMapping = (items: ReviewItem[]): MappingItem[] => items.map((i) => ({
  target: i.target, source: i.source, ...(i.sources && i.sources.length > 1 ? { sources: i.sources } : {}), transform: i.transform
}));

/** Dùng lại cách chuyển đã lưu: cột nào còn khớp (cột nguồn vẫn có trong file) thì lấy đúng như lần trước và coi là đã xác nhận. */
export function withSaved(items: ReviewItem[], saved: SavedConvert, sourceCols: string[]): ReviewItem[] {
  const by = new Map(saved.mapping.map((m) => [m.target, m]));
  return items.map((it) => {
    const m = by.get(it.target);
    const srcs = m?.sources && m.sources.length > 1 ? m.sources : m?.source ? [m.source] : [];
    return m && srcs.every((s) => sourceCols.includes(s))
      ? { ...it, source: m.source, sources: srcs.length > 1 ? srcs : undefined, transform: m.transform, state: 'confirmed' as const } : it;
  });
}

/** Chỗ AI chưa chắc (sau B4–B7): dưới ngưỡng, chọn theo quy ước, không có nguồn, hoặc chắc cột nhưng phép đổi đang có cảnh báo. */
export const needsAttention = (it: ReviewItem, run?: ColumnRun): boolean =>
  (it.state === 'ai' && (it.level !== 'ok' || !!it.convention || (run?.warn_count ?? 0) > 0)) || (it.state === 'auto' && (run?.warn_count ?? 0) > 0);

const EDIT_KINDS = ['copy', 'cut_code', 'drop_code', 'email_to_name', 'value_map', 'date', 'empty'];
const SPLIT_RULES = new Set(['tach-theo-nhan', 'tach-theo-dau', 'lay-muc-danh-so', 'lay-theo-mau']);

/** Quan hệ tầng ô tính lại trên bảng hiện tại (người dùng sửa thì quan hệ đổi theo). */
export function relationOf(it: ReviewItem, items: ReviewItem[]): ConvRelation {
  const srcs = it.sources && it.sources.length > 1 ? it.sources : it.source ? [it.source] : [];
  if (srcs.length > 1) return 'n:1';
  if (!srcs.length) return '0:1';
  const used = items.filter((x) => x.source === srcs[0] || x.sources?.includes(srcs[0])).length;
  return used > 1 || (it.transform.kind === 'rule' && SPLIT_RULES.has(it.transform.rule ?? '')) ? '1:n' : '1:1';
}

function effLevel(it: ReviewItem, run?: ColumnRun): { cls: string; label: string } {
  if (it.state === 'edited') return { cls: 'ok', label: 'Bạn đã chọn' };
  if (it.state === 'confirmed') return { cls: 'ok', label: 'Đã xác nhận' };
  if ((run?.warn_count ?? 0) > 0) return { cls: 'wn', label: LEVEL_LABEL.wn };
  if (it.state === 'auto') return { cls: 'ok', label: 'AI đã nối' };
  if (it.convention) return { cls: 'wn', label: 'Theo quy ước mẫu' };
  return { cls: it.level, label: LEVEL_LABEL[it.level] };
}

const fold = (t: string): string => t.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/gi, 'd').toLowerCase().trim();
/** Mô tả ngắn một cách nối để ghi nhật ký cho AI đọc: nguồn · cách xử lý (rule, phép đổi hoặc các bước). */
export function describeMapping(it: Pick<ReviewItem, 'source' | 'sources' | 'transform'>, rules: ConvRule[] = []): string {
  const srcs = it.sources && it.sources.length > 1 ? it.sources : it.source ? [it.source] : [];
  const tf = it.transform;
  if (!srcs.length) return tf.kind === 'const' ? `giữ nội dung mẫu “${tf.value ?? ''}”` : 'để trống';
  let how = TRANSFORM_LABEL[tf.kind] ?? tf.kind;
  if (tf.kind === 'rule') {
    const args = Object.entries(tf.args ?? {}).map(([k, v]) => `${k}=${v}`).join(', ');
    how = `rule ${rules.find((r) => r.rule_id === tf.rule)?.name ?? tf.rule}${args ? ` (${args})` : ''}`;
  } else if (tf.kind === 'pipeline') {
    how = 'các bước ' + (tf.steps ?? []).map((st) => [String(st.op), ...Object.entries(st).filter(([k]) => k !== 'op').map(([, v]) => JSON.stringify(v))].join(' ')).join(' → ');
  } else if (tf.kind === 'ai') {
    how = (AI_TASK_LABEL[tf.task ?? 'tom_tat'] ?? how) + (tf.labels?.length ? ' theo nhãn ' + tf.labels.join(', ') : '') + (tf.guide ? ` (${tf.guide})` : '');
  } else if (tf.kind === 'value_map') {
    how += ' ' + Object.entries(tf.table ?? {}).slice(0, 4).map(([a, b]) => `${a}→${b}`).join(', ');
  } else if (tf.kind === 'date' && tf.fmt) how += ' ' + tf.fmt;
  return `lấy từ “${srcs.join(' + ')}”, ${how}`.slice(0, 200);
}

const sameMap = (a: ReviewItem, b: ReviewItem): boolean =>
  a.source === b.source && JSON.stringify(a.sources ?? null) === JSON.stringify(b.sources ?? null) && JSON.stringify(a.transform) === JSON.stringify(b.transform);

const longest = (text: string, names: string[]): string | null => names.filter((n) => fold(n) && text.includes(fold(n))).sort((a, b) => b.length - a.length)[0] ?? null;

interface RowProps {
  it: ReviewItem; items: ReviewItem[]; run?: ColumnRun; res: ConvAnalysis; rules: ConvRule[]; open: boolean;
  onPatch: (p: Partial<ReviewItem>, quiet?: boolean) => void; onPick: (src: string) => void;
  selected?: boolean; onSelect?: (f: ChatFocus) => void;
}

/** Một cột đích: nguồn (một hoặc nhiều cột), cách đổi (phép có sẵn hoặc rule .md + tham số), trước → sau, đánh giá của AI. */
function ReviewRow({ it, items, run, res, rules, open, onPatch, onPick, selected = false, onSelect }: RowProps): JSX.Element {
  const [adding, setAdding] = useState(false);
  const srcs = it.sources && it.sources.length > 1 ? it.sources : it.source ? [it.source] : [];
  const multi = srcs.length > 1;
  const rel = relationOf(it, items);
  const ex = run?.preview.find((p) => p.before || p.after) ?? run?.preview[0];
  const lv = effLevel(it, run);
  const others = res.source_columns.filter((c) => !it.candidates.some((x) => x.source === c));
  const alt = it.state === 'ai' ? it.candidates.find((c) => c.source !== it.source) : undefined;
  const why = run?.warn_count ? `${run.warn_count} dòng cảnh báo: ${run.warn_examples[0] ?? ''}` : it.reason;
  const rule = it.transform.kind === 'rule' ? rules.find((r) => r.rule_id === it.transform.rule) : undefined;
  const kindVal = it.transform.kind === 'rule' ? 'rule:' + (it.transform.rule ?? '') : it.transform.kind === 'ai' ? 'ai:' + (it.transform.task ?? 'tom_tat') : it.transform.kind;
  const ruleOpts = rules.filter((r) => (multi ? r.cardinality === 'n:1' : r.cardinality !== 'n:1'));

  const setSources = (next: string[]): void => {
    const uniq = next.filter((s, i) => s && next.indexOf(s) === i);
    if (uniq.length > 1) {
      const n1 = it.transform.kind === 'rule' && rules.find((r) => r.rule_id === it.transform.rule)?.cardinality === 'n:1';
      onPatch({ source: uniq[0], sources: uniq, transform: n1 ? it.transform : { kind: 'rule', rule: 'gop-nhieu-cot', args: {} }, state: 'edited' });
    } else onPatch({ source: uniq[0] ?? null, sources: undefined, transform: uniq[0] ? { kind: 'copy' } : { kind: 'empty' }, state: 'edited' });
  };
  const pickKind = (v: string): void => {
    if (v.startsWith('ai:')) {
      const task = v.slice(3) as 'phan_loai' | 'tom_tat' | 'trich_y';
      onPatch({ transform: { ...(it.transform.kind === 'ai' ? it.transform : {}), kind: 'ai', task, target: it.target }, state: 'edited' });
      return;
    }
    if (v.startsWith('rule:')) {
      const r = rules.find((x) => x.rule_id === v.slice(5));
      onPatch({ transform: { kind: 'rule', rule: r?.rule_id ?? v.slice(5), args: Object.fromEntries((r?.params ?? []).filter((p) => p.default).map((p) => [p.name, p.default])) }, state: 'edited' });
    } else onPatch({ transform: it.transform.kind === v ? it.transform : { kind: v }, state: 'edited' });
  };
  const setArg = (k: string, v: string): void => onPatch({ transform: { ...it.transform, args: { ...(it.transform.args ?? {}), [k]: v } }, state: 'edited' }, true);

  return (
    <div className={'cr-tr' + (selected ? ' picked' : '')} role="row" aria-selected={selected}
      title={onSelect ? 'Bấm để chọn cột này rồi gõ yêu cầu cho trợ lý AI' : undefined}
      onClick={(e) => { if (onSelect && !(e.target as HTMLElement).closest('select,input,button,textarea,a,label')) onSelect({ cot: it.target, ...(ex?.after ? { gia_tri: ex.after } : {}) }); }}>
      <span className="cr-tcol">
        <b className="cr-t" title={it.target}>{it.target}</b>
        <span className={'cr-rel r' + rel.replace(':', '')} title="Quan hệ giữa cột nguồn và cột đích">{RELATION_LABEL[rel]}</span>
      </span>
      <span className="cr-pick">
        {multi ? (
          <span className="cr-multi" aria-label={'Các cột nguồn của ' + it.target}>
            {srcs.map((s) => <span key={s} className="cr-chip on">{s}<button type="button" aria-label={'Bỏ ' + s} onClick={() => setSources(srcs.filter((x) => x !== s))}>×</button></span>)}
          </span>
        ) : (
          <select className="sel" aria-label={'Cột file cho ' + it.target} value={it.source ?? ''} onChange={(e) => onPick(e.target.value)}>
            <option value="">Để trống</option>
            {it.candidates.length > 0 && <optgroup label="AI gợi ý">{it.candidates.map((c) => <option key={c.source} value={c.source}>{`${c.source} · ${Math.round(c.score * 100)}%`}</option>)}</optgroup>}
            <optgroup label="Các cột khác">{others.map((c) => <option key={c} value={c}>{c}</option>)}</optgroup>
          </select>
        )}
        {(srcs.length > 0 && (adding || multi)) ? (
          <select className="sel sm" aria-label={'Gộp thêm cột vào ' + it.target} value="" onChange={(e) => { setAdding(false); setSources([...srcs, e.target.value]); }}>
            <option value="">＋ Gộp thêm cột…</option>
            {res.source_columns.filter((c) => !srcs.includes(c)).map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        ) : srcs.length > 0 && <button type="button" className="cr-add" onClick={() => setAdding(true)}>＋ Gộp thêm cột (n:1)</button>}
        {(srcs.length > 0 || it.transform.kind === 'const') && (
          <select className="sel sm" aria-label={'Cách đổi cho ' + it.target} value={kindVal} onChange={(e) => pickKind(e.target.value)}>
            {!multi && <optgroup label="Phép đổi">{[...EDIT_KINDS, ...(it.transform.kind === 'const' ? ['const'] : [])].map((k) => <option key={k} value={k}>{TRANSFORM_LABEL[k]}</option>)}</optgroup>}
            {ruleOpts.length > 0 && <optgroup label="Rule có sẵn">{ruleOpts.map((r) => <option key={r.rule_id} value={'rule:' + r.rule_id}>{r.name}</option>)}</optgroup>}
            {it.transform.kind === 'rule' && !rule && <option value={kindVal}>{it.transform.rule}</option>}
            {it.transform.kind === 'pipeline' && <option value="pipeline">{TRANSFORM_LABEL.pipeline}</option>}
            <optgroup label="AI đọc hiểu (đọc chữ từng dòng)">{Object.entries(AI_TASK_LABEL).map(([k, l]) => <option key={k} value={'ai:' + k}>{l}</option>)}</optgroup>
          </select>
        )}
        {rule && rule.params.length > 0 && (
          <span className="cr-args">
            {rule.params.map((p) => (
              <label key={p.name} title={p.desc}><span>{p.name.replace(/_/g, ' ')}</span>
                <input value={it.transform.args?.[p.name] ?? ''} placeholder={p.default || (p.required ? 'bắt buộc' : 'tùy chọn')} aria-label={`${p.desc || p.name} (${it.target})`} onChange={(e) => setArg(p.name, e.target.value)} />
              </label>
            ))}
          </span>
        )}
        {it.transform.kind === 'pipeline' && (
          <span className="cr-args" title="Các bước AI ghép từ thư viện bước an toàn">
            {(it.transform.steps ?? []).map((st, i) => <span key={i} className="cr-step">{`${i + 1}. ${String(st.op)}${Object.entries(st).filter(([k]) => k !== 'op').map(([k, v]) => ` ${k}=${String(v)}`).join('')}`}</span>)}
          </span>
        )}
        {it.transform.kind === 'ai' && (
          <span className="cr-args" title="AI đọc chữ của từng dòng rồi điền; chạy thử đọc vài chục dòng đầu, Tải file thì đọc hết">
            {it.transform.task === 'phan_loai' && <label><span>nhãn</span>
              <input value={(it.transform.labels ?? []).join('; ')} placeholder="để trống: AI tự đặt bộ nhãn" aria-label={'Nhãn phân loại cho ' + it.target}
                onChange={(e) => onPatch({ transform: { ...it.transform, labels: e.target.value.split(/\s*;\s*/).filter((x, i, a) => x || i === a.length - 1) }, state: 'edited' }, true)} /></label>}
            <label><span>yêu cầu</span>
              <input value={it.transform.guide ?? ''} placeholder="vd: vấn đề chính khách phàn nàn" aria-label={'Yêu cầu cho AI ở cột ' + it.target}
                onChange={(e) => onPatch({ transform: { ...it.transform, guide: e.target.value }, state: 'edited' }, true)} /></label>
          </span>
        )}
        {it.transform.kind === 'const' && (
          <span className="cr-args"><label><span>giá trị</span><input value={it.transform.value ?? ''} aria-label={'Giá trị cố định cho ' + it.target} onChange={(e) => onPatch({ transform: { kind: 'const', value: e.target.value }, state: 'edited' }, true)} /></label></span>
        )}
      </span>
      <span className="cr-ex">
        {(srcs.length || it.transform.kind === 'const') && ex ? <>
          <span className="cr-exl"><small>Trong file</small><span className="cr-bf" title={ex.before || ''}>{ex.before || '(trống)'}</span></span>
          <span className="cr-exl"><small>Điền vào</small><b>{ex.after || '(trống)'}</b></span>
        </> : <em>{srcs.length ? '…' : '—'}</em>}
        {run && srcs.length > 0 && !run.warn_count && <small>{run.ai_partial ? `AI đọc thử ${run.ai_partial} dòng đầu` : `đủ ${res.source_rows ? Math.round((run.filled / res.source_rows) * 100) : 0}% dòng`}</small>}
      </span>
      <span className="cr-lv-cell">
        <span className="cr-why" title={it.evidence?.length ? it.evidence.join('\n') : undefined}><span className={'cv-lv ' + lv.cls}>{lv.label}</span><span className={run?.warn_count ? 'cr-warn' : ''}>{why}</span></span>
        {open && (
          <span className="cr-acts">
            <button type="button" className="cr-qa" onClick={() => onPatch({ state: 'confirmed' })}>{srcs.length || it.transform.kind === 'const' ? 'Đồng ý' : 'Để trống'}</button>
            {(srcs.length > 0 || it.transform.kind === 'const') && <button type="button" className="cr-qa" onClick={() => onPick('')}>Để trống</button>}
            {alt && !multi && <button type="button" className="cr-qa" onClick={() => onPick(alt.source)}>{`Dùng ${alt.source}`}</button>}
          </span>
        )}
      </span>
    </div>
  );
}

interface Props {
  res: ConvAnalysis; src: File; tpl: File; sheets?: Sheets; saved?: SavedConvert | null; initial?: ConvertDraft | null;
  onDraft?: (d: ConvertDraft) => void; onNext?: (m: MappingItem[]) => void; onBack: () => void;
}

export function ConvertReview({ res, src, tpl, sheets = AUTO_SHEETS, saved = null, initial = null, onDraft, onNext, onBack }: Props): JSX.Element {
  const [items, setItems] = useState<ReviewItem[]>(() => initial?.items ?? (saved ? withSaved(toItems(res), saved, res.source_columns) : toItems(res)));
  const [past, setPast] = useState<ReviewItem[][]>([]);
  const [run, setRun] = useState<PreviewResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [rules, setRules] = useState<ConvRule[]>([]);
  const logEnd = useRef<HTMLDivElement>(null);
  const [msgs, setMsgs] = useState<ChatMsg[]>(initial?.msgs ?? []);
  const [assisted, setAssisted] = useState(initial?.assisted ?? false);
  const [aiBusy, setAiBusy] = useState(false);
  const [draft, setDraft] = useState('');
  const [pickedTab, setPickedTab] = useState<'need' | 'done' | 'notes' | 'unused' | null>(null);
  const [events, setEvents] = useState<JournalEvent[]>(initial?.events ?? []);
  const [focus, setFocus] = useState<ChatFocus | null>(null);
  const rulesRef = useRef<ConvRule[]>([]);
  const draftRef = useRef<HTMLTextAreaElement>(null);
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const forwarded = useRef(initial?.forwarded ?? false);
  const sig = JSON.stringify(toMapping(items));

  useEffect(() => { onDraft?.({ items, msgs, assisted, forwarded: forwarded.current, events }); }, [items, msgs, assisted, events]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { let dead = false; listRules().then((r) => { if (!dead) { setRules(r); rulesRef.current = r; } }).catch(() => undefined); return () => { dead = true; }; }, []);

  /** Ghi nhật ký: so từng cột trước / sau một thay đổi rồi ghi một câu cho AI đọc ở các lượt sau (AI đã làm gì, người dùng sửa gì). */
  const log = (before: ReviewItem[], after: ReviewItem[], who: 'ban' | 'tro_ly' | 'hoan_tac', why: Record<string, string> = {}, coalesce = false): void => {
    const old = new Map(before.map((i) => [i.target, i]));
    const add: JournalEvent[] = [];
    for (const it of after) {
      const o = old.get(it.target);
      if (!o || (sameMap(o, it) && o.state === it.state)) continue;
      const now = describeMapping(it, rulesRef.current), was = describeMapping(o, rulesRef.current);
      const viec = who === 'tro_ly' ? `Trợ lý AI tự áp dụng: ${now} (trước đó: ${was})${why[it.target] ? `. Lý do: ${why[it.target]}` : ''}`
        : who === 'hoan_tac' ? `Người dùng hoàn tác, quay về: ${now} (bỏ: ${was})`
        : sameMap(o, it) ? (it.state === 'confirmed' ? `Người dùng đồng ý cách đang nối: ${now}` : `Trạng thái đổi thành ${it.state}`)
        : `Người dùng tự sửa: ${now} (trước đó: ${was})`;
      add.push({ cot: it.target, viec: viec.slice(0, 220) });
    }
    if (!add.length) return;
    setEvents((E) => {
      let base = E;
      if (coalesce) {  // gõ tham số từng phím: chỉ giữ câu mới nhất của cột đó
        const last = E[E.length - 1];
        if (last && add.length === 1 && last.cot === add[0].cot && last.viec.startsWith('Người dùng tự sửa')) base = E.slice(0, -1);
      }
      return [...base, ...add].slice(-200);
    });
  };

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
  /** Mọi thay đổi đi qua đây để "Hoàn tác" quay lại được (tối đa 30 bước). quiet = gõ tham số, không chồng thêm bước hoàn tác cho từng phím. */
  const apply = (f: (L: ReviewItem[]) => ReviewItem[], quiet = false, who: 'ban' | 'hoan_tac' = 'ban'): void => {
    const cur = itemsRef.current;
    if (!quiet) setPast((P) => [...P.slice(-29), cur]);
    const next = f(cur);
    log(cur, next, who, {}, quiet);
    setItems(next);
  };
  const undo = (): void => { const last = past[past.length - 1]; if (!last) return; setPast((P) => P.slice(0, -1)); log(itemsRef.current, last, 'hoan_tac'); setItems(last); };
  const patch = (target: string, p: Partial<ReviewItem>, quiet = false): void => apply((L) => L.map((i) => (i.target === target ? { ...i, ...p } : i)), quiet);
  const pickSource = (it: ReviewItem, val: string): void => {
    if (!val) return patch(it.target, { source: null, sources: undefined, transform: { kind: 'empty' }, state: 'edited' });
    const c = it.candidates.find((x) => x.source === val);
    patch(it.target, { source: val, sources: undefined, transform: c?.transform ?? { kind: 'copy' }, state: 'edited' });
  };
  const confirmWn = (): void => apply((L) => L.map((i) => (i.state === 'ai' && i.level === 'wn' ? { ...i, state: 'confirmed' } : i)));
  const emptyAll = (): void => apply((L) => L.map((i) => (i.state === 'ai' && !i.source && i.transform.kind !== 'const' ? { ...i, state: 'confirmed' } : i)));

  const push = (...m: ChatMsg[]): void => { setMsgs((M) => [...M, ...m]); setTimeout(() => logEnd.current?.scrollIntoView({ block: 'end' }), 0); };

  /** Áp dụng ngay đề xuất của trợ lý. Đề xuất chạy thử sạch (có dữ liệu, không cảnh báo) thành "AI đã nối" và rời khỏi danh sách cần xem;
      đề xuất có cảnh báo vẫn được điền nhưng giữ lại để người dùng xem. Đề xuất "để trống" không đè lên gì. Mỗi lần có một nút Hoàn tác riêng. */
  const applyAssist = (reply: string, changes: ConvAssistChange[], tools: string[] = [], about?: string): void => {
    const before = itemsRef.current;
    const by = new Map(changes.filter((c) => c.source || (c.sources?.length ?? 0) > 1).map((c) => [c.target, c]));
    let clean = 0;
    const next = before.map((it) => {
      const c = by.get(it.target);
      if (!c) return it;
      const ok = c.filled > 0 && c.warn_count === 0;
      if (ok) clean++;
      return { ...it, source: c.source, sources: c.sources && c.sources.length > 1 ? c.sources : undefined, transform: c.transform,
        reason: (c.reason ? 'AI: ' + c.reason : 'AI đọc giá trị'), state: ok ? 'auto' as const : 'ai' as const, level: ok ? it.level : 'wn' as const, convention: false };
    });
    if (by.size) { setPast((P) => [...P.slice(-29), before]); log(before, next, 'tro_ly', Object.fromEntries(changes.map((c) => [c.target, c.reason]))); setItems(next); }
    const tail = by.size ? ` Đã tự áp dụng ${by.size} thay đổi${by.size - clean ? `, ${by.size - clean} chỗ còn cảnh báo nên vẫn để bạn xem` : ''}.` : '';
    push({ who: 'ai', text: reply + tail, changes: by.size ? [...by.values()] : undefined, st: by.size ? 'applied' : undefined, undo: by.size ? before : undefined,
      tools: tools.length ? tools : undefined, about });
  };
  const undoMsg = (i: number): void => {
    const m = msgs[i];
    if (!m?.undo) return;
    apply(() => m.undo!, false, 'hoan_tac');
    setMsgs((M) => M.map((x, k) => (k === i ? { ...x, st: 'dropped' } : x)));
  };

  /** Câu lệnh đơn giản hiểu ngay trên máy, dùng khi chưa gọi được AI: "… lấy từ …", "… để trống", "xác nhận hết". */
  const local = (t: string): string | null => {
    const q = fold(t);
    const its = itemsRef.current;
    const target = longest(q, its.map((i) => i.target));
    if (/xac nhan (het|tat ca)|dong y het/.test(q)) { confirmWn(); return 'Đã đồng ý với các đề xuất còn lại của AI. Cột chưa có nguồn bạn vẫn cần chọn hoặc để trống.'; }
    if (target && /(de|bo) trong/.test(q)) { pickSource(its.find((i) => i.target === target)!, ''); return `Đã để trống cột ${target}.`; }
    if (target && /\b(tu|lay)\b/.test(q)) {
      const source = longest(q.slice(q.search(/\b(tu|lay)\b/)), res.source_columns);
      const col = source ? res.source_columns.find((c) => fold(c) === fold(source)) : undefined;
      if (!col) return `Mình không thấy cột nào trong file khớp với câu của bạn. Cột có sẵn: ${res.source_columns.slice(0, 6).join(', ')}…`;
      pickSource(its.find((i) => i.target === target)!, col);
      return `Đã nối ${target} ← ${col}. Kết quả chạy thử đang tính lại.`;
    }
    return null;
  };

  /** Nhật ký gửi kèm mỗi câu: với từng cột, AI lúc phân tích đã nối gì (chắc bao nhiêu, vì sao), trạng thái hiện tại và 6 việc gần nhất. */
  const journalNow = (): JournalEntry[] => {
    const first = new Map(res.proposals.map((p) => [p.target, p]));
    return itemsRef.current.map((it) => {
      const p = first.get(it.target);
      return {
        cot: it.target, trang_thai: it.state,
        ...(p ? { ai_dau: { nguon: (p.sources && p.sources.length > 1 ? p.sources.join(' + ') : p.source) ?? '', cach: describeMapping(p, rulesRef.current), chac: Math.round(p.score * 100), ly_do: p.reason.slice(0, 160) } } : {}),
        su_kien: events.filter((e) => e.cot === it.target).slice(-6).map((e) => ({ viec: e.viec }))
      };
    });
  };

  /** Gửi cho trợ lý: V-LLM đọc hồ sơ các cột và đề xuất; đề xuất hợp lệ được áp dụng ngay (có Hoàn tác). */
  const ask = (text: string, shown?: string, silent = false): void => {
    const t = text.trim();
    if (aiBusy || (!t && !shown)) return;
    setDraft('');
    const about = silent ? null : focus;
    if (!silent) push({ who: 'me', text: shown ?? t, about: about?.cot });
    if (/xac nhan (het|tat ca)|dong y het/.test(fold(t))) return push({ who: 'ai', text: local(t) ?? '' });
    setAiBusy(true);
    const hist = msgs.filter((m) => m.text).slice(-6).map((m) => ({ role: m.who === 'me' ? 'user' as const : 'assistant' as const, text: m.text }));
    assistConvert(src, tpl, toMapping(itemsRef.current), t, hist, sheets, journalNow(), about)
      .then((r) => applyAssist(r.reply, r.changes, r.tools ?? [], about?.cot))
      .catch((e: Error) => push({ who: 'ai', text: (silent ? 'Mình chưa gọi được AI để xử lý các cột chưa chắc, bạn chọn giúp ở bảng bên trái nhé.' : (local(t) ?? 'Mình chưa hiểu câu này. Thử: "Mã DA lấy từ Epic Key", "Ngân sách để trống" hoặc "đồng ý hết".')) + ` (${e.message})` }))
      .finally(() => setAiBusy(false));
  };

  // Mở màn này lần đầu: còn cột AI chưa chắc thì trợ lý tự đọc giá trị và xử lý (không hỏi lại khi quay về từ bước 3, không chạy với cách chuyển đã lưu)
  const started = useRef(false);   // React StrictMode chạy effect hai lần ở bản dev: không được hỏi AI hai lần
  useEffect(() => {
    if (assisted || started.current) return;
    started.current = true;
    setAssisted(true);
    const unsure = items.filter((i) => needsAttention(i));
    const aiRead = res.ai?.mode === 'vllm' && !res.ai.errors.length;  // AI đã đọc giá trị lúc phân tích: chỗ còn lại là chỗ thật sự chưa chắc, không hỏi lại
    if (!saved && !aiRead && unsure.length) ask(`Xử lý giúp các cột mẫu AI chưa chắc: ${unsure.map((i) => i.target).join(', ')}. Cột nào không có nguồn thì để trống.`, undefined, true);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const need = items.filter((i) => needsAttention(i, runs.get(i.target)));
  const done = items.filter((i) => !needsAttention(i, runs.get(i.target)));
  const nAuto = done.filter((i) => i.state === 'ai' || i.state === 'auto').length;

  // Không còn chỗ nào AI chưa chắc (và chạy thử đã xong): tự sang bảng tính, chỉ một lần cho mỗi cặp file
  useEffect(() => {
    if (forwarded.current || !onNext || aiBusy || busy || !run || err || need.length) return;
    forwarded.current = true;
    onDraft?.({ items, msgs, assisted, forwarded: true });
    onNext(toMapping(items));
  }, [need.length, run, busy, aiBusy, err]); // eslint-disable-line react-hooks/exhaustive-deps

  const ai = res.ai;
  const aiNote = !ai ? [] : ai.mode === 'vllm'
    ? [{ level: ai.errors.length ? 'warn' : 'info', who: 'AI',
         message: `Đã đọc giá trị và nối ${ai.answered}/${ai.total} cột mẫu trong ${ai.batches} lượt${ai.pack_level ? ' (file lớn nên chỉ gửi một phần giá trị mỗi cột)' : ''}.`
           + (ai.errors.length ? ` Có lượt bị lỗi (${ai.errors[0]}), các cột đó dùng bộ so khớp bằng luật.` : '') }]
    : [{ level: 'info', who: 'AI', message: 'V-LLM chưa bật nên các cột được nối bằng bộ so khớp bằng luật. Đặt AI_MODE=vllm để AI đọc giá trị từng cột.' }];
  const pivot = (res.source_profile?.warnings ?? []).find((w) => w.code === 'VERTICAL_FORM');
  const warnings = [
    ...aiNote,
    ...(res.source_profile?.warnings ?? []).map((w) => ({ ...w, who: 'File dữ liệu' })),
    ...(res.template_profile?.warnings ?? []).map((w) => ({ ...w, who: 'Mẫu' }))
  ];
  const chips: { t: string; go: () => void }[] = need.length ? [
    { t: 'Nhờ AI xử lý lại các chỗ chưa chắc', go: () => ask(`Xử lý giúp các cột mẫu AI chưa chắc: ${need.map((i) => i.target).join(', ')}.`, 'Xử lý lại giúp mình các chỗ chưa chắc') },
    ...(need.some((i) => i.state === 'ai' && i.level === 'wn') ? [{ t: 'Đồng ý hết với AI', go: () => ask('đồng ý hết') }] : [])
  ] : [];
  const used = new Set(items.flatMap((i) => i.sources ?? (i.source ? [i.source] : [])));
  const unused = res.source_columns.filter((c) => !used.has(c));
  const nWn = need.filter((i) => i.state === 'ai' && i.level === 'wn').length;
  const nNo = need.filter((i) => i.state === 'ai' && !i.source && i.transform.kind !== 'const').length;
  type Tab = 'need' | 'done' | 'notes' | 'unused';
  const tabs: { k: Tab; label: string; n: number; tone: string; ic: string }[] = [
    { k: 'need', label: 'Cần bạn xem', n: need.length, tone: 'wn', ic: 'M12 8v5M12 16.5v.5M10.3 3.9L2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z' },
    { k: 'done', label: 'AI đã tự nối', n: done.length, tone: 'ok', ic: 'M5 12.5l4.5 4.5L19 7.5' },
    { k: 'notes', label: 'Ghi chú về file', n: warnings.length, tone: 'nt', ic: 'M6 3.5h8l4 4V20a.5.5 0 0 1-.5.5h-11A.5.5 0 0 1 6 20zM9 12h6M9 16h4' },
    { k: 'unused', label: 'Cột chưa dùng', n: unused.length, tone: 'nt', ic: 'M4 6h16M4 12h10M4 18h6' }
  ];
  const tab: Tab = pickedTab ?? (need.length ? 'need' : 'done');
  const setTab = (t: Tab): void => setPickedTab(t);
  const row = (it: ReviewItem, open: boolean): JSX.Element => (
    <ReviewRow key={it.target} it={it} items={items} run={runs.get(it.target)} res={res} rules={rules} open={open}
      onPatch={(p, quiet) => patch(it.target, p, quiet)} onPick={(v) => pickSource(it, v)}
      selected={focus?.cot === it.target} onSelect={(f) => { setFocus((F) => (F?.cot === f.cot ? null : f)); draftRef.current?.focus(); }} />
  );

  return (
    <><div className="gridwrap gut iv cr-iv"><div className="cr-wrap">
      <header className="cr-head">
        <p className="cr-step"><button type="button" className="cr-back" onClick={onBack}>← Đổi file</button><span>{`Bước 2 · AI nối cột · ${res.template_columns.length} cột mẫu · ${res.source_rows} dòng dữ liệu`}</span></p>
        <h1 className="cr-h1">{aiBusy ? 'AI đang xử lý các cột chưa chắc…' : need.length ? `Còn ${need.length} chỗ AI chưa chắc, bạn chọn giúp` : 'AI đã nối xong'}</h1>
        <p className="cr-sub">{`AI đã tự nối ${nAuto}/${items.length} cột${saved ? ` · dùng lại cách chuyển “${saved.name}”` : ''}. Chỉ những chỗ AI chưa chắc mới hiện ở đây.`}</p>
        {res.ai?.self_check && (res.ai.self_check.fixed.length > 0 || res.ai.self_check.flagged.length > 0) && (
          <p className="cr-check" title="Sau khi nối, AI đọc lại vài dòng kết quả của mỗi cột như người duyệt">
            {`AI đã tự kiểm ${res.ai.self_check.checked} cột`}
            {res.ai.self_check.fixed.length > 0 && <>{' · tự sửa '}<b>{res.ai.self_check.fixed.join(', ')}</b></>}
            {res.ai.self_check.flagged.length > 0 && <>{' · nghi sai, cần bạn xem '}<b>{res.ai.self_check.flagged.join(', ')}</b></>}
          </p>
        )}
        {pivot && <p className="cr-pivot"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h6v16H4zM14 4h6v6h-6zM14 14h6v6h-6zM10 12h4" /></svg>{pivot.message}</p>}
      </header>

      <section className="cr-card" aria-label="Kết quả AI nối cột">
        <div className="cr-tool">
          <div className="cr-tabs" role="tablist" aria-label="Nhóm cột">
            {tabs.map((t) => (
              <button key={t.k} type="button" role="tab" aria-selected={tab === t.k} title={t.k === 'unused' ? `${unused.length}/${res.source_columns.length} cột của file dữ liệu chưa dùng` : undefined} className={'cr-tabb ' + t.tone + (tab === t.k ? ' on' : '')} onClick={() => setTab(t.k)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d={t.ic} /></svg>{t.label}<b>{t.n}</b>
              </button>
            ))}
          </div>
          <span className="cr-sp" />
          <button type="button" className="cr-qa" disabled={!past.length} onClick={undo} title="Quay lại trước thay đổi gần nhất">↶ Hoàn tác</button>
          {nNo > 1 && <button type="button" className="cr-qa" onClick={emptyAll}>{`Để trống ${nNo} cột không có nguồn`}</button>}
          {nWn > 0 && <button type="button" className="cr-qa" onClick={confirmWn}>{`Đồng ý ${nWn} đề xuất của AI`}</button>}
        </div>
        {(tab === 'need' || tab === 'done') && (
          <div className="cr-tb" role="table" key={tab}>
            <div className="cr-tr hd" role="row"><span>Cột trong mẫu</span><span>Lấy từ cột · cách xử lý</span><span>Ví dụ dòng đầu</span><span>{tab === 'need' ? 'AI cần bạn xem gì' : 'AI đã làm gì'}</span></div>
            <div className="cr-body">
              {tab === 'need' && need.map((it) => row(it, true))}
              {tab === 'need' && !need.length && <p className="iv-empty cr-none">{aiBusy ? 'AI đang đọc giá trị các cột…' : 'Không còn chỗ nào AI chưa chắc. Bấm Tiếp để mở bảng tính.'}</p>}
              {tab === 'done' && done.map((it) => row(it, false))}
              {tab === 'done' && !done.length && <p className="iv-empty cr-none">Chưa có cột nào AI tự nối chắc chắn.</p>}
            </div>
          </div>
        )}
        {tab === 'notes' && (
          <ul className="cr-warns">{warnings.map((w, i) => <li key={i} className={w.level}><b>{w.who}</b><span>{w.message}</span></li>)}
            {!warnings.length && <li><span>Không có ghi chú nào về hai file.</span></li>}</ul>
        )}
        {tab === 'unused' && (
          <div className="cr-unused" aria-label="Cột của file dữ liệu chưa dùng">
            <div className="cr-chips">{unused.map((c) => <span key={c} className="cr-chip" title={c}>{c}</span>)}</div>
            <p>{unused.length ? 'Không cột mẫu nào đang lấy từ các cột này. Muốn dùng thì chọn ở ô "Lấy từ cột" của cột mẫu tương ứng.' : 'Mọi cột của file dữ liệu đều đã được dùng.'}</p>
          </div>
        )}
      </section>

      <div className="cr-bar" role="region" aria-label="Chạy thử nhanh">
        <span className="cr-dot" aria-hidden="true" />
        <span className="cr-run" role="status">
          {err ? <span className="cr-warn">{err}</span> : run
            ? <><b>Chạy thử nhanh ở nền:</b>{` ${run.rows_in} dòng → ${run.rows_out} dòng · ${run.warnings_total} cảnh báo.`}{busy ? ' Đang tính lại…' : ''}</>
            : 'Đang chạy thử nhanh…'}
        </span>
        <button type="button" className="btn pri cv-go" disabled={!run || !!err || !onNext || aiBusy} title={need.length ? `Còn ${need.length} chỗ AI chưa chắc, các chỗ đó giữ theo đề xuất hiện tại` : undefined} onClick={() => { forwarded.current = true; onNext?.(toMapping(items)); }}>Tiếp: mở bảng tính</button>
      </div>
    </div></div>
    <PanelShell k="cvai" cls="phub phai" label="Trợ lý AI">
      <div className="ph2"><b className="phtitle">Trợ lý AI</b><PnExpand k="cvai" /></div>
      <div className="hbd"><div className="aiwrap">
        <div className="askai">AI tự nối các cột chắc chắn và tự đọc giá trị để xử lý phần còn lại. Bấm vào một cột bên trái để chọn, rồi gõ điều bạn muốn sửa ở đây. AI nhớ những gì nó đã làm và những gì bạn đã sửa.</div>
        {msgs.map((m, i) => (m.who === 'me' ? <div key={i} className="askme">{m.about && <small className="cr-about">{`Cột ${m.about}`}</small>}{m.text}</div> : (
          <div key={i} className="askai">
            {m.tools && m.tools.length > 0 && <small className="cr-tools" title={m.tools.join('\n')}>{`AI đã tự tra: ${m.tools.slice(0, 4).join(' · ')}${m.tools.length > 4 ? ` · +${m.tools.length - 4}` : ''}`}</small>}
            {m.text}
            {m.changes && m.changes.length > 0 && (
              <div className="cr-prop">
                <ul>{m.changes.slice(0, 12).map((c) => (
                  <li key={c.target}>
                    <div className="cr-ph"><b>{c.target}</b><span>←</span><b>{c.sources && c.sources.length > 1 ? c.sources.join(' + ') : c.source ?? 'Để trống'}</b>
                      {c.source && <small>{c.transform.kind === 'rule' ? (rules.find((r) => r.rule_id === c.transform.rule)?.name ?? c.transform.rule) : TRANSFORM_LABEL[c.transform.kind] ?? c.transform.kind}</small>}</div>
                    {(c.before || c.after) && <div className="cr-pv">{c.before || '(trống)'} → <b>{c.after || '(trống)'}</b></div>}
                    {c.reason && <em>{c.reason}</em>}
                    {c.warn_count > 0 && <span className="cr-warn">{c.warn_count} dòng cảnh báo</span>}
                  </li>
                ))}</ul>
                {m.changes.length > 12 && <small>{`…và ${m.changes.length - 12} thay đổi khác`}</small>}
                {m.st === 'applied'
                  ? <div className="cr-propa"><small className="cr-propd">{`✓ Đã áp dụng ${m.changes.length} thay đổi`}</small>{m.undo && <button type="button" className="btn sm" onClick={() => undoMsg(i)}>Hoàn tác</button>}</div>
                  : <small className="cr-propd">{m.st === 'dropped' ? 'Đã hoàn tác' : ''}</small>}
              </div>
            )}
          </div>
        )))}
        {aiBusy && <div className="askai cr-think" role="status">AI đang xem lại cột, chạy thử rồi mới trả lời…</div>}
        <div ref={logEnd} />
      </div></div>
      {chips.length > 0 && <div className="aisug" role="group" aria-label="Gợi ý"><div className="aisugs">{chips.map((c) => <button key={c.t} type="button" className="aisp" title={c.t} disabled={aiBusy} onClick={c.go}><span>{c.t}</span></button>)}</div></div>}
      <div className="aiin">
        {focus && (
          <div className="cr-focus" role="status">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4" /></svg>
            <span>Đang nói về cột <b>{focus.cot}</b>{focus.gia_tri ? <> · đang ra <q>{focus.gia_tri}</q></> : null}</span>
            <button type="button" aria-label="Bỏ chọn cột" onClick={() => setFocus(null)}>×</button>
          </div>
        )}
        <textarea ref={draftRef} rows={1} aria-label="Hỏi hoặc sửa cách nối bằng lời" placeholder={focus ? `Ví dụ: bỏ chữ GSM, chỉ lấy phần trước ngoặc…` : 'Bấm một cột bên trái rồi gõ, hoặc: KPI tách từ Description theo nhãn KPI'} value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(draft); } }} />
        <div className="r"><small>AI tự áp dụng; bấm Hoàn tác ở từng tin nhắn để bỏ.</small><button type="button" aria-label="Gửi" disabled={aiBusy || !draft.trim()} onClick={() => ask(draft)}>↑</button></div>
      </div>
    </PanelShell></>
  );
}
