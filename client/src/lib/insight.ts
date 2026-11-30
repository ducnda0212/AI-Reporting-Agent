/* Insight panel: gắn khối dữ liệu vào câu trả lời và lấy lại ra.
   Khối nằm trong HTML của câu trả lời dưới dạng một thẻ ẩn (data-b = JSON đã escape), nên được lưu cùng lịch sử trò chuyện;
   câu trả lời cũ không có thẻ này thì đơn giản là không có panel. Khung Trợ lý AI ở thanh bên phải vẽ các khối ngay dưới câu trả lời. */
import type { InsightBlock, InsightView } from './api';

const ESC: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const UNESC: Record<string, string> = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'" };
const attr = (s: string): string => s.replace(/[&<>"']/g, (c) => ESC[c]);
const unattr = (s: string): string => s.replace(/&(?:amp|lt|gt|quot|#39);/g, (c) => UNESC[c]);

const SLOT = /<div class="ins-slot"[^>]*? data-b="([^"]*)"[^>]*><\/div>/;
export const VALID_LOAI = ['phan_bo', 'xep_hang', 'han', 'danh_sach', 'van_de', 'uu_tien', 'xu_huong', 'ma_tran', 'the_so', 'dien_bien'] as const;

/** Thẻ ẩn mang các khối; chuỗi rỗng khi không có khối nào. */
export function slotHtml(blocks: InsightBlock[] | undefined): string {
  if (!blocks?.length) return '';
  return '<div class="ins-slot" hidden data-b="' + attr(JSON.stringify(blocks)) + '"></div>';
}

const ok = (b: unknown): b is InsightBlock => {
  const x = b as Partial<InsightBlock> | null;
  return !!x && typeof x === 'object' && (VALID_LOAI as readonly string[]).includes(x.loai as string) && Array.isArray(x.views) && x.views.length > 0 && typeof x.mac_dinh === 'string' && typeof x.tieu_de === 'string';
};

/** Tách câu trả lời thành phần chat và các khối insight. HTML hỏng / không có thẻ thì trả nguyên văn và không có khối. */
export function splitInsight(html: string): { html: string; blocks: InsightBlock[] } {
  const m = SLOT.exec(html || '');
  if (!m) return { html: html || '', blocks: [] };
  let blocks: InsightBlock[] = [];
  try { const v: unknown = JSON.parse(unattr(m[1])); blocks = Array.isArray(v) ? v.filter(ok) : []; } catch { /* thẻ hỏng: bỏ panel, giữ chữ */ }
  return { html: html.replace(SLOT, ''), blocks };
}

export const VIEW_LABEL: Record<InsightView, string> = { the: 'Thẻ', tron: 'Donut', cot: 'Cột', dong_thoi_gian: 'Timeline', ma_tran: 'Ma trận', bang: 'Bảng' };
export const LOAI_LABEL: Record<InsightBlock['loai'], string> = {
  phan_bo: 'Phân bố', xep_hang: 'Xếp hạng', han: 'Thời hạn', danh_sach: 'Danh sách dự án', van_de: 'Vấn đề', uu_tien: 'Ưu tiên và xử lý', xu_huong: 'Xu hướng theo tuần', ma_tran: 'Khối lượng theo người', the_so: 'Con số chính', dien_bien: 'Diễn biến dự án',
};

export const fold = (s: string): string => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').trim();

/** Từ người dùng hay dùng để gọi từng dạng (đã bỏ dấu). */
const VIEW_WORDS: [RegExp, InsightView][] = [
  [/ma tran|matrix|heatmap|luoi/, 'ma_tran'],
  [/\bcot\b|\bbar\b|column/, 'cot'],
  [/\btron\b|donut|\bpie\b|vanh/, 'tron'],
  [/\bbang\b|\btable\b/, 'bang'],
  [/\bthe\b|\bcard\b/, 'the'],
  [/timeline|dong thoi gian|truc thoi gian|tien trinh/, 'dong_thoi_gian'],
];
/** Mọi dạng được nhắc trong câu, theo thứ tự nhắc, không trùng. */
export function readViews(text: string): InsightView[] {
  const t = fold(text), hits: [number, InsightView][] = [];
  for (const [re, v] of VIEW_WORDS) { const m = re.exec(t); if (m) hits.push([m.index, v]); }
  return hits.sort((a, b) => a[0] - b[0]).map((h) => h[1]);
}
const CUE = /(?:hien|xem|doi|chuyen|\bve\b|\bdang\b|kieu|bieu do|dung|cho toi)/;
const FILLER = /\b(?:hien thi|hien|xem|doi|chuyen|ve lai|ve|cho toi|cho minh|cho|toi|minh|dang|kieu|bieu do|sang|thanh|giup|nhe|nha|di|va|voi|kem|ca|hai|duoc khong|vui long|lam on|hay|nua|them|tat ca|o|lai|cai|nay|do)\b/g;

/** Câu chỉ để đổi cách vẽ ("đổi sang dạng cột", "hiển thị dạng matrix và cột biểu đồ"): xử lý ngay trên giao diện, không gọi AI.
 *  Trả các dạng được nhắc (theo thứ tự). Câu còn nội dung hỏi khác ("cho tôi xem tiến độ dạng cột") không khớp: để AI dựng lại insight. */
export function parseViewAsk(text: string): InsightView[] | null {
  const t = fold(text);
  if (!t || t.length > 90 || !CUE.test(t)) return null;
  const views = readViews(t); if (!views.length) return null;
  let rest = t; for (const [re] of VIEW_WORDS) rest = rest.replace(new RegExp(re.source, 'g'), ' ');
  rest = rest.replace(FILLER, ' ').replace(/[^a-z0-9]+/g, ' ').trim();
  return rest ? null : views;
}

/** Các dạng mỗi khối vẽ được: dạng server gửi sẵn + dạng giao diện tự dựng từ cùng số liệu (bảng thì khối nào cũng có). */
const EXTRA: Record<InsightBlock['loai'], InsightView[]> = {
  phan_bo: [], xep_hang: [], han: ['cot', 'ma_tran'], danh_sach: [], van_de: ['cot'], uu_tien: ['cot', 'bang'],
  xu_huong: ['ma_tran'], ma_tran: ['ma_tran'], the_so: [], dien_bien: [],
};
/** Ma trận tiến độ × rủi ro của phân bố chỉ dựng được khi các nhóm mang theo mã dự án (nhóm tiến độ do công cụ phân tích trả). */
const extraOf = (b: InsightBlock): InsightView[] => (b.loai === 'phan_bo' ? (b.muc.some((x) => x.ma?.length) ? ['ma_tran'] : []) : EXTRA[b.loai]);
export const viewsOf = (b: InsightBlock): InsightView[] => [...new Set<InsightView>([...b.views.filter((v) => v !== 'bang'), ...extraOf(b), 'bang'])];
/** Dạng người dùng gọi tên → dạng khối thật sự vẽ (ma trận của khối ưu tiên chính là ô tác động × cấp bách). null = khối không vẽ được. */
export function resolveView(b: InsightBlock, v: InsightView): InsightView | null {
  const all = viewsOf(b), alias: InsightView = v === 'ma_tran' && b.loai === 'uu_tien' ? 'the' : v;
  return all.includes(alias) ? alias : null;
}
/** Các dạng đang hiện cho khối: dạng người dùng chọn (nhiều dạng một lúc được) hoặc dạng mặc định. */
export const viewsFor = (b: InsightBlock, picked: InsightView[] | undefined): InsightView[] => {
  const ok = (picked ?? []).filter((v) => viewsOf(b).includes(v));
  return ok.length ? ok : [b.mac_dinh];
};

export const pct = (n: number, total: number): number => (total > 0 ? Math.round((100 * n) / total) : 0);

/** Áp các dạng người dùng gọi tên cho từng khối: khối nào vẽ được ít nhất một dạng thì đổi; trả vị trí khối → các dạng sẽ hiện (đúng thứ tự gọi),
 *  cùng các dạng không khối nào vẽ được. */
export function pickFor(blocks: InsightBlock[], want: InsightView[]): { picks: Record<number, InsightView[]>; bad: InsightView[] } {
  const picks: Record<number, InsightView[]> = {}, used = new Set<InsightView>();
  blocks.forEach((b, i) => {
    const got = [...new Set(want.map((v) => ({ v, r: resolveView(b, v) })).filter((x) => x.r).map((x) => { used.add(x.v); return x.r as InsightView; }))];
    if (got.length) picks[i] = got;
  });
  return { picks, bad: want.filter((v) => !used.has(v)) };
}
