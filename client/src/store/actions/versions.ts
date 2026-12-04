/* Chốt bản, xuất Excel 49 cột, mở bản cũ sửa tiếp, danh sách & so sánh phiên bản.
   Port từ prototype v4 (doLock L5973/L10611, doExport + exXlsx, stSaveVersions, applySnap/openVersion, vlEdit L10572, vlTable3, vbPair). */
import { castDraft, type Draft } from 'immer';
import { FIELDS, WEEKS } from '@/data/constants';
import { activeWkOf, aiFieldsOf, effectiveKind, locked, sourceValue, type WeeksCtx } from '@/lib/cell';
import { legacyUidsOf, snapshot, uidByI, verEditsNow, vKey, vNum, vSnap, vTitle, type Snap } from '@/lib/versions';
import { api, ApiError } from '@/services/api';
import type { AiFieldId, AppState, CellFormat, VersionItem, WeekKey } from '@/types';
import { flushPendingDraftSave, getState, hydrateDraft, inBrowser, log, mutate, rowsOf, setVersionList, sortVersions, toast, withSuppressedDraftSync } from '@/store';
import { applyIngest, reopenSession } from './flow';

const errMsg = (e: unknown): string => (e instanceof ApiError ? e.message : 'Có lỗi không mong đợi, thử lại sau.');

export const wkName = (k: WeekKey, short = false): string => {
  const w = WEEKS.find((x) => x.k === k);
  return w ? (short ? w.name.split(' · ')[0] : w.name) : k;
};
export const vFind = (s: Pick<AppState, 'versions'>, k: string | null): VersionItem | undefined =>
  k && k !== 'cur' ? s.versions.find((v) => vKey(v) === k) : undefined;
/** Nhãn bản: "Tuần 02/11 · Bản 2" hoặc bảng đang làm. */
export const vLabel = (s: Pick<AppState, 'versions'> & WeeksCtx, k: string | null): string => {
  const v = vFind(s, k);
  return v ? wkName(v.wk, true) + ' · Bản ' + v.v : 'Bảng đang làm (' + wkName(activeWkOf(s), true).toLowerCase() + ')';
};

/* Bản đã chốt nằm trên máy chủ; ô định dạng của bản lưu theo "mã|cột" (mã dự án), bảng dùng "chỉ số dòng|cột". */
const mapKeys = <T,>(src: Record<string, T>, conv: (id: string) => string | undefined): Record<string, T> => {
  const out: Record<string, T> = {};
  Object.entries(src).forEach(([k, v]) => { const [id, ...f] = k.split('|'), x = conv(id); if (x !== undefined) out[x + '|' + f.join('|')] = v; });
  return out;
};

/** Bản chốt mới nhất của một tuần TRONG THÁNG đang làm (tuần w4 của tháng trước không tính). */
export const verOf = (s: Pick<AppState, 'versions' | 'cycleId'>, wk: WeekKey): VersionItem | undefined =>
  s.versions.find((v) => v.wk === wk && !v.deleted && (!v.cycle_id || v.cycle_id.startsWith(s.cycleId.slice(0, 7))));

/** Định dạng / ngắt dòng / cột ẩn hiện tại khác bản đã chốt: cần chốt bản mới dù nội dung ô không đổi. */
export function styleDirty(s: Pick<AppState, 'fmt' | 'wrap' | 'hidden' | 'allRows'>, v: VersionItem): boolean {
  const ui = uidByI(s.allRows), maOf = (i: string): string | undefined => ui.get(+i) ?? s.allRows[+i]?.ma;
  const norm = (o: Record<string, unknown> | undefined): string => JSON.stringify(Object.entries(o ?? {})
    .filter(([, x]) => x !== undefined && x !== null && x !== false && !(typeof x === 'object' && !Object.keys(x as object).length))
    .sort(([a], [b]) => (a < b ? -1 : 1)));
  return norm(mapKeys(s.fmt, maOf)) !== norm(v.fmt) || norm(mapKeys(s.wrap, maOf)) !== norm(v.wrap) || norm(s.hidden) !== norm(v.hidden);
}

/** Nội dung bảng đang mở để lưu thành bản: ảnh chụp ô, ghi chú gốc, định dạng / ngắt dòng / cột ẩn (khoá "mã|cột"), số liệu, các lần sửa. */
function gridPayload(s: AppState) {
  const rows = rowsOf(s), ui = uidByI(s.allRows), maOf = (i: string): string | undefined => ui.get(+i) ?? s.allRows[+i]?.ma;
  let hand = 0, aiOk = 0;
  rows.forEach((r) => { hand += Object.keys(r.ovr).length; aiFieldsOf(s).forEach((k) => { if (r.ai[k]?.ok) aiOk++; }); });
  return {
    snap: snapshot(rows, s, s.allRows), raw_notes: Object.fromEntries(rows.map((r) => [ui.get(r.i) ?? r.ma, r.note ?? ''])),
    fmt: mapKeys(s.fmt, maOf), wrap: mapKeys(s.wrap, maOf), hidden: s.hidden as Record<string, boolean>,
    stats: { rows: rows.length, hand, ai: aiOk }, edits: verEditsNow(s.log, s.lockSeq)
  };
}

/* ---------- chốt bản (bước 3 · modal Chốt & xuất) ---------- */
let busy = false;
/** Chốt bảng thành một bản trên máy chủ: tuần đang làm, hoặc tuần cũ đang "sửa tiếp". Không có lỗi chặn (bản gọn). */
export async function doLock(by: string, note: string): Promise<VersionItem | null> {
  const who = by.trim(), nt = note.trim(), s = getState();
  if (!who) { mutate((d) => { d.lockMsg = 'Gõ tên người chốt trước.'; }); return null; }
  if (!s.sessionId) { mutate((d) => { d.lockMsg = 'Nhập file Jira của tuần này trước, rồi chốt bản.'; }); return null; }
  if (busy) return null;
  const rows = rowsOf(s), cur = activeWkOf(s), wk: WeekKey = s.editWk && s.editWk !== cur ? s.editWk : cur, edit = wk !== cur;
  busy = true;
  try {
    const item = await api.lockReport({
      session_id: s.sessionId, cycle_id: s.cycleId, wk, by: who, file_name: s.fileName,
      note: nt || (edit ? 'Sửa tiếp từ ' + vLabel(s, s.openedVer) : ''), ...gridPayload(s), log_seq: s.logSeq
    });
    mutate((d) => {
      d.versions.unshift(item);
      sortVersions(d.versions);
      d.lockBy = who; d.lockMsg = null; d.verSel = vKey(item);
      if (edit) {
        d.openedVer = vKey(item);
        log(d, 'Chốt bản', wkName(wk, true) + ' · v' + item.v, who + ' · sửa tiếp từ bản cũ');
        toast(d, 'Đã chốt Bản ' + item.v + ' của ' + wkName(wk, true) + ' — giờ có thể xuất file');
      } else {
        log(d, 'Chốt bản', wkName(wk, true) + ' · v' + item.v, who + (nt ? ' · ' + nt : '') + ' · ' + rows.length + ' dự án');
        toast(d, 'Đã chốt Bản ' + item.v + ' — giờ có thể xuất file');
      }
      d.lockSeq = d.logSeq;
    });
    void refreshVersions();   // cờ bản chính thức của tuần do máy chủ tính lại
    return item;
  } catch (e) {
    mutate((d) => { d.lockMsg = errMsg(e); });
    return null;
  } finally { busy = false; }
}

/* ---------- xuất Excel 49 cột (máy chủ ghi vào file mẫu PMO) ---------- */
/** Base64 theo từng khúc 8 KB để file lớn không làm tràn call stack. */
async function blobToBase64(blob: Blob): Promise<string> {
  const u8 = new Uint8Array(await blob.arrayBuffer());
  let bin = '';
  for (let i = 0; i < u8.length; i += 8192) bin += String.fromCharCode(...u8.subarray(i, i + 8192));
  return btoa(bin);
}
/** Trả false nếu người dùng huỷ hộp thoại Lưu thành (chỉ có trong app desktop PyWebView). */
async function download(name: string, blob: Blob): Promise<boolean> {
  if (typeof window !== 'undefined' && window.pywebview?.api?.save_excel) {
    const res = await window.pywebview.api.save_excel(name, await blobToBase64(blob));
    if (res?.error) throw new Error(res.error);
    return Boolean(res?.saved);
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
  return true;
}
/** Xuất file .xlsx từ ĐÚNG bản chốt mới nhất của tuần đang làm (hoặc tuần đang sửa tiếp). Trên trình duyệt thì tải về. */
export async function doExport(fname: string, opts: { onlyCurrentWeek?: boolean; appendOverrideNote?: boolean } = {}): Promise<Blob | null> {
  const s = getState(), cur = activeWkOf(s), wk = s.editWk && s.editWk !== cur ? s.editWk : cur, last = verOf(s, wk);
  if (!last?.id) { mutate((d) => toast(d, 'Chốt bản trước, rồi mới xuất file')); return null; }
  if (busy) return null;
  busy = true;
  try {
    const desktop = typeof window !== 'undefined' && !!window.pywebview?.api?.save_excel, editing = !!s.editWk;
    const res = await api.exportExcel({
      version_id: last.id, file_name: fname, ex_cols: s.exCols, hidden: s.hidden as Record<string, boolean>,
      only_current_week: opts.onlyCurrentWeek ?? true, append_override_note: opts.appendOverrideNote ?? true,
      commit_export: !desktop, is_edit_wk: editing // Desktop: máy chủ chỉ ghi nhận sau khi người dùng đã chọn nơi lưu
    });
    if (inBrowser() && !(await download(res.fileName, res.blob))) return null;
    if (desktop) await api.confirmExport(last.id, { file_name: res.fileName, is_edit_wk: editing });
    const rows = rowsOf(s), nf = Object.keys(s.fmt).length;
    mutate((d) => {
      d.exported = res.fileName;
      const v = d.versions.find((x) => x.id === last.id);
      if (v) v.exported = res.fileName;
      if (!editing) log(d, 'Xuất báo cáo', res.fileName, 'Từ bản v' + last.v + ' · ' + rows.length + ' dòng'
        + (nf ? ' · giữ định dạng ' + nf + ' ô' : '') + (d.exCols === 'all' ? ' · gồm cả cột đang ẩn' : ' · chỉ cột đang hiển thị'));
      if (inBrowser()) toast(d, 'Đã tải ' + res.fileName);
    });
    return res.blob;
  } catch (e) { mutate((d) => toast(d, errMsg(e))); return null; } finally { busy = false; }
}
export function setExCols(v: AppState['exCols']): void { mutate((d) => { d.exCols = v; }); }

/* ---------- mở bản cũ lên bảng ---------- */
/* đưa giá trị của ảnh chụp vào bảng: nháp AI = đã duyệt, cột nhập tay ghi thẳng, cột nguồn thành sửa tay khi khác nguồn */
function applySnap(d: Draft<AppState>, snap: Snap): void {
  const ui = uidByI(d.allRows), oldIds = legacyUidsOf(d.allRows), old = new Map(d.allRows.map((r, k) => [r.i, oldIds[k]]));
  rowsOf(d).forEach((r0) => {
    const r = d.allRows[r0.i];
    FIELDS.forEach((f) => {
      let sk = (ui.get(r.i) ?? r.ma) + '|' + f.id;
      if (!(sk in snap)) sk = old.get(r.i) + '|' + f.id; // bản chốt cũ khoá theo mã DA
      if (!(sk in snap)) return;
      const v = snap[sk];
      if (effectiveKind(f, d) === 'ai') { const a = f.id as AiFieldId; if (v) r.ai[a] = { text: v, ok: true, why: 'bản đã chốt', src: '' }; else delete r.ai[a]; return; }
      if (f.kind === 'manual') { (r as unknown as Record<string, string>)[f.id] = v || ''; return; }
      if (locked(f, d)) return;
      const src = sourceValue(r, f, d);
      if ((v || '') !== (src || '') && v) r.ovr[f.id] = v; else delete r.ovr[f.id];
    });
  });
}
function openVersion(d: Draft<AppState>, v: VersionItem, snap: Snap): void {
  applySnap(d, snap);
  /* định dạng, ngắt dòng và cột ẩn lúc chốt: khoá "mã|cột" → "chỉ số dòng|cột" */
  const ui = uidByI(d.allRows), oldIds = legacyUidsOf(d.allRows);
  const idx = new Map<string, string>([...d.allRows.map((r, k): [string, string] => [oldIds[k], String(r.i)]), ...d.allRows.map((r): [string, string] => [ui.get(r.i) ?? r.ma, String(r.i)])]); // khoá theo mã của bản cũ vẫn đọc được
  if (v.fmt) d.fmt = mapKeys<CellFormat>(v.fmt, (ma) => idx.get(ma));
  if (v.wrap) d.wrap = mapKeys(v.wrap, (ma) => idx.get(ma));
  if (v.hidden) d.hidden = { ...v.hidden } as AppState['hidden'];
  d.view = 'grid'; d.modal = null; d.panel = null; d.touched = {};
  d.openedVer = vKey(v);
  log(d, 'Mở lại bản đã chốt', 'v' + v.v + ' · ' + v.at, 'Không cần nhập lại file');
}

/* bảng tuần hiện tại, giữ trong RAM khi mở bản cũ để "Về tuần này" khôi phục; khác phiên thì nạp lại phiên đó từ máy chủ */
let workingBackup: (Pick<AppState, 'allRows' | 'fmt' | 'wrap' | 'hidden' | 'pinViec' | 'exCols' | 'touched' | 'log' | 'logSeq' | 'lockSeq'> & { sessionId: string | null }) | null = null;

function backupWorking(s: AppState): void {
  if (!s.editWk && s.loaded) workingBackup = {
    sessionId: s.sessionId, allRows: s.allRows, fmt: s.fmt, wrap: s.wrap, hidden: s.hidden, pinViec: s.pinViec,
    exCols: s.exCols, touched: s.touched, log: s.log, logSeq: s.logSeq, lockSeq: s.lockSeq
  };
}

/** "Mở trên bảng tính →": nạp bản cũ (bản chưa lưu ảnh dùng ảnh minh hoạ) và bật banner "Đang sửa tiếp". Không đổi danh sách bản. */
export function vlEdit(k: string): void {
  const s = getState(), v = vFind(s, k);
  if (!v) return;
  if (!s.loaded) return mutate((d) => toast(d, 'Nhập file Jira của tuần này trước, rồi mở lại bản'));
  const snap = vSnap(v, rowsOf(s), s, s.allRows), ver = v;
  if (!snap) return mutate((d) => toast(d, 'Bản này không có dữ liệu để mở lại'));
  flushPendingDraftSave();
  backupWorking(s);
  withSuppressedDraftSync(() => mutate((d) => {
    openVersion(d, ver, snap);
    d.editWk = ver.wk; d.vlView = 'lib'; d.vlOpen = null;
    const next = Math.max(...d.versions.filter((x) => x.wk === ver.wk).map((x) => x.v)) + 1;
    toast(d, 'Đang sửa tiếp Bản ' + ver.v + ' · ' + wkName(ver.wk, true) + ' — chốt lại sẽ thành Bản ' + next + ' của ' + (ver.wk !== activeWkOf(d) ? 'tuần đó' : 'tuần này'));
  }, { resetUndo: true }));
}
/** "Mở →" ở "Bản đã lưu trên hệ thống" (bước 1): mở lại bản đã chốt trên bảng, không cần nhập file. */
export async function verOpen(k: string): Promise<void> {
  const v = vFind(getState(), k);
  if (!v || !v.snap) return mutate((d) => toast(d, 'Bản này không có dữ liệu để mở lại'));
  flushPendingDraftSave();
  const s = getState();
  if (!s.loaded || (v.session_id && v.session_id !== s.sessionId)) { // bản thuộc lần nhập khác: nạp lần nhập đó cùng bản nháp của nó
    if (!v.session_id) return mutate((d) => toast(d, 'Nhập file Jira của tuần này trước, rồi mở lại bản'));
    try {
      const [res, draft] = await Promise.all([api.getSession(v.session_id), api.getDraft(v.session_id).catch(() => null)]);
      backupWorking(s);
      withSuppressedDraftSync(() => { applyIngest(res); if (draft) mutate((d) => hydrateDraft(d, draft)); });
    } catch (e) { return mutate((d) => toast(d, errMsg(e))); }
  } else backupWorking(s);
  const ver = v, snap = v.snap;
  withSuppressedDraftSync(() => mutate((d) => {
    openVersion(d, ver, snap);
    d.editWk = ver.wk; // luôn ở chế độ "sửa bản cũ": bản nháp của tuần đang làm không bị ghi đè
    toast(d, 'Đã mở bản v' + ver.v + ' (' + ver.at + ') — sửa tiếp rồi chốt thành bản mới');
  }, { resetUndo: true }));
}
/** "Về tuần này". */
export function vlExitEdit(): void {
  const b = workingBackup;
  workingBackup = null;
  if (b?.sessionId && b.sessionId !== getState().sessionId) { void reopenSession(b.sessionId); return; } // bản cũ nằm ở lần nhập khác
  withSuppressedDraftSync(() => mutate((d) => {
    d.editWk = null; d.openedVer = null; d.reviseOf = null;
    if (b && b.sessionId === d.sessionId) {
      d.allRows = castDraft(b.allRows); d.fmt = castDraft(b.fmt); d.wrap = b.wrap; d.hidden = b.hidden; d.pinViec = b.pinViec;
      d.exCols = b.exCols; d.touched = b.touched; d.log = castDraft(b.log); d.logSeq = b.logSeq; d.lockSeq = b.lockSeq;
    }
    toast(d, 'Đã về ' + wkName(activeWkOf(d), true).toLowerCase());
  }, { resetUndo: true }));
}

/* ---------- màn Phiên bản ---------- */
/** Bấm một dòng bản đã chốt: xổ / thu bảng 5 chỉ số. */
export function vlTogExpand(k: string): void { mutate((d) => { d.vlOpen = d.vlOpen === k ? null : k; }); }
/** "Bản này" (B) và "so với" (A) của khối so sánh; đổi B thì A về bản ngay trước. */
export function vbSetA(k: string): void { mutate((d) => { d.vbA = k; d.vbMore = false; }); }
export function vbSetB(k: string): void { mutate((d) => { d.vbB = k; d.vbA = null; d.vbMore = false; }); }
export function vbToggleMore(): void { mutate((d) => { d.vbMore = !d.vbMore; }); }
/** "Tải lại file đã xuất": lấy đúng file .xlsx của bản đã chốt từ máy chủ. */
export async function reExport(k: string): Promise<void> {
  const v = vFind(getState(), k);
  if (!v?.id) return mutate((d) => toast(d, 'Bản này chưa có trên máy chủ để tải lại'));
  try {
    const res = await api.downloadVersionExcel(v.id);
    if (inBrowser() && !(await download(res.fileName, res.blob))) return;
    mutate((d) => { log(d, 'Tải lại file đã xuất', k.replace('|', ' · v'), 'Lấy đúng file của bản đã chốt'); toast(d, 'Đã tải ' + res.fileName); });
  } catch (e) { mutate((d) => toast(d, errMsg(e))); }
}

/* ---------- chọn tuần trên thanh trên ---------- */
/** Bấm một tuần: tuần đã chốt mở ở màn Phiên bản (chỉ xem, xổ bản mới nhất); tuần chưa chốt chỉ báo; tuần này chỉ đóng menu. */
export function wkOpen(k: WeekKey): void {
  mutate((d) => {
    d.menu = null;
    if (k === activeWkOf(d)) return;
    const vv = d.versions.find((v) => v.wk === k && !v.deleted);
    if (!vv) return toast(d, wkName(k, true) + ' chưa có bản chốt nào');
    d.view = 'ver'; d.verSel = vKey(vv); d.vlOpen = vKey(vv);
    toast(d, 'Đang mở bản v' + vv.v + ' của ' + wkName(k, true) + ' · bấm “Mở trên bảng” để xem trên bảng hoặc sửa tiếp');
  });
}
/** "Lịch sử phiên bản" trong menu tuần. */
export function wkHist(): void { mutate((d) => { d.menu = null; d.view = 'ver'; }); }

/* ---------- quản lý phiên bản (hệ thống, không phải AI): tên, ghi chú, nhãn, bản chính thức, xoá mềm, bản sửa nội dung ---------- */
const who = (): string => getState().lockBy.trim() || 'PMO';
/** Lấy lại danh sách bản của tháng đang mở (kèm bản đã xoá). */
export async function refreshVersions(): Promise<void> {
  try {
    const list = await api.listVersions(getState().cycleId.slice(0, 7), true);
    mutate((d) => setVersionList(d, list), { track: false });
  } catch { /* giữ danh sách đang có */ }
}
async function manage(call: () => Promise<VersionItem[]>, done: string, after?: (d: Draft<AppState>) => void): Promise<boolean> {
  try {
    const list = await call();
    mutate((d) => { setVersionList(d, list); after?.(d); toast(d, done); }, { track: false });
    return true;
  } catch (e) { mutate((d) => toast(d, errMsg(e))); return false; }
}
export const vmTab = (t: AppState['vmTab']): void => mutate((d) => { d.vmTab = t; }, { track: false });
export const vmWeek = (w: AppState['vmWk']): void => mutate((d) => { d.vmWk = w; }, { track: false });
export const vmTag = (t: string | null): void => mutate((d) => { d.vmTag = d.vmTag === t ? null : t; }, { track: false });
export const vmSelect = (k: string): void => mutate((d) => { d.verSel = k; }, { track: false });
/** Bản theo khoá, gồm cả bản đã xoá. */
export const vmFind = (s: Pick<AppState, 'versions' | 'verTrash'>, k: string | null): VersionItem | undefined =>
  k ? [...s.versions, ...s.verTrash].find((v) => vKey(v) === k || v.id === k) : undefined;

/** Sửa tên / ghi chú / nhãn (lưu thẳng lên máy chủ, ghi vào lịch sử của bản). */
export async function vmSave(v: VersionItem, patch: { title?: string; note?: string; tags?: string[] }): Promise<boolean> {
  if (!v.id) return false;
  return manage(() => api.patchVersion(v.id!, { by: who(), ...patch }), 'Đã lưu thông tin ' + vTitle(v));
}
export const vmOfficial = (v: VersionItem): Promise<boolean> =>
  v.id ? manage(() => api.setOfficialVersion(v.id!, who()), vTitle(v) + ' là bản chính thức của ' + wkName(v.wk, true)) : Promise.resolve(false);
export const vmDelete = (v: VersionItem): Promise<boolean> =>
  v.id ? manage(() => api.deleteVersion(v.id!, who()), 'Đã xoá ' + vTitle(v) + ' · khôi phục được trong mục Đã xoá', (d) => { if (d.verSel === vKey(v)) d.verSel = null; }) : Promise.resolve(false);
export const vmRestore = (v: VersionItem): Promise<boolean> =>
  v.id ? manage(() => api.restoreVersion(v.id!, who()), 'Đã khôi phục ' + vTitle(v), (d) => { d.vmWk = v.wk; d.verSel = vKey(v); }) : Promise.resolve(false);

/** "Sửa nội dung": mở bản trên bảng tính; lưu lại thành bản sửa (Bản 2 → 2.1), bản gốc giữ nguyên. */
export async function vmEditContent(v: VersionItem): Promise<void> {
  const k = vKey(v);
  await verOpen(k);
  if (getState().openedVer === k) mutate((d) => { d.reviseOf = v.id ?? null; });
}
/** Nút "Lưu thành bản sửa" trên banner khi đang sửa nội dung một bản. */
export async function doRevise(by: string): Promise<boolean> {
  const s = getState(), base = s.reviseOf ? vmFind(s, s.reviseOf) : undefined, name = by.trim();
  if (!base?.id) return false;
  if (!name) { mutate((d) => toast(d, 'Gõ tên người sửa trước.')); return false; }
  if (busy) return false;
  busy = true;
  try {
    const list = await api.reviseVersion(base.id, { by: name, note: '', ...gridPayload(s) });
    const made = list.filter((x) => x.wk === base.wk && x.v === base.v && !x.deleted).sort((a, b) => (b.rev ?? 0) - (a.rev ?? 0))[0];
    mutate((d) => {
      setVersionList(d, list);
      d.lockBy = name; d.verSel = made ? vKey(made) : d.verSel;
      log(d, 'Lưu bản sửa', wkName(base.wk, true) + ' · Bản ' + (made ? vNum(made) : vNum(base)), name + ' · sửa nội dung từ Bản ' + vNum(base));
    });
    vlExitEdit();
    mutate((d) => { d.view = 'ver'; d.vmTab = 'lib'; toast(d, 'Đã lưu ' + (made ? 'Bản ' + vNum(made) : 'bản sửa') + ' · bản gốc giữ nguyên'); });
    return true;
  } catch (e) { mutate((d) => toast(d, errMsg(e))); return false; } finally { busy = false; }
}
