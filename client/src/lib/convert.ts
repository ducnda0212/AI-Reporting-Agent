/* Luồng "Chuyển sang mẫu báo cáo khác": gọi /api/v1/convert/* . analyze, preview, assist, run chỉ đề xuất hoặc tính thử, không ghi gì;
   chỉ /saved (kho cách chuyển) ghi vào máy chủ, và chỉ khi người dùng bấm Lưu. */

export type ConvLevel = 'ok' | 'wn' | 'bd';

export interface ConvTransform {
  kind: string; table?: Record<string, string> | null; names?: Record<string, string> | null; sep?: string | null; fmt?: string | null;
  rule?: string | null; args?: Record<string, string> | null; value?: string | null;   // kind = rule: rule .md + tham số; kind = const: giá trị cố định
  steps?: Array<Record<string, unknown>> | null;   // kind = pipeline: chuỗi bước primitive AI ghép (máy chủ kiểm từng bước)
  /** kind = ai: V-LLM đọc chữ tự do từng dòng để phân loại (labels) / tóm tắt / trích ý theo guide. */
  task?: 'phan_loai' | 'tom_tat' | 'trich_y' | null; labels?: string[] | null; guide?: string | null; many?: boolean | null; target?: string | null; examples?: string[] | null;
}
/** Quan hệ tầng ô (playbook mục 4) và nhóm cột đích (B1.5: a có nguồn rõ, b phải tách/gộp, c không có nguồn, d mẫu có sẵn nội dung). */
export type ConvRelation = '1:1' | '1:n' | 'n:1' | '0:1';
export type ConvCategory = 'a' | 'b' | 'c' | 'd';
export interface ConvPreview { before: string; after: string; warning: string | null }
export interface ConvCandidate { source: string; score: number; reason: string; transform: ConvTransform }
export interface ConvProposal {
  target: string; level: ConvLevel; score: number; source: string | null; transform: ConvTransform;
  reason: string; candidates: ConvCandidate[]; preview: ConvPreview[]; evidence?: string[];
  sources?: string[]; relation?: ConvRelation; category?: ConvCategory; convention?: boolean;
}
/** Hồ sơ một bảng do máy chủ đo (kiểu, số ô có dữ liệu, phân bố nhãn) và các cảnh báo cần biết trước khi tin kết quả. */
export interface ConvProfileWarning { code: string; level: 'warn' | 'info'; message: string; columns: string[] }
export interface ConvColumnProfile { name: string; kind: string; filled: number; rows: number; distinct: number; closed: boolean; top: [string, number][] }
export interface ConvTableProfile { rows: number; cols: ConvColumnProfile[]; key_candidates: string[]; warnings: ConvProfileWarning[] }
export interface ConvAnalysis {
  fingerprint: string; source_columns: string[]; source_rows: number; template_columns: string[];
  summary: { ok: number; wn: number; bd: number; total: number }; proposals: ConvProposal[];
  source_profile?: ConvTableProfile | null; template_profile?: ConvTableProfile | null;
  /** vllm = AI đã đọc giá trị từng cột và nối; rule = bộ so khớp bằng luật (AI chưa bật hoặc V-LLM lỗi). */
  ai?: { mode: 'vllm' | 'rule'; batches: number; pack_level?: number; answered: number; total: number; errors: string[];
    /** AI tự kiểm sau khi nối: đọc lại vài dòng kết quả mỗi cột, sửa chỗ sai nghĩa (fixed) hoặc đánh dấu cần xem (flagged). */
    self_check?: { checked: number; fixed: string[]; flagged: string[] } | null } | null;
}

export const TRANSFORM_LABEL: Record<string, string> = {
  copy: 'Lấy nguyên văn', cut_code: 'Cắt phần mã', drop_code: 'Bỏ phần mã', email_to_name: 'Đổi email thành tên',
  value_map: 'Đổi giá trị theo bảng', join: 'Ghép chuỗi', date: 'Chuẩn hóa ngày', empty: 'Để trống', rule: 'Dùng rule', const: 'Giữ nội dung mẫu', auto: 'Tự sinh (STT, ngày lập)',
  pipeline: 'Chuỗi bước AI ghép', ai: 'AI đọc nội dung từng dòng'
};
export const AI_TASK_LABEL: Record<string, string> = { phan_loai: 'AI phân loại nội dung', tom_tat: 'AI tóm tắt nội dung', trich_y: 'AI rút ý chính' };
export const RELATION_LABEL: Record<ConvRelation, string> = { '1:1': '1:1', '1:n': '1:n · tách', 'n:1': 'n:1 · gộp', '0:1': 'không có nguồn' };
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

/** Sự kiện tiến độ của /analyze/stream: bước đang chạy, từng cặp "cột mẫu <- cột nguồn" vừa được quyết, rồi kết quả đầy đủ. */
export type ConvEvent =
  | { e: 'step'; i: number; status: 'start' | 'end'; src_rows?: number; src_cols?: number; tpl_rows?: number; tpl_cols?: number; aligned?: number; ai?: boolean; warnings?: number }
  | { e: 'ai'; batches: number; total: number; phase?: 'hieu_cot' | 'noi_cot' | 'tu_kiem' }
  | { e: 'selfcheck'; checked: number; fixed: number; flagged: number }
  | { e: 'understood'; src: number; tpl: number }
  | { e: 'batch'; done: number; batches: number }
  | { e: 'match'; target: string; sources: string[]; level: 'ok' | 'wn' | 'bd'; score: number; how: string; kind: string; convention: boolean; reason: string }
  | { e: 'done'; result: ConvAnalysis }
  | { e: 'error'; message: string };

/** Giống analyzeConvert nhưng báo từng bước và từng cặp nối ngay khi máy chủ quyết xong. Máy chủ cũ chưa có luồng này thì tự dùng analyzeConvert. */
export async function analyzeConvertStream(source: File, template: File, sheets: Sheets, onEvent: (e: ConvEvent) => void, idleMs = 120000): Promise<ConvAnalysis> {
  const fd = new FormData();
  fd.append('source_file', source);
  fd.append('template_file', template);
  fd.append('source_sheet', String(sheets.src));
  fd.append('template_sheet', String(sheets.tpl));
  const ctl = new AbortController();
  let timer = setTimeout(() => ctl.abort(), idleMs);
  const poke = (): void => { clearTimeout(timer); timer = setTimeout(() => ctl.abort(), idleMs); };
  try {
    const res = await fetch((import.meta.env.VITE_API_URL ?? '') + '/api/v1/convert/analyze/stream', { method: 'POST', body: fd, signal: ctl.signal });
    if (res.status === 404 || res.status === 405) { clearTimeout(timer); return analyzeConvert(source, template, sheets); }
    if (!res.ok) throw new Error(convError(await res.json().catch(() => null), res.status));
    let result: ConvAnalysis | null = null;
    const feed = (line: string): void => {
      if (!line.trim()) return;
      const ev = JSON.parse(line) as ConvEvent;
      if (ev.e === 'error') throw new Error(ev.message);
      if (ev.e === 'done') result = ev.result;
      onEvent(ev);
    };
    if (!res.body) { (await res.text()).split('\n').forEach(feed); }
    else {
      const rd = res.body.getReader(), dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const { done, value } = await rd.read();
        if (done) break;
        poke();
        buf += dec.decode(value, { stream: true });
        const parts = buf.split('\n');
        buf = parts.pop() ?? '';
        parts.forEach(feed);
      }
      feed(buf);
    }
    if (!result) throw new Error('Máy chủ dừng giữa chừng, chưa có kết quả. Thử lại.');
    return result;
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw new Error('Máy chủ phản hồi quá lâu, thử lại sau');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export interface MappingItem { target: string; source: string | null; sources?: string[] | null; transform: ConvTransform }
export interface ColumnRun { target: string; filled: number; warn_count: number; warn_examples: string[]; preview: ConvPreview[]; ai_partial?: number }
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

export interface ConvAssistChange { target: string; source: string | null; sources?: string[] | null; transform: ConvTransform; reason: string; before: string; after: string; warn_count: number; filled: number }
export interface ConvAssistResult { mode: 'vllm' | 'mock'; reply: string; changes: ConvAssistChange[]; tools?: string[] }
/** Nhật ký một cột gửi kèm mỗi câu hỏi: AI lúc phân tích đã nối gì, trạng thái hiện tại, các việc đã xảy ra (trợ lý đề xuất, người dùng sửa/hoàn tác). */
export interface JournalEntry { cot: string; ai_dau?: { nguon: string; cach: string; chac: number; ly_do: string }; trang_thai: RowState; su_kien: { viec: string }[] }
/** Một việc đã xảy ra với một cột trong phiên rà soát. */
export interface JournalEvent { cot: string; viec: string }
/** Cột (và ô) người dùng đang bấm chọn trên bảng, để câu "bỏ chữ này" biết là nói về đâu. */
export interface ChatFocus { cot: string; dong?: number; gia_tri?: string }
export interface ConvRunResult extends PreviewResult { targets: string[]; rows: string[][]; truncated: boolean }
export interface SavedConvert {
  id: string; name: string; fingerprint: string; source_columns: string[]; template_columns: string[]; mapping: MappingItem[];
  use_count: number; created_at: string; last_used_at: string | null;
}

/** Một dòng của bảng rà soát: AI đề xuất, người dùng xác nhận hoặc sửa. */
/** ai = đề xuất của bộ so khớp; auto = trợ lý AI đã tự nối (giá trị chạy thử sạch); confirmed / edited = người dùng đã xem. */
export type RowState = 'ai' | 'auto' | 'confirmed' | 'edited';
export interface ReviewItem {
  target: string; source: string | null; transform: ConvTransform; level: ConvLevel; reason: string; candidates: ConvCandidate[]; state: RowState; evidence?: string[];
  sources?: string[]; relation?: ConvRelation; category?: ConvCategory; convention?: boolean;
}
export interface ChatMsg { who: 'me' | 'ai'; text: string; changes?: ConvAssistChange[]; st?: 'open' | 'applied' | 'dropped'; undo?: ReviewItem[]; tools?: string[]; about?: string }

/** Rule chuyển đổi (.md) trong kho của máy chủ: người dùng chỉ khai tham số (dấu hiệu nhận biết). */
export interface ConvRuleParam { name: string; required: boolean; default: string; desc: string }
export interface ConvRule { rule_id: string; name: string; cardinality: '1:1' | '1:n' | 'n:1'; when: string; params: ConvRuleParam[]; builtin: boolean }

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
export const assistConvert = (source: File, template: File, mapping: MappingItem[], message: string, history: { role: 'user' | 'assistant'; text: string }[], sheets: Sheets = AUTO_SHEETS,
  journal: JournalEntry[] = [], focus: ChatFocus | null = null): Promise<ConvAssistResult> =>
  call('/api/v1/convert/assist', { method: 'POST', body: form({ source_file: source, template_file: template, mapping: JSON.stringify(mapping), message, history: JSON.stringify(history), source_sheet: String(sheets.src), template_sheet: String(sheets.tpl),
    journal: JSON.stringify(journal), focus: focus ? JSON.stringify(focus) : '' }) }, 240000);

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

let rulesP: Promise<ConvRule[]> | null = null;
/** Kho rule (gọi một lần cho cả phiên; lỗi thì lần sau gọi lại). */
export const listRules = (): Promise<ConvRule[]> => {
  rulesP ??= call<{ rules: ConvRule[] }>('/api/v1/convert/rules', { method: 'GET' }, 15000).then((r) => r?.rules ?? []).catch((e: Error) => { rulesP = null; throw e; });
  return rulesP;
};

export const listSaved = (): Promise<SavedConvert[]> => call('/api/v1/convert/saved', { method: 'GET' }, 15000);
export const saveConvert = (b: { name: string; fingerprint: string; source_columns: string[]; template_columns: string[]; mapping: MappingItem[] }): Promise<SavedConvert> =>
  call('/api/v1/convert/saved', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }, 15000);
export const useSaved = (id: string): Promise<SavedConvert> => call('/api/v1/convert/saved/' + encodeURIComponent(id) + '/use', { method: 'POST' }, 15000);
export const deleteSaved = (id: string): Promise<null> => call('/api/v1/convert/saved/' + encodeURIComponent(id), { method: 'DELETE' }, 15000);
