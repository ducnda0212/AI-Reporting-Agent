/* Trình bày gọn các ô chữ dài lấy từ Jira (dùng trong thẻ / bảng Insight): comment Jira và ô "Vấn đề, rủi ro và đề xuất".
   Chỉ đổi cách hiển thị, không sửa nội dung: bỏ mã tài khoản Jira, tách từng comment (giờ, vai trò, người viết, nội dung),
   tách ngày đầu dòng "[yyyy-mm-dd]" và phần "(Đề xuất: …)" cuối câu ra dòng riêng. */

const MON: Record<string, string> = { jan: '01', feb: '02', mar: '03', apr: '04', may: '05', jun: '06', jul: '07', aug: '08', sep: '09', oct: '10', nov: '11', dec: '12' };
/* đầu một comment Jira: "30/Nov/26 1:00 PM;<mã tài khoản>;" hoặc "2026-11-30 13:00;<mã tài khoản>;" */
const HEAD = /(\d{1,2}\/[A-Za-z]{3}\/\d{2,4}\s+\d{1,2}:\d{2}(?:\s*[AaPp][Mm])?|\d{4}-\d{2}-\d{2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?)\s*;\s*([^;\s]*)\s*;\s*/g;

export interface JiraComment { when: string; role: string; who: string; text: string }
export interface IssuePart { date: string; text: string; sug: string }

/** "30/Nov/26 1:00 PM" → "30/11 13:00"; "2026-11-30 13:00" → "30/11 13:00". Không đọc được thì trả nguyên chữ. */
export function whenOf(s: string): string {
  let m = /^(\d{1,2})\/([A-Za-z]{3})\/\d{2,4}\s+(\d{1,2}):(\d{2})\s*([AaPp][Mm])?/.exec(s.trim());
  if (m) {
    let h = +m[3];
    const ap = (m[5] || '').toLowerCase();
    if (ap === 'pm' && h < 12) h += 12;
    if (ap === 'am' && h === 12) h = 0;
    return m[1].padStart(2, '0') + '/' + (MON[m[2].toLowerCase()] || m[2]) + ' ' + String(h).padStart(2, '0') + ':' + m[4];
  }
  m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?/.exec(s.trim());
  return m ? m[3] + '/' + m[2] + (m[4] ? ' ' + m[4].padStart(2, '0') + ':' + m[5] : '') : s;
}

/** Tách chuỗi comment Jira thành từng comment. Không đúng định dạng comment Jira thì trả []. */
export function parseComments(raw: string): JiraComment[] {
  const s = String(raw ?? '').trim();
  const heads = [...s.matchAll(HEAD)];
  if (!heads.length) return [];
  const out: JiraComment[] = [];
  const pre = s.slice(0, heads[0].index).trim();
  if (pre) out.push({ when: '', role: '', who: '', text: pre });
  heads.forEach((m, k) => {
    const end = k + 1 < heads.length ? heads[k + 1].index! : s.length;
    let text = s.slice(m.index! + m[0].length, end).trim(), role = '', who = '';
    const a = /^\[([^\]]{1,80})\]\s*/.exec(text);
    if (a) {
      text = text.slice(a[0].length).trim();
      const p = a[1].split(/\s+[-–]\s+/);
      if (p.length > 1) { role = p[0].trim(); who = p.slice(1).join(' - ').trim(); } else who = a[1].trim();
    }
    if (text || who) out.push({ when: whenOf(m[1]), role, who, text });
  });
  return out;
}

/** Ô vấn đề dài: mỗi đoạn (xuống dòng hoặc bắt đầu bằng "[yyyy-mm-dd]") tách ngày, nội dung và phần đề xuất cuối câu. */
export function splitIssue(raw: string): IssuePart[] {
  return String(raw ?? '').split(/\n+|(?=\[\d{4}-\d{2}-\d{2}\])/).map((x) => x.trim()).filter(Boolean).map((x) => {
    let date = '', text = x, sug = '';
    const d = /^\[(\d{4})-(\d{2})-(\d{2})\]\s*/.exec(text);
    if (d) { date = d[3] + '/' + d[2]; text = text.slice(d[0].length); }
    const g = /\s*\((?:đề xuất|đề nghị|de xuat)\s*:\s*([\s\S]+)\)\s*\.?\s*$/iu.exec(text);
    if (g && g.index > 0) { sug = g[1].trim(); text = text.slice(0, g.index).trim(); }
    return { date, text, sug };
  });
}

/** Ô chữ dài (đưa xuống thành đoạn riêng thay vì nhét vào chip). */
export const isLongText = (v: unknown): boolean => { const s = String(v ?? ''); return s.length > 48 || s.includes('\n'); };

/** Bản chữ thường cho bảng: comment Jira thành từng dòng "30/11 13:00 · Vai trò · Người: nội dung", không còn mã tài khoản. */
export function plainText(v: unknown): string {
  const s = String(v ?? ''), cm = parseComments(s);
  return cm.length ? cm.map((c) => { const h = [c.when, c.role, c.who].filter(Boolean).join(' · '); return (h ? h + ': ' : '') + c.text; }).join('\n') : s;
}
