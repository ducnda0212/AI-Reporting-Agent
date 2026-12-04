/* Trợ lý cho mẫu riêng (cột bất kỳ): câu gợi ý, đổi đề xuất của máy chủ thành bản xem trước, đổi câu trả lời chữ thành HTML an toàn.
   Hàm thuần, không ghi state. */
import { FIELDS } from '@/data/constants';
import type { AgStageItem, Field, Row } from '@/types';
import type { TableAnswer } from './api';

const esc = (s: string): string => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);

/** Câu hỏi gợi ý chung, nhắc tên cột thật của mẫu đang mở. */
export function tableAsks(): string[] {
  const second = FIELDS[1]?.name ?? FIELDS[0]?.name ?? '';
  return ['Tóm tắt bảng này', 'Cột nào còn nhiều ô trống?', 'Đếm số dòng theo cột “' + second + '”'];
}

/** `row` / `col` của máy chủ là vị trí trong bảng đã gửi (`rows`, `cols`). Bỏ đề xuất trỏ ra ngoài bảng. */
export function tableStageItems(res: Pick<TableAnswer, 'edits'>, rows: readonly Row[], cols: readonly Field[]): AgStageItem[] {
  const out: AgStageItem[] = [];
  for (const e of res.edits || []) {
    const r = rows[e.row], f = cols[e.col];
    if (r && f && e.from !== e.to) out.push({ i: r.i, f: f.id, from: e.from, to: e.to, kind: 'edit' });
  }
  return out;
}

/** Chữ thuần → đoạn văn và danh sách "- …"; mọi ký tự HTML được thoát. */
function textHtml(text: string): string {
  let html = '', list: string[] = [];
  const flush = (): void => { if (list.length) html += '<ul class="bl">' + list.map((x) => '<li>' + x + '</li>').join('') + '</ul>'; list = []; };
  text.split('\n').map((x) => x.trim()).filter(Boolean).forEach((line) => {
    const item = /^[-•]\s+(.*)$/.exec(line);
    if (item) { list.push(esc(item[1])); return; }
    flush(); html += '<p>' + esc(line) + '</p>';
  });
  flush();
  return html;
}

export function tableAnswerHtml(res: Pick<TableAnswer, 'answer' | 'loi'>, n: number): string {
  if (res.loi) return esc(res.loi);
  const head = n ? '<p class="lead">Đã soạn <b>' + n + ' thay đổi</b>. Xem lại bên dưới rồi bấm <b>Áp dụng</b>; bảng chỉ đổi sau khi bạn duyệt.</p>' : '';
  return head + textHtml(res.answer || (n ? '' : 'Mình chưa có câu trả lời cho câu này.'));
}
