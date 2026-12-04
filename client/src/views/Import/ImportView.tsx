/* Bước 1 · Nhập file: dữ liệu thật từ máy chủ (upload, lịch sử, mở lại phiên) + cấu hình mapping (mpBar) và đổi nguồn cột (mapQuick).
   Ba trạng thái: trước khi nạp, đang đọc, đã nạp. */
import { type ChangeEvent, type DragEvent, useRef, useState } from 'react';
import { FIELDS } from '@/data/constants';
import { displayText, fieldById } from '@/lib/cell';
import { importFound, importResults } from '@/lib/importSteps';
import { pvBytes, pvCol, pvNum } from '@/lib/xlsx';
import { inBrowser, now, rowsOf, useAppState } from '@/store';
import {
  goStep, histToggle, IMPORT_STEPS, impCancel, mpCloneProfile, mpCurrent, mpDeleteProfile, mpPick, mpQuickChange, mpSaveNew, mpSaveOpen,
  mpSetDefault, mpUpdateProfile, pvGo, pvSetFs, pvSetSheet, pvStage, reopenSession, setImpF, setReplaceFile, skipImportWait, srcBase
} from '@/store/actions/flow';
import { verOpen, wkName } from '@/store/actions/versions';
import { vKey, vNum } from '@/lib/versions';
import type { AppState, Field, FieldId, PreviewFile, PreviewSheet, Row } from '@/types';
import { FileIcon, IcExpand, IcStroke, IcUpload } from '@/components/common/Icons';
import { ConvertPanel, ConvertSaved, FlowHead, type Flow } from './ConvertFlow';
import { ConvertReview } from './ConvertReview';
import { ConvertRun } from './ConvertRun';
import { backToFiles, clearFiles, patchConvert, startConvert, useConvertUi } from '@/store/convertUi';
import { FilePreviewModal } from './FilePreviewModal';
import { SavedTables } from '@/views/Custom/SavedTables';
import { Shimmer, SlidingNumber, useHighlight } from '@/components/common/Fx';

const SYSTEM_MAPPING_ID = 'map_default_pmo_49col';
const ACCEPT = '.csv,.tsv,.xlsx,.xlsm';
const p2 = (n: number): string => String(n).padStart(2, '0');
const fileKind = (f: PreviewFile): 'csv' | 'xls' => (f.kind ? (f.kind === 'csv' ? 'csv' : 'xls') : /^(csv|tsv)$/.test(f.ext) ? 'csv' : 'xls');

/** Ghi chú nhỏ cạnh ô chọn nguồn: cột có quy tắc tách / tính riêng chỉ chạy khi giữ nguồn mặc định. */
const FIELD_NOTE: Partial<Record<FieldId, string>> = {
  mang: 'Tự lấy theo mã DA trong danh mục mẫu',
  ma: 'Tách mã DA ở đầu cột, dùng ghép dòng',
  viec: 'Tên việc sau mã DA',
  muctieu: 'Phần trước mục MILESTONE',
  milestone: 'Phần sau mục MILESTONE',
  tt1: 'Tự tính từ Trạng thái, Tiến độ, Hạn',
  ...Object.fromEntries(['w1ht', 'w1kh', 'w1vd', 'w2ht', 'w2kh', 'w2vd', 'ht', 'kh', 'vd', 'w4ht', 'w4kh', 'w4vd'].map((f) => [f, 'Tách theo tuần từ Progress Report']))
};

function onPick(e: ChangeEvent<HTMLInputElement>): void {
  const f = e.target.files?.[0];
  e.target.value = '';
  if (f) void pvStage(f);
}
const FileInput = (): JSX.Element => <input id="csv" type="file" accept={ACCEPT} style={{ position: 'absolute', width: 1, height: 1, opacity: 0 }} onChange={onPick} />;

/* ô kéo thả: thả file vào thì xem trước */
const dz = {
  onDragOver: (e: DragEvent<HTMLDivElement>): void => { e.preventDefault(); e.currentTarget.classList.add('over'); },
  onDragLeave: (e: DragEvent<HTMLDivElement>): void => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) e.currentTarget.classList.remove('over'); },
  onDrop: (e: DragEvent<HTMLDivElement>): void => { e.preventDefault(); e.currentTarget.classList.remove('over'); void pvStage(e.dataTransfer?.files?.[0]); }
};

function Drop({ s }: { s: AppState }): JSX.Element {
  const f = s.pv;
  if (f && !f.done) {
    const bad = !!f.err;
    return (
      <div className="iv-drop iv-staged" id="dropzone" {...dz}>
        <div className="iv-file">
          <FileIcon kind={fileKind(f)} />
          <div className="iv-fn"><b title={f.name}>{f.name}</b><small>{pvBytes(f.size)}</small></div>
          <label className="iv-change" htmlFor="csv">Chọn file khác</label><FileInput />
        </div>
        <PvCard s={s} embedded />
        {bad && <p className="iv-err" role="alert">{f.err}</p>}
        {s.importErr && <p className="iv-err" role="alert">{s.importErr}</p>}
      </div>
    );
  }
  return (
    <div className="iv-drop" id="dropzone" {...dz}>
      <span className="iv-dropic" aria-hidden="true"><IcUpload /></span>
      <p className="iv-droptx"><b className="iv-idle">Kéo file export từ Jira vào đây</b><b className="iv-overt">Thả để xem trước file</b><span>hoặc</span></p>
      <label className="btn pri iv-pick" htmlFor="csv">Chọn file CSV / Excel</label><FileInput />
      <small className="iv-fmt">.csv, .tsv, .xlsx, .xlsm · tối đa 50 MB</small>
    </div>
  );
}

/** Thanh nổi ở đáy màn khi đã chọn file: nút chính luôn trong tầm mắt, không bị khung xem trước đẩy xuống. */
function FloatBar({ s }: { s: AppState }): JSX.Element | null {
  const f = s.pv;
  if (!f || f.done) return null;
  const bad = !!f.err, busy = f.loading, sh = f.sheets?.length ? f.sheets[Math.min(s.pvSheet, f.sheets.length - 1)] : null;
  return (
    <div className="iv-float" role="region" aria-label="File đã chọn">
      <FileIcon kind={fileKind(f)} />
      <div className="iv-fn"><b title={f.name}>{f.name}</b><small>{sh ? pvNum(sh.nData) + ' dòng · ' + pvNum(sh.nCols) + ' cột' : pvBytes(f.size)}</small></div>
      <button className="btn pri iv-go" onClick={pvGo} disabled={bad || busy || s.busy}>{busy ? 'Đang mở…' : s.busy ? 'Đang đọc…' : 'Đọc file này'}</button>
    </div>
  );
}

/** "Lần nhập gần nhất": lịch sử thật từ máy chủ; mở lại một phiên không cần tải file lên lần nữa. */
function Recent({ s }: { s: AppState }): JSX.Element {
  const L = s.impHist[0], mine = s.versions.filter((v) => v.snap && v.mine && !v.deleted).slice(0, 3);
  const kind = (name: string): 'csv' | 'xls' => (/\.(xlsx|xlsm)$/i.test(name) ? 'xls' : 'csv');
  return (
    <>
      <section className="iv-card" aria-labelledby="iv-recent-h">
        <h2 id="iv-recent-h" className="iv-h2">Lần nhập gần nhất</h2>
        {L ? (
          <>
            <div className="iv-last">
              <FileIcon kind={kind(L.name)} />
              <div className="iv-fn"><b title={L.name}>{L.name}</b><small>{[L.wk, L.at, L.prj ? L.prj + ' dự án' : ''].filter(Boolean).join(' · ')}</small></div>
            </div>
            <button className="btn iv-reopen" disabled={s.busy} onClick={() => void reopenSession(L.session_id)}>Nhập lại file này</button>
          </>
        ) : <p className="iv-empty">Chưa có lần nhập nào. File bạn nhập sẽ hiện ở đây để tuần sau mở lại nhanh.</p>}
        {s.impHist.length > 1 && <button className="iv-more" onClick={histToggle} aria-expanded={s.histOpen}>{(s.histOpen ? 'Ẩn' : 'Xem') + ' ' + (s.impHist.length - 1) + ' file cũ hơn'}</button>}
        {s.histOpen && (
          <ul className="iv-old">{s.impHist.slice(1).map((x) => (
            <li key={x.session_id}><button disabled={s.busy} onClick={() => void reopenSession(x.session_id)}><span title={x.name}>{x.name}</span><small>{x.at.split(' ')[0]}</small></button></li>
          ))}</ul>
        )}
      </section>
      {mine.length > 0 && (
        <section className="iv-card" aria-labelledby="iv-saved-h">
          <h2 id="iv-saved-h" className="iv-h2">Bản đã chốt trên hệ thống</h2>
          <ul className="iv-old">{mine.map((v) => (
            <li key={vKey(v)}><button onClick={() => verOpen(vKey(v))}><span><b>{'v' + vNum(v)}</b>{' ' + wkName(v.wk, true)}</span><small>{'chốt ' + v.at + ' · ' + v.by}</small></button></li>
          ))}</ul>
        </section>
      )}
    </>
  );
}

function PvMini({ sh }: { sh: PreviewSheet }): JSX.Element {
  const R = Math.min(sh.rows.length, 60), C = Math.min(Math.max(sh.nCols, 1), 14), cs = Array.from({ length: C }, (_x, j) => j);
  return (
    <table style={{ width: 34 + C * 104 }}>
      <colgroup><col style={{ width: 34 }} />{cs.map((j) => <col key={j} style={{ width: 104 }} />)}</colgroup>
      <tbody>
        <tr><th className="rn" />{cs.map((j) => <th key={j}>{pvCol(j)}</th>)}</tr>
        {sh.rows.slice(0, R).map((row, i) => (
          <tr key={i} className={i === 0 ? 'hr' : undefined}><th className="rn">{i + 1}</th>{cs.map((j) => <td key={j}>{String(row[j] ?? '').slice(0, 40)}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

/** Khung xem trước file đang chọn (pvCard 'pre'); chưa chọn file thì không hiện gì.
 *  embedded: nằm trong thẻ file ở ô kéo thả, tên file đã hiện phía trên nên bỏ phần đầu. */
function PvCard({ s, embedded = false }: { s: AppState; embedded?: boolean }): JSX.Element | null {
  const f = s.pv;
  if (!f) return null;
  const head = (fs: boolean): JSX.Element | null => embedded ? null : (
    <div className="pvhd"><FileIcon kind={f.kind === 'csv' ? 'csv' : 'xls'} /><div className="pvfn"><b title={f.name}>{f.name}</b><small>{pvBytes(f.size)}</small></div>
      {fs && <button className="pvfsb" onClick={() => pvSetFs(true)} aria-label="Xem toàn màn hình" title="Xem toàn màn hình"><IcExpand /></button>}</div>
  );
  if (f.loading) return <section className="pvc" aria-label="Xem trước file">{head(false)}<div className="pvempty"><span className="spin" aria-hidden="true" /><p role="status">Đang đọc file để xem trước…</p></div></section>;
  if (f.err || !f.sheets) return embedded ? null : <section className="pvc" aria-label="Xem trước file">{head(false)}<div className="pvempty err"><p role="alert">{f.err}</p></div></section>;
  const k = Math.min(s.pvSheet, f.sheets.length - 1), sh = f.sheets[k];
  return (
    <section className="pvc" aria-label="Xem trước file">
      {head(true)}
      <div className="pvscreen" style={{ height: Math.min(200, Math.max(116, Math.round((Math.min(sh.rows.length, 16) + 1) * 26 * 0.6) + 16)) }}>
        <div className="pvmini">{sh.rows.length ? <PvMini sh={sh} /> : null}</div>
        {!sh.rows.length && <div className="pvempty" style={{ position: 'absolute', inset: 0 }}><p>Sheet này đang trống.</p></div>}
        <button className="pvhit" onClick={() => pvSetFs(true)} aria-label="Mở xem trước toàn màn hình"><span className="pvopen"><IcExpand />Toàn màn hình</span></button>
      </div>
      <div className="pvft">
        <span><b>{pvNum(sh.nData)}</b> dòng · <b>{pvNum(sh.nCols)}</b> cột</span><span className="pvsp" />
        {f.sheets.length > 1 && (
          <select className="sel pvsel" aria-label="Chọn sheet" value={k} onChange={(e) => pvSetSheet(+e.target.value)}>
            {f.sheets.map((x, j) => <option key={j} value={j}>{x.name}</option>)}
          </select>
        )}
      </div>
    </section>
  );
}

function PreLoad({ s }: { s: AppState }): JSX.Element {
  const files = useConvertUi((x) => x.files);
  const [flow, setFlowRaw] = useState<Flow>(files ? 'any' : 'jira');
  const setFlow = (f: Flow): void => { setFlowRaw(f); if (f === 'jira') clearFiles(); };
  const review = useConvertUi((x) => x.review);
  if (review?.step === 'run') return <ConvertRun res={review.res} src={review.src} tpl={review.tpl} sheets={review.sheets} mapping={review.mapping} saved={review.saved} onBack={() => patchConvert({ step: 'review' })} />;
  if (review) return <ConvertReview res={review.res} src={review.src} tpl={review.tpl} sheets={review.sheets} saved={review.saved} initial={review.draft} onDraft={(draft) => patchConvert({ draft })} onNext={(mapping) => patchConvert({ mapping, step: 'run' })} onBack={backToFiles} />;
  return (
    <div className="gridwrap gut iv"><div className="iv-wrap">
      <header className="iv-head">
        <h1 className="iv-h1">{flow === 'any' ? 'Chuyển sang mẫu báo cáo khác' : s.replaceFile ? 'Thay file Jira' : 'Nhập file Jira'}</h1>
        <p className="iv-lead">Hai luồng riêng, không ảnh hưởng nhau. Bấm vào luồng bạn cần, khung đó sẽ mở rộng để thả file.</p>
      </header>
      <div className="cv-row">
        <section className={'cv-pn jira' + (flow === 'jira' ? ' on' : '')} aria-label="Báo cáo PMO từ Jira">
          <FlowHead kind="jira" on={flow === 'jira'} onPick={() => setFlow('jira')} />
          {flow === 'jira' && (
            <div className="cv-body">
              <Drop s={s} />
              {s.replaceFile && <button className="iv-more" onClick={() => setReplaceFile(false)}>{'Giữ file đang dùng: ' + s.fileName}</button>}
              {s.pv?.done && <PvCard s={s} />}
            </div>
          )}
        </section>
        <section className={'cv-pn any' + (flow === 'any' ? ' on' : '')} aria-label="Chuyển sang mẫu báo cáo khác">
          <FlowHead kind="any" on={flow === 'any'} onPick={() => setFlow('any')} />
          {flow === 'any' && <ConvertPanel initial={files} onAnalyzed={(res, src, tpl, saved, sheets) => startConvert(res, src, tpl, saved, sheets)} />}
        </section>
      </div>
      <aside className="iv-side cv-recent">{flow === 'jira' ? <Recent s={s} /> : <><ConvertSaved /><SavedTables /></>}</aside>
      <FloatBar s={s} />
    </div></div>
  );
}

/* màn Đang đọc: các bước dọc chạy trong lúc máy chủ xử lý, bước cuối giữ tới khi có kết quả */
function Loading({ s }: { s: AppState }): JSX.Element {
  const st = s.importing!.step, name = s.importing!.name, found = s.importing!.found, t = now();
  const pct = Math.min(100, Math.round(((st + 0.5) / IMPORT_STEPS.length) * 100));
  const res = found ? importResults(found) : null;
  return (
    <div className="gridwrap gut ldv"><div className="ld-wrap"><div className="ld-cols">
      <section className="ld-card ld-main">
        <div className="lfile"><FileIcon kind={/\.(xlsx|xlsm)$/i.test(name) ? 'xls' : 'csv'} /><div><b>{name}</b><small>{'Nhập lúc ' + p2(t.getHours()) + ':' + p2(t.getMinutes())}</small></div></div>
        <h1 className="ld-h1">Đang đọc file Jira</h1>
        <p className="ld-sub">Chỉ mất vài giây. Xong sẽ tự chuyển sang phần tóm tắt.</p>
        <div className="lbar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Tiến độ đọc file"><i style={{ width: pct + '%' }} /></div>
        <ol className="lsteps" aria-live="polite">
          {IMPORT_STEPS.map((x, k) => (
            <li key={k} className={'lst ' + (k < st ? 'ok' : k === st ? 'now' : '')}>
              <span className="ldot">{k < st
                ? <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
                : k === st ? <span className="spin sm" aria-hidden="true" /> : k + 1}</span>
              <div className="ltx"><b>{x}</b><small>{k < st ? (res ? res[k] : '') : k === st ? <Shimmer>Đang xử lý…</Shimmer> : 'Chờ'}</small></div>
            </li>
          ))}
        </ol>
        <div className="ld-act">
          {found && <button className="btn pri" onClick={skipImportWait}>Xem tóm tắt ngay</button>}
          <button className="btn" onClick={impCancel}>Huỷ, chọn file khác</button>
        </div>
      </section>
      <aside className="ld-card ld-side">
        <h2 className="ld-h2">Đã tìm thấy</h2>
        <ul className="lfound">{(found ? importFound(found) : []).map((r) => {
          const ok = st > r.step;
          return <li key={r.label} className={'lf' + (ok ? ' in' : '')}><span>{r.label}</span>{ok ? <b className={r.cls}><SlidingNumber value={r.value} from0 /></b> : <i className="skel" aria-hidden="true" />}</li>;
        })}{!found && ['Issue trong file', 'Cột Jira', 'Nhóm cột trùng đã gộp', 'Dự án ghép vào mẫu', 'Issue chưa có Mã DA', 'Mã mới so với tuần trước'].map((l) => <li key={l} className="lf"><span>{l}</span><i className="skel" aria-hidden="true" /></li>)}</ul>
        <p className="lnote">Phần tóm tắt và các việc cần xử lý sẽ hiện ngay sau khi đọc xong.</p>
      </aside>
    </div></div></div>
  );
}

/* ---------- đã nạp: tóm tắt file + bảng 49 cột (nguồn Jira đổi được ở các cột mappable) ---------- */
const IS_SEM: Record<string, string> = { 'Đúng tiến độ': 'sg', 'Đã hoàn thành': 'sd', 'Đang thực hiện': 'sb', 'Chậm tiến độ': 'slt', 'Có rủi ro': 'slt', 'Tạm dừng': 'sa', 'Chưa thực hiện': 'sn', 'Hủy': 'sx', 'Huỷ': 'sx', '(trống)': 'sx' };
const isc = (label: string, k: number): string => IS_SEM[label.normalize('NFC')] || 'c' + (k % 5);
/** Hàng vừa đổi cột nguồn nháy sáng một nhịp để thấy chỗ vừa đổi. */
function flashRow(el: HTMLElement): void {
  const row = el.closest('.isr');
  if (!row) return;
  row.classList.remove('flash');
  void (row as HTMLElement).offsetWidth;
  row.classList.add('flash');
}
/** mapQuick: chọn cột Jira làm nguồn cho một cột báo cáo; chọn xong máy chủ tính lại ngay từ file gốc. */
function SrcPick({ f, s }: { f: Field; s: AppState }): JSX.Element {
  const value = s.mpSrc[f.id] ?? srcBase(s, f.id), note = FIELD_NOTE[f.id];
  return (
    <>
      <span className="isk jira">Jira</span>
      <select className="sel issel" value={value} disabled={s.busy} aria-label={'Chọn trường Jira cho cột ' + f.name} title={note} onChange={(e) => { flashRow(e.currentTarget); void mpQuickChange(f.id, e.target.value); }}>
        <option value="">Không lấy từ Jira</option>
        {s.fileCols.map((c) => <option key={c} value={c}>{c}</option>)}
      </select>
      {note && <small className="isnote">{note}</small>}
    </>
  );
}

function Dist({ title, fid, rows, s }: { title: string; fid: 'tt' | 'td'; rows: Row[]; s: AppState }): JSX.Element {
  const m: Record<string, number> = {}, f = fieldById(fid)!;
  rows.forEach((r) => { const t = displayText(r, f, s) || '(trống)'; m[t] = (m[t] || 0) + 1; });
  const d = Object.entries(m).sort((a, b) => b[1] - a[1]);
  return (
    <div className="is3d"><span className="is3l">{title}</span>
      <div className="isbar">{d.map(([l, n], k) => <span key={l} className={'isg ' + isc(l, k)} style={{ flex: n }} title={l + ': ' + n} />)}</div>
      <div className="isleg">{d.map(([l, n], k) => <span key={l} title={l}><i className={isc(l, k)} />{l}<b>{n}</b></span>)}</div>
    </div>
  );
}

/** Thanh cấu hình mapping: chọn / cập nhật / lưu mới / nhân bản / đặt mặc định / xoá (API /mappings). */
function MpBar({ s }: { s: AppState }): JSX.Element {
  const cur = mpCurrent(s), a = s.applied, L = s.mappings;
  const save = (): void => { if (inBrowser()) void mpSaveNew((document.getElementById('mpName') as HTMLInputElement | null)?.value || ''); };
  return (
    <div className="mpbar" data-stop="1"><span className="mpl">Cấu hình mapping</span>
      <select className="sel mpsel" aria-label="Chọn cấu hình mapping" value={s.mpUsed || L.find((m) => m.is_default)?.id || ''} disabled={s.busy} onChange={(e) => void mpPick(e.target.value)}>
        {!L.length && <option value="">Chưa có cấu hình đã lưu</option>}
        {L.map((m) => <option key={m.id} value={m.id}>{m.name + (m.is_default ? ' · mặc định' : '')}</option>)}
      </select>
      {a && <span className={'mpst ' + (a.matched_cols === a.total_cols && !s.mpDirty ? 'ok' : 'w')}>{(a.matched_cols === a.total_cols && !s.mpDirty ? '✓ khớp ' : 'khớp ') + a.matched_cols + '/' + a.total_cols + ' cột' + (s.mpDirty ? ' · đã sửa, chưa lưu' : '')}</span>}
      {s.mpSave ? (
        <>
          <input className="inp mpname" id="mpName" placeholder="Tên cấu hình, vd: Jira PMO chuẩn" defaultValue="" />
          <button className="btn sm pri" disabled={s.busy} onClick={save}>Lưu</button>
          <button className="btn sm" onClick={() => mpSaveOpen(false)}>Huỷ</button>
        </>
      ) : (
        <>
          <span className="v2sp" />
          {cur && s.mpDirty && <button className="btn sm" disabled={s.busy} onClick={() => void mpUpdateProfile()}>{'Cập nhật “' + cur.name + '”'}</button>}
          <button className="btn sm" disabled={s.busy} onClick={() => mpSaveOpen(true)}>{cur ? 'Lưu thành cấu hình mới' : 'Lưu thành cấu hình'}</button>
          {cur && <button className="btn sm" disabled={s.busy} onClick={() => void mpCloneProfile()}>Nhân bản</button>}
          {cur && !cur.is_default && <button className="btn sm" disabled={s.busy} onClick={() => void mpSetDefault()}>Đặt mặc định</button>}
          {cur && <button className="btn sm" disabled={s.busy || cur.is_default || cur.id === SYSTEM_MAPPING_ID} title={cur.is_default || cur.id === SYSTEM_MAPPING_ID ? 'Không xoá được cấu hình mặc định hoặc cấu hình hệ thống' : undefined} onClick={() => void mpDeleteProfile()}>Xoá</button>}
        </>
      )}
    </div>
  );
}

function ImpStats({ s }: { s: AppState }): JSX.Element {
  const rows = rowsOf(s), n = rows.length, F = s.impF, st = s.fileStats;
  const info = FIELDS.map((f) => {
    const vals = rows.map((r) => displayText(r, f, s)).filter(Boolean);
    return { f, k: vals.length, smp: [...new Set(vals.map((v) => v.replace(/\s+/g, ' ')))].slice(0, 2) };
  });
  const full = info.filter((x) => x.k === n).length, low = info.length - full;
  const pic = rows.filter((r) => displayText(r, fieldById('pic')!, s)).length;
  const pills: [AppState['impF'], string, number][] = [['all', 'Tất cả', FIELDS.length], ['full', 'Đủ dữ liệu', full], ['low', 'Thiếu dữ liệu', low]];
  const list = info.filter((x) => F === 'all' || (F === 'full' ? x.k === n : x.k < n));
  const pillsRef = useRef<HTMLDivElement>(null);
  useHighlight(pillsRef, '.ispill.on', [F]);
  return (
    <div className="isum">
      <div className="iscard is3">
        <div className="is3n"><span className="is3l">Issue</span><b><SlidingNumber value={st?.total_rows ?? 0} from0 /></b><small>{'Dùng ' + (st?.used_cols ?? 0) + ' trong ' + (st?.total_cols ?? 0) + ' cột của file' + (s.orphans.length ? ' · ' + s.orphans.length + ' issue chưa ghép' : '')}</small></div>
        <div className="is3n"><span className="is3l">Dự án</span><b><SlidingNumber value={n} from0 /></b><small>{new Set(rows.map((r) => r.g)).size + ' nhóm · ' + pic + ' có PIC'}</small></div>
        <Dist title="Trạng thái" fid="tt" rows={rows} s={s} /><Dist title="Tiến độ" fid="td" rows={rows} s={s} />
      </div>
      <div className="iscard">
        <div className="ish"><div><b>Các cột trong mẫu báo cáo</b><span>{FIELDS.length + ' cột · lấy từ đâu, kèm giá trị mẫu'}</span></div>
          <div className="ispills fxhl" ref={pillsRef}>{pills.map(([k, l, c]) => <button key={k} className={'ispill' + (F === k ? ' on' : '')} onClick={() => setImpF(k)}>{l}<em>{c}</em></button>)}</div>
        </div>
        <MpBar s={s} />
        <div className="isr ishd"><span>Nguồn</span><span /><span>Cột trong báo cáo</span><span>Giá trị mẫu</span><span>Có giá trị</span></div>
        {list.length ? list.map(({ f, k, smp }) => {
          const pct = n ? Math.round((k / n) * 100) : 0;
          return (
            <div key={f.id} className={'isr' + (!k ? ' z' : '')}>
              <div className="isfrom"><span className="isjira"><IcStroke d="jira" size={14} /></span><SrcPick f={f} s={s} /></div>
              <span className="isarr"><IcStroke d="arrow" size={14} /></span>
              <div className="isto"><span className="iscl">{f.col}</span><b>{f.name}</b></div>
              <div className="issmp">{smp.length ? smp.map((v) => <span key={v} title={v}>{v}</span>) : <span className="isn">Không có giá trị nào trong file</span>}</div>
              <div className="ispc"><span className="ispb"><i style={{ width: pct + '%' }} className={pct === 100 ? '' : pct ? 'lo' : ''} /></span><span>{k + '/' + n}</span></div>
            </div>
          );
        }) : <div className="isempty">Không có trường nào trong nhóm này</div>}
      </div>
    </div>
  );
}

function PostLoad({ s }: { s: AppState }): JSX.Element {
  const xl = /\.(xlsx|xlsm)$/i.test(s.fileName);
  return (
    <div className="gridwrap gut aimp plv"><div className="awrap">
      <div className="ahead">
        <span className={'aico' + (xl ? ' xl' : '')} aria-hidden="true">{xl ? 'XLSX' : 'CSV'}</span>
        <div className="ahm"><h1 className="ah1">{s.fileName}</h1></div>
        <button className="btn" onClick={() => setReplaceFile(true)}>Thay file khác</button>
        <button className="btn pri" onClick={() => goStep(3)}>Mở bảng báo cáo</button>
      </div>
      <ImpStats s={s} />
    </div></div>
  );
}

export function ImportView(): JSX.Element {
  const s = useAppState((x) => x);
  const cv = useConvertUi((x) => !!x.review || !!x.files);   // đang ở luồng mẫu khác: luôn ở màn chọn file / rà soát, kể cả khi đã có bảng Jira
  if (s.importing) return <Loading s={s} />;
  if (!s.loaded || s.replaceFile || cv) return <><PreLoad s={s} /><FilePreviewModal /></>;
  return <PostLoad s={s} />;
}
