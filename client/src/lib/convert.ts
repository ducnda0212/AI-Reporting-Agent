/* Luồng "Chuyển sang mẫu báo cáo khác": gọi /api/v1/convert/* . analyze, preview, assist, run chỉ đề xuất hoặc tính thử, không ghi gì;
   chỉ /saved (kho cách chuyển) ghi vào máy chủ, và chỉ khi người dùng bấm Lưu. */

export type ConvLevel = 'ok' | 'wn' | 'bd';

export interface ConvTransform { kind: string; table?: Record<string, string> | null; names?: Record<string, string> | null; sep?: string | null; fmt?: string | null }
export interface ConvPreview { before: string; after: string; warning: string | null }
export interface ConvCandidate { source: string; score: number; reason: string; transform: ConvTransform }
export interface ConvProposal {
  target: string; level: ConvLevel; score: number; source: string | null; transform: ConvTransform;
  reason: string; candidates: ConvCandidate[]; preview: ConvPreview[];
}
export interface ConvAnalysis {
  fingerprint: string; source_columns: string[]; source_rows: number; template_columns: string[];
  summary: { ok: number; wn: number; bd: number; total: number }; proposals: ConvProposal[];
}

export const TRANSFORM_LABEL: Record<string, string> = {
  copy: 'Lấy nguyên văn', cut_code: 'Cắt phần mã', drop_code: 'Bỏ phần mã', email_to_name: 'Đổi email thành tên',
  value_map: 'Đổi giá trị theo bảng', join: 'Ghép chuỗi', date: 'Chuẩn hóa ngày', empty: 'Để trống'
};
export const LEVEL_LABEL: Record<ConvLevel, string> = { ok: 'Chắc chắn', wn: 'Nên xem', bd: 'Chưa có nguồn' };

/** Máy chủ trả lỗi dạng { detail: { code, message } }; đọc ra câu tiếng Việt để hiện cho người dùng. */
export function convError(body: unknown, status: number): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === 'string') return d;
  const m = (d as { message?: string } | undefined)?.message;
  return m || `Máy chủ trả lỗi ${status}`;
}

export interface ConvSheet { index: number; name: string; cols: number; rows: number; best: boolean }
/** Sheet đang chọn của hai file; -1 = để máy chủ tự chọn sheet giống bảng nhất. */
export interface Sheets { src: number; tpl: number }
export const AUTO_SHEETS: Sheets = { src: -1, tpl: -1 };

export async function analyzeConvert(source: File, template: File, sheets: Sheets = AUTO_SHEETS, timeoutMs = 60000): Promise<ConvAnalysis> {
  const fd = new FormData();
  fd.append('source_file', source);
  fd.append('template_file', template);
  fd.append('source_sheet', String(sheets.src));
  fd.append('template_sheet', String(sheets.tpl));
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    // không đặt Content-Type: trình duyệt tự thêm ranh giới multipart
    const res = await fetch((import.meta.env.VITE_API_URL ?? '') + '/api/v1/convert/analyze', { method: 'POST', body: fd, signal: ctl.signal });
    const body: unknown = await res.json().catch(() => null);
    if (!res.ok) throw new Error(convError(body, res.status));
    return body as ConvAnalysis;
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw new Error('Máy chủ phản hồi quá lâu, thử lại sau');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export interface MappingItem { target: string; source: string | null; transform: ConvTransform }
export interface ColumnRun { target: string; filled: number; warn_count: number; warn_examples: string[]; preview: ConvPreview[] }
export interface PreviewResult { rows_in: number; rows_out: number; warnings_total: number; columns: ColumnRun[] }

/** Chạy thử nhanh cách nối cột người dùng đang chọn trên các dòng của file dữ liệu (máy chủ chỉ đếm và xem trước, không ghi gì). */
export async function previewConvert(source: File, mapping: MappingItem[], sheet = -1, timeoutMs = 60000): Promise<PreviewResult> {
  const fd = new FormData();
  fd.append('source_file', source);
  fd.append('mapping', JSON.stringify(mapping));
  fd.append('source_sheet', String(sheet));
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch((import.meta.env.VITE_API_URL ?? '') + '/api/v1/convert/preview', { method: 'POST', body: fd, signal: ctl.signal });
    const body: unknown = await res.json().catch(() => null);
    if (!res.ok) throw new Error(convError(body, res.status));
    return body as PreviewResult;
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw new Error('Máy chủ phản hồi quá lâu, thử lại sau');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export interface ConvAssistChange { target: string; source: string | null; transform: ConvTransform; reason: string; before: string; after: string; warn_count: number; filled: number }
export interface ConvAssistResult { mode: 'vllm' | 'mock'; reply: string; changes: ConvAssistChange[] }
export interface ConvRunResult extends PreviewResult { targets: string[]; rows: string[][]; truncated: boolean }
export interface SavedConvert {
  id: string; name: string; fingerprint: string; source_columns: string[]; template_columns: string[]; mapping: MappingItem[];
  use_count: number; created_at: string; last_used_at: string | null;
}

/** Một dòng của bảng rà soát: AI đề xuất, người dùng xác nhận hoặc sửa. */
export type RowState = 'ai' | 'confirmed' | 'edited';
export interface ReviewItem {
  target: string; source: string | null; transform: ConvTransform; level: ConvLevel; reason: string; candidates: ConvCandidate[]; state: RowState;
}
export interface ChatMsg { who: 'me' | 'ai'; text: string; changes?: ConvAssistChange[]; st?: 'open' | 'applied' | 'dropped' }

const base = (): string => import.meta.env.VITE_API_URL ?? '';

async function call<T>(path: string, init: RequestInit, timeoutMs = 60000, parse: 'json' | 'blob' = 'json'): Promise<T> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    // không đặt Content-Type cho FormData: trình duyệt tự thêm ranh giới multipart
    const res = await fetch(base() + path, { ...init, signal: ctl.signal });
    if (!res.ok) throw new Error(convError(await res.json().catch(() => null), res.status));
    if (parse === 'blob') return { blob: await res.blob(), name: decodeURIComponent(res.headers.get('X-Exported-Filename') ?? '') } as T;
    return (res.status === 204 ? null : await res.json().catch(() => null)) as T;
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw new Error('Máy chủ phản hồi quá lâu, thử lại sau');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

const form = (o: Record<string, string | Blob>): FormData => { const fd = new FormData(); for (const [k, v] of Object.entries(o)) fd.append(k, v); return fd; };

/** Trợ lý AI: V-LLM đọc giá trị các cột và đề xuất nối. Chỉ là đề xuất, người dùng bấm Áp dụng mới đổi. */
export const assistConvert = (source: File, template: File, mapping: MappingItem[], message: string, history: { role: 'user' | 'assistant'; text: string }[], sheets: Sheets = AUTO_SHEETS): Promise<ConvAssistResult> =>
  call('/api/v1/convert/assist', { method: 'POST', body: form({ source_file: source, template_file: template, mapping: JSON.stringify(mapping), message, history: JSON.stringify(history), source_sheet: String(sheets.src), template_sheet: String(sheets.tpl) }) }, 150000);

/** Chạy đầy đủ cách nối hiện tại: số liệu và vài dòng đầu của bảng đã chuyển. */
export const runConvert = (source: File, mapping: MappingItem[], sheet = -1): Promise<ConvRunResult> =>
  call('/api/v1/convert/run', { method: 'POST', body: form({ source_file: source, mapping: JSON.stringify(mapping), source_sheet: String(sheet) }) }, 120000);

/** Tải bảng đã chuyển (.xlsx hoặc .csv) tính lại từ file và cách nối. */
export const exportConvert = (source: File, mapping: MappingItem[], fmt: 'xlsx' | 'csv', name: string, sheet = -1): Promise<{ blob: Blob; name: string }> =>
  call('/api/v1/convert/export', { method: 'POST', body: form({ source_file: source, mapping: JSON.stringify(mapping), fmt, name, source_sheet: String(sheet) }) }, 120000, 'blob');

/** Tải đúng bảng đang hiện trên màn bảng tính (đã gồm các ô người dùng sửa tay). */
export const exportTable = (head: string[], rows: string[][], fmt: 'xlsx' | 'csv', name: string): Promise<{ blob: Blob; name: string }> =>
  call('/api/v1/convert/export', { method: 'POST', body: form({ table: JSON.stringify({ head, rows }), fmt, name }) }, 120000, 'blob');

/** Các sheet của file Excel (cột, dòng, sheet nào giống bảng nhất). CSV chỉ có một. */
export const sheetsOf = (file: File): Promise<{ sheets: ConvSheet[] }> => call('/api/v1/convert/sheets', { method: 'POST', body: form({ file }) }, 30000);

export const listSaved = (): Promise<SavedConvert[]> => call('/api/v1/convert/saved', { method: 'GET' }, 15000);
export const saveConvert = (b: { name: string; fingerprint: string; source_columns: string[]; template_columns: string[]; mapping: MappingItem[] }): Promise<SavedConvert> =>
  call('/api/v1/convert/saved', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }, 15000);
export const useSaved = (id: string): Promise<SavedConvert> => call('/api/v1/convert/saved/' + encodeURIComponent(id) + '/use', { method: 'POST' }, 15000);
export const deleteSaved = (id: string): Promise<null> => call('/api/v1/convert/saved/' + encodeURIComponent(id), { method: 'DELETE' }, 15000);
