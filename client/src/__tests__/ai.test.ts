/* Trợ lý AI tại chỗ và khung "AI soạn ra sao" theo tuần đang mở của kỳ (không cứng tuần 3), cùng nhận diện mã x.x.* / Issue key. */
import { describe, expect, it } from 'vitest';
import { trRules } from '@/data/constants';
import { askAnswer, trInputs, type AskCtx } from '@/lib/ai';
import type { Row } from '@/types';

const W4 = [
  { k: 'w3', name: 'Tuần 03/11 · 15–22/11', range: '15–22/11', cur: false, future: false, start: '2026-11-15', end: '2026-11-22' },
  { k: 'w4', name: 'Tuần 04/11 · 23–30/11', range: '23–30/11', cur: true, future: false, start: '2026-11-23', end: '2026-11-30' }
];
const mk = (i: number, ma: string, o: Partial<Row> = {}): Row => ({
  i, ma, viec: 'Việc ' + ma, key: 'PMO-' + (i + 1), g: '', real: true, ovr: {}, ai: {}, reasons: {}, stages: [], pr: [], prw: {}, rawProgress: '', rawStatus: '', comment: '', done: 1, total: 2, ...o,
} as unknown as Row);
const rows = [
  mk(0, 'I.A.3.1', { prw: { w4: { date: '2026-11-25', done: 'xong A', plan: 'làm B' } } }),
  mk(1, 'x.x.20', { prw: { w3: { date: '2026-11-19', done: 'cũ', plan: 'cũ' } }, pr: [{ date: '2026-11-19', done: 'cũ', plan: 'cũ' }] }),
  mk(2, 'PMOGOLD-129'),
];
const ctx: AskCtx = { rows, allRows: rows, sel: null, phaseBucket: {}, weeks: W4 };

describe('Trợ lý AI theo tuần đang mở', () => {
  it('"Tóm tắt tuần này" khi kỳ ở Tuần 4 ghi đúng Tuần 04/11, đếm dự án chưa cập nhật theo prw.w4', () => {
    const h = askAnswer('Tóm tắt tuần này', ctx).html;
    expect(h).toContain('Tuần 04/11 có <b>3 dự án</b>');
    expect(h).toContain('2 dự án chưa có Progress Report tuần này');
    expect(h).not.toContain('Tuần 3/11');
    expect(h).not.toContain('15–22/11');
  });

  it('hỏi theo mã x.x.* và Issue key tìm đúng dòng; dòng chỉ có report tuần trước báo chưa cập nhật tuần 23–30/11', () => {
    const h = askAnswer('x.x.20 thế nào', ctx).html;
    expect(h).toContain('<b>x.x.20</b> · Việc x.x.20');
    expect(h).toContain('chưa có dòng nào tuần 23–30/11, lần gần nhất 19/11');
    expect(askAnswer('PMOGOLD-129 thế nào', ctx).html).toContain('<b>PMOGOLD-129</b> · Việc PMOGOLD-129');
    expect(askAnswer('I.A.3.1 thế nào', ctx).html).toContain('có cập nhật tuần này');
  });

  it('lệnh sửa nhắc Issue key không có trong file thì báo rõ; số phiên bản v1.2.3 không bị coi là mã', () => {
    expect(askAnswer('Đổi Note của PMO-999 thành abc', ctx).html).toContain('Không có dự án mã <b>PMO-999</b>');
    expect(askAnswer('Đổi Note của I.A.3.1 thành bản v1.2.3', ctx).html).not.toContain('Không có dự án mã');
  });

  it('mã gõ chữ thường vẫn tìm được dòng; mã đầu tiên không có trong bảng thì dùng mã kế tiếp có thật', () => {
    const R = [mk(0, 'I.A.3.1', { note: 'cũ', ai: { w4kh: { text: 'nháp', why: '', src: '', ok: false } } }), ...rows.slice(1)];
    const c: AskCtx = { ...ctx, rows: R, allRows: R };
    expect(askAnswer('i.a.3.1 thế nào', c).html).toContain('<b>I.A.3.1</b> · Việc I.A.3.1');
    expect(askAnswer('Xóa Note của i.a.3.1', c).stagedItems).toMatchObject([{ i: 0, f: 'note', to: '' }]);
    expect(askAnswer('duyệt nháp i.a.3.1', c).stagedItems).toMatchObject([{ i: 0, f: 'w4kh', kind: 'approve' }]);
    expect(askAnswer('Điền Note Đã họp cho i.a.3.1', c).stagedItems).toMatchObject([{ i: 0, f: 'note', to: 'Đã họp' }]);
    expect(askAnswer('COVID-19 ảnh hưởng I.A.3.1 không', c).html).toContain('<b>I.A.3.1</b> · Việc I.A.3.1');
  });

  it('khung "AI soạn ra sao" và luật viết lấy nhãn tuần của kỳ', () => {
    expect(trInputs(rows[0], ctx).groups[0].note).toBe('thuộc tuần 23–30/11');
    expect(trInputs(rows[1], ctx).groups[0].note).toBe('không có dòng nào trong tuần 23–30/11, dùng lần cập nhật gần nhất');
    expect(trRules('w4kh', '23–30/11')[0]).toBe('Chỉ lấy từ mục “Công việc sẽ làm” của tuần 23–30/11');
    expect(trRules('kh', '23–30/11')).toEqual(trRules('w4kh', '23–30/11'));
    expect(trRules('w1vd', 'này')).toEqual(trRules('vd', 'này'));
    expect(trRules('rui', 'này')[0]).toBe('Chọn 1 trong 3 mức: Thấp, Trung bình, Cao');
  });
});
