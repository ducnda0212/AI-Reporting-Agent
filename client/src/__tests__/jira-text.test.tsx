import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import type { InsightBlock } from '@/lib/api';
import { isLongText, parseComments, plainText, splitIssue, whenOf } from '@/lib/jiraText';
import { InsightPanel } from '@/views/Assistant/InsightPanel';

const ID = '712020:06d9fc8c-0213-4774-80f7-bb33e3c672fc';
const CM = '30/Nov/26 1:00 PM;' + ID + ';[Tech Lead - Người A] Báo cáo quá tải trưa 26/11: lượng đơn tăng 2,2 lần. '
  + '30/Nov/26 1:05 PM;' + ID + ';[PO - Người B] Đã chốt tạm hạ ngưỡng xuống 7 phút.';
const VD = 'Lưu lượng đơn tăng đột biến hơn 2 lần do chương trình ưu đãi, tỷ lệ hủy đơn tăng mạnh (Đề xuất: Kích hoạt khẩn cấp quy tắc tự động tách đơn)';

describe('Đọc chữ Jira dài', () => {
  it('comment Jira: tách từng comment, đổi giờ sang 24h, bỏ mã tài khoản, tách vai trò và người viết', () => {
    const c = parseComments(CM);
    expect(c).toHaveLength(2);
    expect(c[0]).toEqual({ when: '30/11 13:00', role: 'Tech Lead', who: 'Người A', text: 'Báo cáo quá tải trưa 26/11: lượng đơn tăng 2,2 lần.' });
    expect(c[1].role).toBe('PO');
    expect(plainText(CM)).not.toContain(ID);
    expect(plainText(CM).split('\n')).toHaveLength(2);
    expect(parseComments('Ghi chú thường, không phải comment Jira')).toEqual([]);
    expect(whenOf('30/Nov/26 12:05 AM')).toBe('30/11 00:05');
    expect(whenOf('2026-11-30 09:15')).toBe('30/11 09:15');
  });

  it('ô vấn đề: tách ngày đầu dòng và phần (Đề xuất: …) cuối câu, giữ ngoặc bên trong', () => {
    expect(splitIssue(VD)).toEqual([{ date: '', text: 'Lưu lượng đơn tăng đột biến hơn 2 lần do chương trình ưu đãi, tỷ lệ hủy đơn tăng mạnh', sug: 'Kích hoạt khẩn cấp quy tắc tự động tách đơn' }]);
    const p = splitIssue('[2026-11-27] PO bị quá tải (vì việc đột xuất) (Đề xuất: Điều phối (gấp) thêm người)');
    expect(p[0]).toEqual({ date: '27/11', text: 'PO bị quá tải (vì việc đột xuất)', sug: 'Điều phối (gấp) thêm người' });
    expect(isLongText('Chậm tiến độ')).toBe(false);
    expect(isLongText(VD)).toBe(true);
  });

  it('thẻ dự án: giá trị ngắn là chip, chữ dài là đoạn có tiêu đề; comment không lộ mã tài khoản; bảng đưa chữ dài xuống dòng phụ', () => {
    const LIST: InsightBlock = { loai: 'danh_sach', tieu_de: '1 dự án khớp điều kiện', ly_do: 'lọc', mac_dinh: 'the', views: ['the', 'bang'], tong: 1,
      cot: [{ k: 'tt', nhan: 'Tiến độ' }, { k: 'vd', nhan: 'Vấn đề, rủi ro và đề xuất' }, { k: 'cm', nhan: 'Comment' }],
      hang: [{ ma: 'I.A.4.1', ten: 'Tối ưu ghép đơn', o: { tt: 'Chậm tiến độ', vd: VD, cm: CM } }] } as InsightBlock;
    const props = { onPick: () => undefined, known: () => true, onCode: () => undefined };
    const h = renderToString(<InsightPanel blocks={[LIST]} picked={{}} {...props} />);
    expect(h).toContain('Tiến độ: Chậm tiến độ');
    expect(h).not.toContain('Vấn đề, rủi ro và đề xuất: ');   // không còn nhét chữ dài vào chip
    expect(h).toContain('ix-lf');
    expect(h).toContain('class="ix-sg"');
    expect(h).toContain('Tech Lead');
    expect(h).toContain('30/11 13:00');
    expect(h).not.toContain(ID);
    const t = renderToString(<InsightPanel blocks={[LIST]} picked={{ 0: ['bang'] }} {...props} />);
    expect(t).toContain('ix-tb');
    expect(t).toContain('class="sub"');
    expect(t).not.toContain(ID);
  });
});
