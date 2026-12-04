/** Gọi backend Python (server/, cổng 8000; Vite chuyển /api sang đó lúc dev). */

export interface AiStatus {
  mode: 'mock' | 'vllm'; model: string; host: string; auth: string; problems: string[];
}
export interface DraftReport { date?: string; done: string; plan: string }
export interface DraftRequestRow {
  id: number; code: string; task: string; status: string; progress: string; end: string; late: boolean;
  week: { key: string; start: string; end: string };
  weekReport: DraftReport | null; lastReport: DraftReport | null;
  comment: string; commentRaw: string; riskNotes: string; people: string[];
}
/** Gợi ý AI cho ô Vấn đề/rủi ro. `merged` = nội dung ô sau khi bấm "Đưa vào báo cáo". */
export interface DraftSuggestion { kind: 'action' | 'full'; text: string; merged: string; why: string; by: string; count: number; categories: string[] }
export interface DraftOut {
  /** need: none = đủ dữ liệu, không gọi AI · action = AI gợi ý đề xuất · full = AI phát hiện rủi ro từ report */
  issues: { text: string; from: string; why: string; need: 'none' | 'action' | 'full'; notes: string[]; suggestion: DraftSuggestion | null };
  riskLevel: { text: string; why: string; by: string };
}
export interface DraftResult {
  drafts: Record<string, DraftOut>; errors: Record<string, string>; aiCalls: number; mode: string; model: string;
}

async function req<T>(path: string, init?: RequestInit, timeoutMs = 120000): Promise<T> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch((import.meta.env.VITE_API_URL ?? '') + path, { ...init, signal: ctl.signal, headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) } });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((body as { error?: string }).error || `HTTP ${res.status}`);
    return body as T;
  } finally {
    clearTimeout(timer);
  }
}

/** Giọng nói -> chữ (V-LLM ASR). `text` đã đổi mã dự án nói thành tiếng ("i chấm a chấm một") sang dạng I.A.1. */
export async function transcribeAudio(audio: Blob, lang = 'vi'): Promise<{ text: string; raw: string; duration?: number }> {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 60000);
  try {
    const res = await fetch((import.meta.env.VITE_API_URL ?? '') + '/api/agent/transcribe?lang=' + encodeURIComponent(lang), { method: 'POST', body: audio, headers: { 'Content-Type': audio.type || 'audio/wav' }, signal: ctl.signal });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((body as { error?: string }).error || `HTTP ${res.status}`);
    return body as { text: string; raw: string; duration?: number };
  } finally { clearTimeout(timer); }
}

/** Trạng thái AI phía backend; `null` khi backend chưa chạy. */
export async function aiStatus(): Promise<AiStatus | null> {
  try { return await req<AiStatus>('/api/ai/status', undefined, 2500); } catch { return null; }
}

export const draftRemote = (rows: DraftRequestRow[]) =>
  req<DraftResult>('/api/ai/draft', { method: 'POST', body: JSON.stringify({ rows }) });

/** Soạn nháp MỘT cột bất kỳ còn trống (Note, Đề xuất Next Step…) cho nhiều dự án. Chỉ đề xuất, không ghi; `loi` khi V-LLM không dùng được. */
export interface ColumnDrafts { drafts: Record<string, { text: string; why: string }>; errors: Record<string, string>; model: string; mode: string; loi?: string }
export const draftColumn = (field: { id: string; name: string; options: string[] }, rows: AgentRow[], week = '') =>
  req<ColumnDrafts>('/api/ai/draft-col', { method: 'POST', body: JSON.stringify({ field, rows, week }) }, 120000);

/** Một dòng bảng gửi cho Agent hỏi đáp. Giá trị lấy đúng như bảng đang hiển thị. */
export interface AgentRow {
  code: string; name: string; group: string; status: string; progress: string; risk: string;
  pic: string; start: string; end: string; pending: boolean;
  /** Người theo từng vai trò (cột tổ chức): "Product Owner: A; AI researcher: B". */
  team?: string;
  /** Các cột còn lại của bảng (Domain, Market, Loại dự án, Next Step, Link…): tên cột → giá trị đang hiển thị, ô trống bỏ. */
  cells?: Record<string, string>;
  /** Cột chữ để Trợ lý tìm theo nội dung (RAG): mục tiêu, KPI, milestone, ghi chú, báo cáo tuần này/tuần trước, vấn đề, comment. */
  goal?: string; kpi?: string; milestone?: string; note?: string; done?: string; plan?: string; issue?: string; prev?: string; comment?: string;
  /** Bước (AJ), Ưu tiên (Z), Tiến độ gốc trên Jira trước khi quy đổi, và tóm tắt subtask ("3/5 subtask đã xong…"). */
  step?: string; priority?: string; jiraProgress?: string; subtasks?: string;
}
/** Một dự án trong số liệu backend tính (đã là giá trị đúng như bảng). */
export interface FactProject { code: string; name?: string; tien_do?: string; rui_ro?: string; trang_thai?: string; nhom?: string; han?: string; ly_do?: string; da_go_live?: boolean }
/** Một nhóm dự án backend xếp (so = tổng số trong nhóm, du_an = các dự án được liệt kê). */
export interface FactBucket { so: number; du_an: FactProject[] }
/** Một đoạn chữ tìm được trong bảng (RAG). */
export interface FactPassage { code: string; ten?: string; truong?: string; noi_dung?: string }
/** Phân tích backend tính sẵn cho phần dự án được chọn: thẻ số, phân bố, hạn, ma trận tiến độ × rủi ro, nhận xét. */
export interface FactAnalysis {
  so_du_an?: number;
  the_so?: { nhan: string; so: number; muc?: string }[];
  phan_bo?: Record<string, Record<string, number>>;
  han?: { qua_han?: number; sap_han?: number; so_ngay_sap_han?: number; chua_co_han?: number; dang_chay?: number };
  ma_tran?: { tien_do: string[]; rui_ro: string[]; so: number[][] };
  nhan_xet?: { muc?: string; noi_dung: string }[];
  ty_le_dung_tien_do?: number;
  lich_han?: { nhan: string; so: number; muc?: string }[];
  theo_nhom?: { nhom: string; tong: number; cham: number; nguy_co: number; dung: number; khong_theo_doi?: number }[];
  con_lai_nhom?: number;
}
/** Số liệu backend tính sẵn cho câu trả lời; giao diện dùng để dựng danh sách và thống kê. Mọi trường đều tuỳ chọn. */
/** Cách vẽ một khối insight. */
export type InsightView = 'the' | 'tron' | 'cot' | 'dong_thoi_gian' | 'ma_tran' | 'bang';
export type InsightTone = 'ok' | 'warn' | 'bad' | 'mute' | '';
export interface InsightBase { tieu_de: string; ly_do: string; mac_dinh: InsightView; views: InsightView[] }
export interface InsightSlice { nhan: string; so: number; tone: InsightTone; ma?: string[] }
export type InsightBlock = InsightBase & (
  | { loai: 'phan_bo' | 'xep_hang'; muc: InsightSlice[]; tong: number }
  | { loai: 'han'; muc: { ma: string; ten: string; han: string; con_ngay: number }[]; hom_nay?: string; ngay_don?: { ngay: string; ma: string[] }[] }
  | { loai: 'danh_sach'; cot: { k: string; nhan: string }[]; hang: { ma: string; ten: string; o: Record<string, string | number | null> }[]; tong: number }
  | { loai: 'van_de'; muc: { ma: string; ten: string; muc_do: string; nguyen_nhan: string; tom_tat: string; tien_do: string }[];
      nhom?: { ten: string; ma: string[]; so_du_an: number; so_nghiem_trong: number }[]; dem?: { tong_xet?: number; co_van_de?: number; nghiem_trong?: number; nho?: number } }
  | { loai: 'uu_tien'; muc: { ma: string; priority: string; loai: string; canh_bao: string; hanh_dong: string; do_chac_chan: string; impact: number | null; urgency: number | null }[]; luoi: string[][] }
  | { loai: 'xu_huong'; tuan: { tuan: number; co_bao_cao: number; co_van_de: number; moi?: number }[]; thay_doi: { moi: string[]; het: string[]; con: string[]; chua_bao_cao: string[]; xuat_hien?: string[] }; tuan_a?: number; tuan_b?: number }
  | { loai: 'ma_tran'; hang: string[]; cot: string[]; o: number[][]; ma?: string[][] }
  | { loai: 'dien_bien'; ma: string; tuan: { tuan: number; da_lam: string; ke_hoach: string; van_de: string }[] }
  | { loai: 'the_so'; the: { nhan: string; gia_tri: number | string; phu?: string }[] }
);

export interface AgentFacts {
  kieu?: string; nguon?: { tuan?: string; du_an?: string[] }; so_luong?: number; so_doan?: number; tong?: number; con_lai?: number; tim_thay?: boolean; khop?: boolean;
  du_an?: FactProject | FactProject[] | null;
  doan?: FactPassage[];
  theo_tien_do?: Record<string, number>; theo_muc_do_rui_ro?: Record<string, number>;
  du_an_cham?: string[]; so_du_an_cham?: number; so_du_an_co_o_nhap_ai_cho_duyet?: number;
  phan_nhom?: { truong: string; theo: Record<string, number>; con_lai_nhom?: number };
  /** Đếm theo nhóm kèm danh sách dự án của từng nhóm (khi người dùng nhờ "ghi rõ / liệt kê"). */
  phan_tich?: FactAnalysis;
  /** Mức chi tiết V-LLM chọn theo ý người dùng: ngan = chỉ thẻ số, vua = thẻ số + nhận xét + biểu đồ chính (mặc định), day_du = tất cả. */
  muc_chi_tiet?: 'ngan' | 'vua' | 'day_du';
  /** Khối insight cho panel bên phải (chat mode): server dựng từ kết quả công cụ, giao diện chỉ vẽ. */
  hinh?: InsightBlock[];
  /** Mã dự án người dùng hỏi (câu hỏi theo mã). */
  ma_hoi?: string; ve?: string; lua_chon?: string[]; truong_hoi?: string[]; so_sanh?: boolean; dang_chay?: number;
  /** Gợi ý ưu tiên khi cắt giảm (kieu = 'prioritize'). */
  nen_giu?: FactBucket; can_xem_lai?: FactBucket; co_the_hoan?: FactBucket; bao_ve?: FactBucket & { nhom?: string[] };
  suc_chua?: { giu_toi_da: number; giu: FactBucket; hoan: FactBucket; du_cho?: boolean; bao_ve_vuot_suc_chua?: boolean };
  tieu_chi?: string[]; luu_y?: string;
  du_an_theo_nhom?: { nhom: string; so_luong: number; du_an: FactProject[]; con_lai?: number }[];
}
/** Câu trả lời của Agent: số liệu do backend tính, AI chỉ diễn đạt. `grounded` false = AI lệch số liệu nên dùng câu mẫu. */
export interface AgentAnswer {
  intent: string; answer: string; codes: string[]; by: string; grounded: boolean; warnings: string[]; mode: string; model: string;
  /** Câu dẫn ngắn khi dùng câu mẫu (không liệt kê mã; danh sách do giao diện dựng từ `facts`). Chuỗi rỗng = chỉ hiện danh sách. */
  lead?: string;
  facts?: AgentFacts;
  /** Thời gian xử lý; `chanDoan` có khi câu trả lời lâu hơn 30 giây: backend đã kiểm tra là lỗi kết nối, V-LLM quá tải hay chỉ nhiều lượt. */
  timing?: { chanDoan?: { loai: string; ket_luan: string; tong_giay?: number } };
  /** Mã các dự án câu trả lời vừa nêu (tối đa 12), dùng làm ngữ cảnh cho câu hỏi kế tiếp. */
  scope?: string[];
  /** V-LLM đọc ra người dùng muốn làm gì trên giao diện (intent = 'view' | 'draft' | 'approve'): backend chỉ nói ý định, giao diện thực hiện. */
  view?: { action?: string; column?: string };
  /** Mã dự án trong câu (do code đọc) khi intent = 'approve'. */
  target?: string[];
  /** intent = 'draft': cột người dùng nhờ soạn (id theo danh sách cột giao diện gửi), tên gốc, tên chưa khớp. */
  draft?: { fields: string[]; cot: string[]; chua_ro: string[] };
}
/** Một câu trước đó gửi kèm để backend hiểu câu nối tiếp. */
export interface AgentTurn { q: string; codes: string[]; a?: string }

/** `columns` (tên cột, sửa được không, giá trị cho phép) để Agent trả lời "cột này là gì / điền được không"; chỉ là thông tin, không làm câu hỏi thành lệnh sửa. */
/** `week` = nhãn tuần đang xem ("Tuần 04/11 · 23–30/11"): backend chỉ đọc comment trong tuần đó và ghi tuần vào nguồn câu trả lời. */
export const agentAsk = (question: string, rows: AgentRow[], history: AgentTurn[] = [], columns: AgentEditField[] = [], week = '') =>
  req<AgentAnswer>('/api/agent/ask', { method: 'POST', body: JSON.stringify({ question, rows, history, columns, week }) }, 60000);

/** Tiêu đề ngắn cho một cuộc trò chuyện (V-LLM đọc 1–3 câu hỏi đầu, như ChatGPT). `source: 'rule'` = V-LLM không dùng được, tiêu đề theo luật. */
export const agentTitle = (questions: string[]) =>
  req<{ title: string; source: 'ai' | 'rule' }>('/api/agent/title', { method: 'POST', body: JSON.stringify({ questions }) }, 20000);

/** Nạp sẵn embeddings cho bảng khi mở Trợ lý; không bao giờ làm hỏng luồng chính. */
export const agentWarm = (rows: AgentRow[]) =>
  req<{ ok: boolean; enabled?: boolean; error?: string }>('/api/agent/warm', { method: 'POST', body: JSON.stringify({ rows }) }, 60000);

/** Lệnh sửa bảng do V-LLM đọc ý (backend chỉ đề xuất, không ghi). */
export interface AgentEditField { id: string; name: string; options: string[]; editable: boolean; lockedWhy: string }
export interface AgentEditRow { code: string; values: Record<string, string> }
export interface AgentProposal { code: string; field: string; fieldName: string; from: string; to: string }
export interface AgentEditAnswer {
  intent: 'edit'; answer: string; proposals: AgentProposal[]; skipped: { reason: string; field?: string }[]; unclear?: string; by: string; model?: string; mode?: string;
}
export const agentEdit = (question: string, rows: AgentEditRow[], fields: AgentEditField[], history: AgentTurn[] = []) =>
  req<AgentEditAnswer>('/api/agent/ask', { method: 'POST', body: JSON.stringify({ question, rows, fields, history, edit: true }) }, 60000);

/** Trợ lý cho mẫu riêng: gửi tên cột và các dòng chữ đang hiển thị; `edits` chỉ là đề xuất (row/col đếm từ 0). `loi` khi chưa có V-LLM. */
export interface TableAnswer { answer: string; edits: { row: number; col: number; from: string; to: string }[]; model: string; loi?: string; view?: { hide: number[]; show: number[]; showAll: boolean } | null }
export const agentTable = (question: string, columns: string[], rows: string[][], history: AgentTurn[] = []) =>
  req<TableAnswer>('/api/agent/table', { method: 'POST', body: JSON.stringify({ question, columns, rows, history }) }, 90000);
