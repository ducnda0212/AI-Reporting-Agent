/* "Nhờ AI soạn" theo đúng cột: đọc câu người dùng ra cột cần soạn, đếm ô còn trống, dựng câu hỏi lại khi chưa rõ cột.
   Hàm thuần: không đọc/ghi state. Ba cột AI của tuần đang làm (Mức độ rủi ro, Kế hoạch tuần sau, Vấn đề & rủi ro) giữ nháp trong `row.ai`;
   các cột tay khác (Note, Đề xuất Next Step, Action…) ghi thẳng vào ô khi người dùng duyệt. */
import { FIELDS } from '@/data/constants';
import { aiCanFill } from '@/lib/ai';
import { aiFieldsOf, displayText, fieldById, optsFor, type CellCtx } from '@/lib/cell';
import type { Field, FieldId, Row } from '@/types';

/** Không bao giờ nhờ AI soạn: đường link, tên người (GĐK QLTT) — không bịa được. Cột tiến độ / bước (bucket) lấy từ Jira nên cũng không soạn. */
const NEVER: ReadonlySet<string> = new Set(['link', 'gdk']);

export const fold = (s: string): string => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/\s+/g, ' ').trim();
const short = (name: string): string => name.split(' (')[0];

/** Cách người dùng hay gọi các cột (đã bỏ dấu). Cột AI theo tuần (kh/vd) dùng khoá chung 'KH' / 'VD'. */
const ALIASES: [string, RegExp][] = [
  ['rui', /\bmuc (do )?rui ro\b|\brisk level\b/],
  ['VD', /\bvan de\b|\bgiai phap\b|\brui ro va de xuat\b/],
  ['KH', /\bprogress report\b|\bbao cao tien do\b|\bke hoach( tuan sau)?\b/],
  ['note', /\bnote\b|\bghi chu\b/],
  ['nextstep', /\bnext ?step\b|\bbuoc tiep( theo)?\b/],
  ['action', /\baction\b|\bhanh dong\b/],
  ['caitien', /\bcai tien\b|\bxay moi\b/],
  ['prio', /\bpriority\b|\bmuc uu tien\b/],
  ['giatri', /\bgia tri mang lai\b/],
  ['uoctinh', /\buoc tinh\b/],
  ['loai', /\bloai du an\b/],
  ['domain', /\bdomain\b|\blinh vuc\b/],
  ['market', /\bmarket\b|\bthi truong\b/],
];

/** Cột nhờ AI soạn được: 3 cột AI của tuần đang làm, rồi các cột nhập tay còn lại. */
export function draftableFields(ctx?: CellCtx): Field[] {
  const ai = aiFieldsOf(ctx) as readonly string[];
  const rest = FIELDS.filter((f) => aiCanFill(f) && f.kind !== 'ai' && f.kind !== 'bucket' && !ai.includes(f.id) && !NEVER.has(f.id));
  return [...ai.map((id) => fieldById(id)!), ...rest];
}

export const isAiField = (f: FieldId, ctx?: CellCtx): boolean => (aiFieldsOf(ctx) as readonly string[]).includes(f);

/** Ô đang trống? Cột AI: chưa có nháp lẫn nội dung; cột khác: giá trị hiển thị rỗng. */
export function isEmpty(r: Row, f: FieldId, ctx: CellCtx): boolean {
  if (isAiField(f, ctx)) return !(r.ai as Record<string, unknown>)[f];
  const fd = fieldById(f);
  return !!fd && !(displayText(r, fd, ctx) || '').trim();
}

/** Cột người dùng nêu trong câu (theo thứ tự cột của bảng). "Rủi ro" trơn không kèm "vấn đề" = Mức độ rủi ro. */
export function detectDraftFields(q: string, ctx?: CellCtx): FieldId[] {
  const t = fold(q), ok = new Set(draftableFields(ctx).map((f) => f.id as string));
  const [, KH, VD] = aiFieldsOf(ctx);
  const hit = new Set<string>();
  for (const [k, re] of ALIASES) if (re.test(t)) hit.add(k === 'KH' ? KH : k === 'VD' ? VD : k);
  if (!hit.size && /\brui ro\b/.test(t)) hit.add('rui');
  for (const f of draftableFields(ctx)) {   // tên cột gõ đúng như trên bảng ("Loại dự án", "Ước tính chi tiết…")
    const n = fold(short(f.name));
    if (n.length >= 4 && t.includes(n)) hit.add(f.id);
  }
  if (hit.has('uoctinh') && !/\bgia tri mang lai cua\b/.test(t)) hit.delete('giatri');   // "Ước tính chi tiết giá trị mang lại" chứa cả tên cột Giá trị
  return draftableFields(ctx).map((f) => f.id).filter((id) => hit.has(id) && ok.has(id));
}

/** Câu nhờ soạn chung cho "các ô còn trống" (không nêu cột): soạn cả 3 cột AI như trước. */
export const wantsAllAi = (q: string): boolean => /\b(tat ca|het|moi|cac) (cac )?o( con)? trong\b|\bo con trong\b|\bcac o trong\b/.test(fold(q));

/** Câu có phải nhờ soạn / điền nháp (dùng khi V-LLM không đọc được ý). */
export const isDraftAsk = (q: string): boolean => /^(?:(?:hay|nho|giup|ai|ban)\s+)*(?:soan|dien|viet)\b/.test(fold(q)) && !/\bnhan xet\b/.test(fold(q)) && !/["“”]/.test(q);

/** Câu nhờ soạn mà đã rõ việc (nêu cột, "nháp", "ô trống"): mở bước soạn ngay tại máy, không để V-LLM trả lời bằng một đoạn chữ. */
export const wantsDraftNow = (q: string, ctx?: CellCtx): boolean =>
  isDraftAsk(q) && (detectDraftFields(q, ctx).length > 0 || wantsAllAi(q) || /\bnhap\b|\bo( con)? trong\b|\bcon trong\b/.test(fold(q)));

/** Mã dự án nêu trong câu (khớp nguyên mã). */
export function codesIn(q: string, rows: Row[]): string[] {
  return rows.filter((r) => new RegExp('(?<![\\w.])' + r.ma.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![\\w])', 'i').test(q)).map((r) => r.ma);
}

/** Cột chữ dài thì duyệt bằng thẻ lần lượt (sửa được trước khi duyệt); cột ngắn duyệt theo danh sách. */
export function isLongField(f: FieldId, ctx?: CellCtx): boolean {
  const [, KH, VD] = aiFieldsOf(ctx);
  if (f === KH || f === VD) return true;
  const fd = fieldById(f);
  return !!fd && f !== 'rui' && !optsFor(fd) && fd.id !== 'loai';
}

export interface ColumnGap { f: Field; empty: number }

/** Số ô còn trống của từng cột soạn được, cột AI lên trước, rồi cột nhiều ô trống nhất. Bỏ cột không còn ô trống. */
export function columnGaps(rows: Row[], ctx: CellCtx): ColumnGap[] {
  const ai = aiFieldsOf(ctx) as readonly string[];
  return draftableFields(ctx).map((f) => ({ f, empty: rows.filter((r) => isEmpty(r, f.id, ctx)).length }))
    .filter((x) => x.empty > 0)
    .sort((a, b) => (ai.includes(b.f.id) ? 1 : 0) - (ai.includes(a.f.id) ? 1 : 0) || b.empty - a.empty);
}

const esc = (s: string): string => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);

/** Câu hỏi lại khi chưa rõ cột: mỗi cột một nút kèm số ô trống; nút gửi lại câu "Soạn nháp cột … còn trống" (người dùng thấy rõ câu đó trong chat). */
export function chooserHtml(rows: Row[], ctx: CellCtx, week: string, codes: string[] = []): string {
  const gaps = columnGaps(rows, ctx).slice(0, 7);
  if (!gaps.length) return 'Các cột soạn được đều đã có nội dung' + (codes.length ? ' ở ' + esc(codes.join(', ')) : '') + ', không còn ô trống để soạn.';
  const scope = codes.length ? ' cho ' + codes.join(', ') : '';
  const ai = gaps.filter((g) => isAiField(g.f.id, ctx));
  const btn = (q: string, label: string, n: string, cls = ''): string =>
    '<button type="button" class="dfc' + cls + '" data-act="askIdea" data-q="' + esc(q) + '"><b>' + esc(label) + '</b><em>' + esc(n) + '</em></button>';
  return '<p class="lead">Bạn muốn soạn nháp cột nào? Mỗi cột ghi số ô còn trống ở ' + esc(week.toLowerCase() || 'tuần này') + (codes.length ? ' của ' + esc(codes.join(', ')) : '') + '.</p>'
    + '<div class="dfcs">' + gaps.map((g) => btn('Soạn nháp cột ' + short(g.f.name) + scope + ' còn trống', short(g.f.name), g.empty + ' ô trống')).join('')
    + (ai.length > 1 ? btn('Soạn nháp các ô còn trống' + scope, 'Cả ' + ai.length + ' cột AI còn trống', ai.reduce((n, g) => n + g.empty, 0) + ' ô · ' + ai.map((g) => short(g.f.name)).join(', '), ' all') : '')
    + '</div>';
}
