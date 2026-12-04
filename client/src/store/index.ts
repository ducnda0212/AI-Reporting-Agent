/* Store gốc (Zustand + Immer): state ban đầu, `mutate` một bước, hoàn tác 100 bước, lịch sử màn 50 bước,
   nhật ký/thông báo và lưu localStorage an toàn (không chạm trình duyệt khi chạy trong node/SSR). */
import { create } from 'zustand';
import { castDraft, produce, type Draft } from 'immer';
import { FIELDS, setTemplateFields } from '@/data/constants';
import { api } from '@/services/api';
import { parseChats } from '@/lib/chatHistory';
import { legacyUidsOf, uidsOf } from '@/lib/versions';
import type { AppState, FieldId, LogResult, NavSnap, Row, SessionDraftIn, SessionDraftOut, UndoSnap, VersionItem, ViewType } from '@/types';

/* ---------- trình duyệt & localStorage ---------- */
export const inBrowser = (): boolean => typeof window !== 'undefined' && typeof document !== 'undefined';

export function lsGet(key: string): string | null {
  try { return typeof localStorage === 'undefined' ? null : localStorage.getItem(key); } catch { return null; }
}
/** Ghi localStorage; trả `false` khi không có hoặc bị chặn/đầy. */
export function lsSet(key: string, value: string): boolean {
  try { if (typeof localStorage === 'undefined') return false; localStorage.setItem(key, value); return true; } catch { return false; }
}
export function lsJson<T>(key: string): Partial<T> {
  try { return (JSON.parse(lsGet(key) || 'null') as Partial<T> | null) || {}; } catch { return {}; }
}

export const LS = {
  grid: 'pmo-proto-grid-v1', poSideW: 'pmo-po-sidew', poFz: 'pmo-po-fz',
  panel: 'pmo-proto-panel-v1', tourVer: 'pmo-tour-ver', tourMain: 'pmo-tour-v1', cols: 'pmo-proto-cols-v4',
  activeSession: 'pmo-active-session-v1', chats: 'pmo-ai-chats-v1'
} as const;

/* ---------- đồng hồ (thay được trong test) ---------- */
let clock: () => Date = () => new Date();
export const setNow = (fn: () => Date): void => { clock = fn; };
export const now = (): Date => clock();
const p2 = (n: number): string => String(n).padStart(2, '0');
/** "dd/mm hh:mm" như prototype nowStr(). */
export function nowStr(): string {
  const d = now();
  return p2(d.getDate()) + '/' + p2(d.getMonth() + 1) + ' ' + p2(d.getHours()) + ':' + p2(d.getMinutes());
}

/* ---------- state ban đầu ---------- */
const NAV_F = ['view', 'vlView', 'verSel', 'vlA', 'vlB', 'panel'] as const;
export const navKey = (s: Pick<AppState, (typeof NAV_F)[number]>): string => NAV_F.map((k) => String(s[k] ?? '')).join('|');
const navSnap = (s: AppState): NavSnap => ({ view: s.view, vlView: s.vlView, verSel: s.verSel, vlA: s.vlA, vlB: s.vlB, panel: s.panel, key: navKey(s) });

/* bản đã chốt (lấy từ máy chủ): tuần mới trước, bản mới trước */
export function sortVersions(L: VersionItem[]): VersionItem[] {
  return L.sort((a, b) => (a.wk === b.wk ? b.v - a.v || (b.rev ?? 0) - (a.rev ?? 0) : a.wk < b.wk ? 1 : -1));
}

/** Danh sách bản của tháng từ máy chủ (kèm bản đã xoá): bản còn dùng vào `versions`, bản đã xoá vào `verTrash`. */
export function setVersionList(d: Draft<AppState>, list: VersionItem[]): void {
  d.versions = castDraft(sortVersions(list.filter((v) => !v.deleted)));
  d.verTrash = castDraft(list.filter((v) => v.deleted));
}

/** Mặc định cũ {x, mang} đã lưu → cột A (mang) nay hiện mặc định; bộ ẩn do người dùng tự chọn giữ nguyên. */
function migrateHidden(h: AppState['hidden'] | undefined): AppState['hidden'] {
  const k = h ? Object.keys(h) : [];
  return !h || (k.length === 2 && h.x === true && h.mang === true) ? { x: true } : h;
}

/** Kỳ `YYYY_MM_wN` chứa ngày `d`, cùng luật với `cycle_for_date` (server cycles.py): W1 ..06 (ngày 31 thuộc W1 tháng sau),
 *  W2 07–14, W3 15–22, W4 23–cuối tháng. Chỉ dùng trước khi GET /cycles/active trả kỳ thật. */
export function defaultCycleFor(d: Date): string {
  const day = d.getDate(), next = day === 31, y = d.getFullYear() + (next && d.getMonth() === 11 ? 1 : 0);
  const m = next ? (d.getMonth() + 1) % 12 + 1 : d.getMonth() + 1;
  return y + '_' + String(m).padStart(2, '0') + '_w' + (next || day <= 6 ? 1 : day <= 14 ? 2 : day <= 22 ? 3 : 4);
}

export function initialState(): AppState {
  const gx = lsJson<AppState['gx']>(LS.grid), pn = lsJson<AppState['pn']>(LS.panel), cols = lsJson<{ hidden: AppState['hidden']; pin: boolean }>(LS.cols);
  const act = inBrowser() ? getActiveSessionStorage() ?? lsJson<{ view?: ViewType }>('pmo.customTable') : null, restoring = !!act?.view && act.view !== 'import', cycleId = defaultCycleFor(new Date());
  const s: AppState = {
    view: restoring ? act!.view! : 'import', panel: null, modal: null, loaded: false, restoringSession: restoring, importing: null, fileName: '',
    realOnly: true, newCodes: 'pending', dupMerged: false, phaseBucket: {}, unsorted: [],
    cycleId, weeks: [], activeToday: '', sessionId: null, tableId: null, fileCols: [], fileStats: null, groups: [], applied: null,
    orphans: [], blockers: [], warnings: [], mappings: [], mpUsed: null, mpSrc: {}, mpDirty: false, mpSave: false, busy: false, importErr: null,
    allRows: [], sel: null, range: null, search: '', onlyFix: false, collapsed: {}, rowSel: {}, rowSelAnchor: '', goHit: null,
    hidden: migrateHidden(cols.hidden), pinViec: cols.pin !== false, menu: null, pop: null, pk: null, pe: null, peAuto: true, svflash: [], fpop: null, ctx: null, colFilter: {}, sort: null,
    fmt: {}, wrap: {},
    find: { open: false, q: '', cs: false, whole: false, scope: 'all', all: false, filter: false, idx: -1, focus: false, caret: null },
    scrollSel: false, navScroll: false, findScroll: false,
    gx: { zoom: gx.zoom || 100, rowH: gx.rowH || {}, colW: gx.colW || {} },
    pn: { w: pn.w || {}, col: pn.col || {}, big: pn.big || null },
    askLog: [], chats: parseChats(lsGet(LS.chats)), chatId: '', chatView: 'chat', chatQ: '', stages: {}, trace: null, trEdit: null, trVar: {}, trBusy: null, trReq: false, walk: null, aiRun: null, review: null,
    po: {
      open: false, i: null, fz: Number(lsGet(LS.poFz)) || 14, col: {}, q: '', hits: [], cur: -1, wkDesc: true,
      colW: {}, rowH: {}, sideW: Number(lsGet(LS.poSideW)) || 300, exp: {}, wkOpen: { [cycleId.slice(-2)]: true }
    },
    versions: [], verSel: null, vlView: 'lib', vlA: null, vlB: null, editWk: null,
    vlOpen: null, vbA: null, vbB: null, vbMore: false, openedVer: null,
    vmTab: 'lib', vmWk: 'all', vmTag: null, verTrash: [], reviseOf: null,
    lockBy: '', lockMsg: null, exported: null, exCols: 'vis',
    log: [], lgQ: '', lgF: '', lgW: '',
    help: false, helpQ: '', helpOpen: null, tour: null, tourKey: 'all', toast: null, pv: null, pvSheet: 0, pvFs: false, impHist: [], replaceFile: false, impF: 'all', histOpen: false,
    nav: { st: [], ix: -1 }, undoStack: [], redoStack: [],
    touched: {}, fixPos: {}, fxTip: null, logSeq: 0, lockSeq: 0, stgSeq: 0
  };
  s.nav = { st: [navSnap(s)], ix: 0 };
  return s;
}

export const useAppState = create<AppState>()((_set, get, api) => {
  /* renderToString (SSR/test) đọc state hiện tại thay vì state lúc tạo store */
  (api as { getServerState?: () => AppState }).getServerState = get;
  return initialState();
});
export const getState = (): AppState => useAppState.getState();
export const resetStore = (): void => { useAppState.setState(initialState(), true); };

/* ---------- hoàn tác: ảnh chụp ô sửa tay, nháp AI, cột nhập tay, định dạng, xuống dòng ---------- */
const MAN_IDS = FIELDS.filter((f) => f.kind === 'manual').map((f) => f.id);
type TextRow = Partial<Record<FieldId, string>>;

export function undoSnap(s: AppState): UndoSnap {
  return {
    n: s.allRows.length,
    r: s.allRows.map((r) => {
      const m: TextRow = {};
      MAN_IDS.forEach((k) => { const v = (r as TextRow)[k]; if (v !== undefined) m[k] = v; });
      return { o: r.ovr, a: r.ai, m };
    }),
    f: s.fmt, w: s.wrap
  };
}
/** Đưa bảng về một ảnh chụp; `false` nếu số dòng đã đổi (nhập file khác). */
export function restoreSnap(d: Draft<AppState>, x: UndoSnap): boolean {
  if (x.n !== d.allRows.length) return false;
  d.allRows.forEach((r, i) => {
    const y = x.r[i];
    r.ovr = castDraft(y.o || {}); r.ai = castDraft(y.a || {});
    MAN_IDS.forEach((k) => { const t = r as TextRow; if (y.m[k] === undefined) delete t[k]; else t[k] = y.m[k]; });
  });
  d.fmt = castDraft(x.f || {}); d.wrap = x.w || {};
  return true;
}
function clearUndo(next: AppState, d: Draft<AppState>): void {
  if (next.undoStack.length || next.redoStack.length) { d.undoStack = []; d.redoStack = []; }
}
/* hoàn tác không vượt qua ranh giới dữ liệu: chưa nạp, nạp lại file (`resetUndo`) */
function trackUndo(prev: AppState, next: AppState, d: Draft<AppState>): void {
  if (!next.loaded) return clearUndo(next, d);
  if (!prev.loaded || (prev.allRows === next.allRows && prev.fmt === next.fmt && prev.wrap === next.wrap)) return;
  const a = undoSnap(prev), b = undoSnap(next);
  if (JSON.stringify(a) === JSON.stringify(b)) return;
  if (a.n !== b.n) { d.undoStack = []; d.redoStack = []; return; }
  d.undoStack.push(castDraft(a));
  if (d.undoStack.length > 100) d.undoStack.shift();
  d.redoStack = [];
}

/** Vị trí màn kế theo hướng `dir` mà nút ‹ › mở được thật, -1 nếu không có.
    Chưa nạp dữ liệu thì mọi màn đều hiện là Nhập file, nên không có màn nào để quay lại / tiến tới;
    màn giống hệt màn đang đứng thì bỏ qua (bấm mà không đổi gì là lỗi). */
export function navTarget(s: Pick<AppState, 'nav' | 'loaded'>, dir: -1 | 1): number {
  if (!s.loaded) return -1;
  const cur = s.nav.st[s.nav.ix];
  for (let i = s.nav.ix + dir; i >= 0 && i < s.nav.st.length; i += dir) {
    if (!cur || s.nav.st[i].key !== cur.key) return i;
  }
  return -1;
}

function trackNav(next: AppState, d: Draft<AppState>): void {
  const cur = next.nav.st[next.nav.ix];
  if (cur && cur.key === navKey(next)) return;
  d.nav.st = d.nav.st.slice(0, d.nav.ix + 1);
  d.nav.st.push(navSnap(next));
  if (d.nav.st.length > 50) d.nav.st.shift();
  d.nav.ix = d.nav.st.length - 1;
}

/** Một thao tác người dùng = một lần gọi. Mặc định tự ghi lịch sử hoàn tác và lịch sử màn;
    `track: false` dùng cho chính undo/redo và nút quay lại/tiến tới; `resetUndo` xoá lịch sử hoàn tác (dữ liệu bảng được thay mới). */
export function mutate(recipe: (d: Draft<AppState>) => void, opts: { track?: boolean; resetUndo?: boolean } = {}): void {
  const prev = getState();
  const next = produce(prev, recipe);
  if (next === prev) return;
  useAppState.setState(opts.track === false ? next : produce(next, (d) => {
    if (opts.resetUndo) clearUndo(next, d); else trackUndo(prev, next, d);
    trackNav(next, d);
  }), true);
}

/** Bỏ phần gắn với dòng cũ khi bảng được thay mới: bản xem trước đang mở (giữ chỉ số dòng cũ) và dấu ô đã sửa. */
export function dropRowSession(d: Draft<AppState>): void {
  Object.values(d.stages).forEach((S) => { if (S.st === 'open') S.st = 'dropped'; });
  d.touched = {};
  /* các lớp của bảng cũng giữ chỉ số dòng cũ: khung soạn, dropdown, menu chuột phải, nhãn "cần sửa", ô nháy, duyệt từng ô, dòng đang tick */
  d.pe = null; d.pk = null; d.ctx = null; d.fxTip = null; d.svflash = []; d.review = null; d.rowSel = {}; d.rowSelAnchor = ''; d.goHit = null;
}

/* ---------- nhật ký & thông báo (gọi bên trong recipe) ---------- */
export function log(d: Draft<AppState>, a: string, o: string, detail: string, r: LogResult = 'Thành công'): void {
  const t = now();
  d.logSeq++;
  d.log.unshift({ t: p2(t.getHours()) + ':' + p2(t.getMinutes()), a, o, d: detail, r, day: p2(t.getDate()) + '/' + p2(t.getMonth() + 1) + '/' + t.getFullYear(), seq: d.logSeq });
}

export function toast(d: Draft<AppState>, m: string, ms = 2200): void {
  d.toast = m;
  if (inBrowser()) setTimeout(() => { if (getState().toast === m) mutate((x) => { x.toast = null; }); }, ms);
}

/* ---------- dữ liệu dẫn xuất ---------- */
/** Các dòng đưa vào báo cáo (prototype `rows`): bỏ mã mới chưa thêm, dòng trùng đã gộp, dòng giả khi chỉ dùng dữ liệu thật. */
export const rowsOf = (s: Pick<AppState, 'allRows' | 'newCodes' | 'dupMerged' | 'realOnly'>): Row[] =>
  s.allRows.filter((r) => (!r.isNew || s.newCodes === 'added') && (!r.dup || !s.dupMerged) && (!s.realOnly || r.real));

/* ---------- phiên đang mở (khôi phục sau F5) ---------- */
export function setActiveSessionStorage(sessionId: string | null, view: ViewType = 'import'): void {
  try { if (typeof localStorage === 'undefined') return; if (sessionId) localStorage.setItem(LS.activeSession, JSON.stringify({ sessionId, view })); else localStorage.removeItem(LS.activeSession); } catch { /* bị chặn/đầy */ }
}
export function getActiveSessionStorage(): { sessionId: string; view: ViewType } | null {
  const v = lsJson<{ sessionId: string; view: ViewType }>(LS.activeSession);
  return typeof v.sessionId === 'string' && v.sessionId && v.view ? { sessionId: v.sessionId, view: v.view } : null;
}

/* ---------- tự lưu nháp lưới (debounce 800ms) ---------- */
export const DRAFT_DEBOUNCE_MS = 800;
const DRAFT_KEYS = ['allRows', 'fmt', 'wrap', 'log', 'hidden', 'pinViec', 'exCols', 'lockBy', 'touched', 'logSeq', 'lockSeq'] as const;
let suppressDraftSync = 0;
let draftTimer: ReturnType<typeof setTimeout> | null = null;
let draftWarned = false;

export function cancelPendingDraftSave(): void { if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; } }
/** Bọc các cập nhật nạp/khôi phục để bộ đếm 800ms không kích hoạt; huỷ luôn lần lưu đang chờ. */
export function withSuppressedDraftSync(fn: () => void): void {
  suppressDraftSync++;
  try { fn(); } finally { suppressDraftSync--; cancelPendingDraftSave(); }
}

export function buildDraftPayload(s: AppState): SessionDraftIn {
  return {
    session_id: s.sessionId as string, cycle_id: s.cycleId, mapping_id: s.mpUsed ?? s.applied?.id ?? null,
    rows: s.allRows, overrides: Object.fromEntries(uidsOf(s.allRows).map((u, k) => [u, s.allRows[k].ovr])),
    fmt: s.fmt, wrap: s.wrap, touched: s.touched, hidden: s.hidden as Record<string, boolean>,
    pin_viec: s.pinViec, ex_cols: s.exCols, lock_by: s.lockBy, log_seq: s.logSeq, lock_seq: s.lockSeq, audit_logs: s.log
  };
}

export function hydrateDraft(d: Draft<AppState>, draft: SessionDraftOut): void {
  if (Array.isArray(draft.rows)) {
    setTemplateFields(null);
    const uid = uidsOf(draft.rows), old = legacyUidsOf(draft.rows), ma = new Map<string, number>();
    draft.rows.forEach((r) => ma.set(r.ma, (ma.get(r.ma) ?? 0) + 1));
    // nháp cũ lưu theo mã DA: chỉ dùng khi mã đó thuộc đúng một dòng
    d.allRows = castDraft(draft.rows.map((r, k) => ({ ...r, ovr: draft.overrides?.[uid[k]] ?? (ma.get(r.ma) === 1 ? draft.overrides?.[old[k]] : undefined) ?? r.ovr ?? {} })));
  }
  if (draft.fmt) d.fmt = castDraft(draft.fmt);
  if (draft.wrap) d.wrap = draft.wrap;
  if (Array.isArray(draft.audit_logs)) d.log = castDraft(draft.audit_logs);
  if (draft.hidden) d.hidden = draft.hidden as AppState['hidden'];
  if (typeof draft.pin_viec === 'boolean') d.pinViec = draft.pin_viec;
  if (draft.ex_cols === 'vis' || draft.ex_cols === 'all') d.exCols = draft.ex_cols;
  if (typeof draft.lock_by === 'string') d.lockBy = draft.lock_by;
  if (draft.touched) d.touched = Object.fromEntries(Object.keys(draft.touched).map((k) => [k, 1 as const]));
  if (typeof draft.log_seq === 'number') d.logSeq = draft.log_seq;
  if (typeof draft.lock_seq === 'number') d.lockSeq = draft.lock_seq;
}

function saveDraftNow(cur: AppState): void {
  api.saveDraft(cur.sessionId as string, buildDraftPayload(cur)).then(() => { draftWarned = false; }, () => {
    if (draftWarned) return;
    draftWarned = true;
    mutate((d) => { toast(d, 'Không lưu được bản nháp lên máy chủ, sẽ thử lại ở lần sửa sau'); }, { track: false });
  });
}

/** Gửi ngay lần lưu đang chờ (trước khi thay bảng bằng bản cũ). `editWk` là sửa tạm bản cũ, không bao giờ ghi vào nháp tuần hiện tại. */
export function flushPendingDraftSave(): void {
  if (draftTimer === null) return;
  const cur = getState();
  cancelPendingDraftSave();
  if (cur.loaded && cur.sessionId && !cur.editWk) saveDraftNow(cur);
}

/** Đóng tab / ẩn trang: gửi nốt bản nháp đang chờ bằng fetch `keepalive` (setTimeout 800ms sẽ không kịp chạy). */
export function flushDraftKeepalive(): void {
  if (draftTimer === null) return;
  const cur = getState();
  cancelPendingDraftSave();
  if (cur.loaded && cur.sessionId && !cur.editWk) api.saveDraftKeepalive(cur.sessionId, buildDraftPayload(cur));
}

export function scheduleDraftSync(s: AppState): void {
  if (!s.loaded || !s.sessionId || suppressDraftSync || s.editWk) return;
  cancelPendingDraftSave();
  draftTimer = setTimeout(() => {
    draftTimer = null;
    const cur = getState();
    if (!cur.loaded || !cur.sessionId || cur.editWk) return;
    saveDraftNow(cur);
  }, DRAFT_DEBOUNCE_MS);
}

if (inBrowser()) {
  window.addEventListener('pagehide', flushDraftKeepalive);
  window.addEventListener('beforeunload', flushDraftKeepalive);
  useAppState.subscribe((next, prev) => {
    if (next.loaded && next.sessionId && (next.sessionId !== prev.sessionId || next.view !== prev.view || !prev.loaded)) setActiveSessionStorage(next.sessionId, next.view);
    if (DRAFT_KEYS.some((k) => next[k] !== prev[k])) scheduleDraftSync(next);
    if (next.chats !== prev.chats) lsSet(LS.chats, JSON.stringify(next.chats));
  });
}
