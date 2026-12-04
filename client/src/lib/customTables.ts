/* Bảng mẫu riêng được lưu trên máy chủ như phiên Jira: tạo khi mở, tự lưu khi sửa, mở lại sau khi tải trang; chốt phiên bản theo bộ cột. */
import { castDraft } from 'immer';
import { customId, FIELDS, isCustomTemplate, setTemplateFields } from '@/data/constants';
import { displayText } from '@/lib/cell';
import { buildCustomRows } from '@/lib/convertToGrid';
import { getState, inBrowser, mutate, setActiveSessionStorage, toast, useAppState, withSuppressedDraftSync } from '@/store';
import type { AppState, Row } from '@/types';

const BASE = (import.meta.env.VITE_API_URL ?? '') + '/api/v1/tables';
const KEY = 'pmo.customTable';

export interface SavedTable { id: string; file_name: string; cols: number; rows: number; at: string }
export interface TableVersion { id: string; v: number; by: string; at: string; note: string; file_name: string; columns: string[]; rows: string[][] }
interface TableState { ovr: Record<string, Row['ovr']>; fmt: AppState['fmt']; wrap: AppState['wrap']; hidden: AppState['hidden']; touched: AppState['touched']; log: AppState['log']; logSeq: number; lockBy: string }
interface TableDoc { id: string; file_name: string; columns: string[]; rows: string[][]; state: Partial<TableState> }

async function call<T>(path: string, method = 'GET', body?: unknown, keepalive = false): Promise<T> {
  let res: Response;
  try { res = await fetch(BASE + path, { method, keepalive, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) }); } catch { throw new Error('Chưa kết nối được máy chủ'); }
  const out = await res.json().catch(() => null) as { detail?: { message?: string } } | null;
  if (!res.ok) throw new Error(out?.detail?.message || 'Máy chủ trả lỗi ' + res.status);
  return out as T;
}

export const listTables = (): Promise<SavedTable[]> => call('');
export const listTableVersions = (id: string): Promise<TableVersion[]> => call('/' + id + '/versions');
export const lockTable = (id: string, by: string, note: string): Promise<TableVersion[]> => call('/' + id + '/versions', 'POST', { by, note, rows: shownRows(getState()) });
export const deleteTableVersion = (id: string, vid: string): Promise<TableVersion[]> => call('/' + id + '/versions/' + vid, 'DELETE');

/** Nội dung đang hiển thị của mọi dòng (đã gồm ô sửa tay), theo thứ tự cột của mẫu. */
export const shownRows = (s: AppState): string[][] => s.allRows.map((r) => FIELDS.map((f) => displayText(r, f, s)));

/** Bản nháp: giá trị gốc và ô sửa tay tách riêng (giữ dấu "đã sửa"). Khoá theo vị trí dòng, vì mở lại thì dòng được đánh số lại. */
export function draftOf(s: AppState): { rows: string[][]; state: TableState } {
  const at = new Map(s.allRows.map((r, k) => [String(r.i), String(k)]));
  const rekey = <T,>(src: Record<string, T>): Record<string, T> => {
    const out: Record<string, T> = {};
    Object.entries(src).forEach(([key, v]) => { const [i, ...f] = key.split('|'), k = at.get(i); if (k !== undefined) out[k + '|' + f.join('|')] = v; });
    return out;
  };
  const ovr: Record<string, Row['ovr']> = {};
  s.allRows.forEach((r, k) => { if (Object.keys(r.ovr).length) ovr[String(k)] = r.ovr; });
  return {
    rows: s.allRows.map((r) => FIELDS.map((_f, c) => String((r as unknown as Record<string, string>)[customId(c)] ?? ''))),
    state: { ovr, fmt: rekey(s.fmt), wrap: rekey(s.wrap), hidden: s.hidden, touched: rekey(s.touched), log: s.log, logSeq: s.logSeq, lockBy: s.lockBy }
  };
}

const readKey = (): { id: string; view: AppState['view'] } | null => {
  try { const v = JSON.parse(localStorage.getItem(KEY) || 'null'); return v && typeof v.id === 'string' ? v : null; } catch { return null; }
};
const writeKey = (v: { id: string; view: AppState['view'] } | null): void => {
  try { if (v) localStorage.setItem(KEY, JSON.stringify(v)); else localStorage.removeItem(KEY); } catch { /* bộ nhớ trình duyệt bị chặn */ }
};

/** Mở một bảng đã lưu trên máy chủ lên Bảng. */
export async function openSavedTable(id: string, view: AppState['view'] = 'grid'): Promise<void> {
  try {
    const t = await call<TableDoc>('/' + id), st = t.state;
    setActiveSessionStorage(null);
    setTemplateFields(t.columns);
    const rows = buildCustomRows(t.columns, t.rows).map((r, k) => ({ ...r, ovr: st.ovr?.[String(k)] ?? {} }));
    withSuppressedDraftSync(() => mutate((d) => {
      d.allRows = castDraft(rows); d.tableId = t.id; d.sessionId = null; d.fileName = t.file_name; d.fileCols = [...t.columns];
      d.realOnly = true; d.newCodes = 'added'; d.dupMerged = true; d.unsorted = []; d.groups = []; d.orphans = []; d.blockers = []; d.warnings = [];
      d.fmt = castDraft(st.fmt ?? {}); d.wrap = st.wrap ?? {}; d.hidden = st.hidden ?? {}; d.touched = st.touched ?? {};
      d.log = castDraft(st.log ?? []); d.logSeq = st.logSeq ?? 0; d.lockBy = st.lockBy ?? d.lockBy;
      d.sel = null; d.range = null; d.colFilter = {}; d.sort = null; d.search = ''; d.onlyFix = false; d.collapsed = {}; d.rowSel = {}; d.pinViec = false; d.editWk = null; d.openedVer = null; d.exported = null;
      d.askLog = []; d.chatId = ''; d.stages = {};
      d.loaded = true; d.modal = null; d.panel = null; d.importing = null; d.busy = false; d.restoringSession = false; d.view = view;
    }, { resetUndo: true }));
  } catch (e) {
    withSuppressedDraftSync(() => mutate((d) => { d.restoringSession = false; if (!d.loaded) d.view = 'import'; toast(d, 'Chưa mở được bảng đã lưu: ' + (e as Error).message, 6000); }, { track: false }));
  }
}

/** Gọi một lần khi mở trang: có bảng mẫu riêng đang làm dở thì mở lại. */
export async function restoreCustomTable(): Promise<void> {
  const k = readKey();
  if (k && k.view !== 'import') await openSavedTable(k.id, k.view);
}

/* ---------- tạo + tự lưu ---------- */
/* Nội dung được chụp NGAY khi thay đổi: lúc rời bảng, bộ cột đã đổi lại nên không đọc lại state cũ được. */
let pending: { id: string; body: ReturnType<typeof draftOf> } | null = null;
let timer: ReturnType<typeof setTimeout> | null = null, creating = false, warned = false;
const fail = (e: unknown): void => {
  if (warned) return;
  warned = true;
  mutate((d) => { toast(d, 'Chưa lưu được bảng lên máy chủ: ' + (e as Error).message, 6000); }, { track: false });
};
function flush(keepalive = false): void {
  if (timer) { clearTimeout(timer); timer = null; }
  const p = pending;
  pending = null;
  if (p) call('/' + p.id, 'PUT', p.body, keepalive).then(() => { warned = false; }, fail);
}
function queue(id: string, s: AppState): void {
  if (pending && pending.id !== id) flush();
  pending = { id, body: draftOf(s) };
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => flush(), 800);
}
async function create(): Promise<void> {
  const s = getState(), cols = s.fileCols;
  creating = true;
  try {
    const { id } = await call<{ id: string }>('', 'POST', { file_name: s.fileName, columns: FIELDS.map((f) => f.name), rows: draftOf(s).rows });
    if (getState().fileCols === cols && getState().loaded) mutate((d) => { d.tableId = id; }, { track: false });
  } catch (e) { fail(e); } finally { creating = false; }
}

const SAVED_KEYS = ['allRows', 'fmt', 'wrap', 'hidden', 'touched', 'log', 'lockBy'] as const;
/** Gắn việc tự lưu vào store (trình duyệt gọi một lần khi nạp module; kiểm thử gọi trực tiếp). */
export function watchCustomTable(): () => void {
  return useAppState.subscribe((next, prev) => {
    if (next.sessionId && next.sessionId !== prev.sessionId) writeKey(null);   // chuyển sang báo cáo Jira
    if (prev.tableId && prev.tableId !== next.tableId) flush();
    if (!next.loaded || next.sessionId || !isCustomTemplate()) return;
    if (!next.tableId) {
      if (!creating && next.allRows !== prev.allRows) setTimeout(() => { if (!creating && !getState().tableId && isCustomTemplate()) void create(); }, 0);
      return;
    }
    if (next.tableId !== prev.tableId || next.view !== prev.view) { setActiveSessionStorage(null); writeKey({ id: next.tableId, view: next.view }); }
    const fresh = !prev.tableId;   // vừa tạo xong: lưu luôn phần trạng thái (cột ẩn, nhật ký…)
    if (fresh || (next.tableId === prev.tableId && SAVED_KEYS.some((k) => next[k] !== prev[k]))) queue(next.tableId, next);
  });
}
if (inBrowser()) {
  watchCustomTable();
  window.addEventListener('pagehide', () => flush(true));
}
