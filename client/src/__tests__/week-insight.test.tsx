import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { riskLabel, weekStats, type WkItem } from '@/lib/weekInsight';
import { WeekInsight } from '@/views/Assistant/WeekInsight';

const LATE = 'Chậm tiến độ', RISK = 'Có nguy cơ chậm', OK = 'Đúng tiến độ';
const it1 = (i: number, tt: string, g: string, prio: string, rui = '', pct: number | null = null): WkItem => ({ i, ma: 'I.A.' + i + '.1', name: 'Dự án ' + i, tt, g, prio, rui, pct });
const ITEMS: WkItem[] = [
  it1(1, LATE, 'a', 'P1', 'Cao', 40), it1(2, RISK, 'a', 'P1', 'Trung bình', 10), it1(3, OK, 'a', 'P2', 'Thấp', 90),
  it1(4, LATE, 'b', 'P2', 'Cao', null), it1(5, OK, 'b', '', ''), it1(6, OK, 'c', 'P3', 'Thấp', 100), it1(7, RISK, 'c', 'P3', 'cao'),
];
const name = (k: string): string => ({ a: 'Nhóm A', b: 'Nhóm B', c: 'Nhóm C' })[k] ?? k;

describe('weekStats: số liệu Insight tuần tính từ bảng', () => {
  const st = weekStats(ITEMS, name);
  it('đếm theo tình trạng', () => {
    expect([st.n, st.late, st.risk, st.ok]).toEqual([7, 2, 2, 3]);
  });
  it('nhóm xếp theo số dự án có vấn đề, rồi theo số dòng; mỗi nhóm cộng đúng', () => {
    expect(st.groups.map((g) => g.label)).toEqual(['Nhóm A', 'Nhóm B', 'Nhóm C']);
    expect(st.groups[0]).toMatchObject({ n: 3, late: 1, risk: 1, ok: 1 });
    expect(st.groups.reduce((n, g) => n + g.n, 0)).toBe(7);
  });
  it('Priority xếp P1, P2, P3 và dự án chưa có Priority nằm cuối', () => {
    expect(st.prio.map((p) => p.label)).toEqual(['P1', 'P2', 'P3', 'Chưa có']);
    expect(st.prio[3].n).toBe(1);
  });
  it('mức rủi ro đủ bốn mức, đọc được chữ thường', () => {
    expect(st.rui.map((r) => [r.label, r.n])).toEqual([['Cao', 3], ['Trung bình', 1], ['Thấp', 2], ['Chưa có', 1]]);
    expect(riskLabel('cao')).toBe('Cao');
    expect(riskLabel('')).toBe('Chưa có');
  });
  it('cần chú ý: chậm trước, nguy cơ sau, cùng loại thì Priority nhỏ trước', () => {
    expect(st.focus.map((f) => f.i)).toEqual([1, 4, 2, 7]);
    expect(st.focus[0].gn).toBe('Nhóm A');
  });
  it('giới hạn số nhóm hiện trên biểu đồ', () => {
    const many = Array.from({ length: 10 }, (_, i) => it1(i, OK, 'g' + i, 'P1'));
    expect(weekStats(many, (k) => k, 4).groups).toHaveLength(4);
  });
  it('bảng rỗng không lỗi', () => {
    const e = weekStats([], name);
    expect([e.n, e.late, e.groups.length, e.focus.length]).toEqual([0, 0, 0, 0]);
  });
});

describe('WeekInsight: panel Insight tuần ở màn chào', () => {
  const view = (items: WkItem[]): string => renderToString(<WeekInsight week="Tuần 04/11" items={items} groupName={name} onAsk={() => undefined} />);
  it('compact (khung Trợ lý AI): giữ donut và Cần chú ý, bỏ biểu đồ đổi dạng', () => {
    const h = renderToString(<WeekInsight compact week="Tuần 04/11" items={ITEMS} groupName={name} onAsk={() => undefined} />);
    expect(h).toContain('ah-wk compact'); expect(h).toContain('ah-donut'); expect(h).toContain('Cần chú ý');
    expect(h).not.toContain('ah-chart'); expect(h).not.toContain('Mức rủi ro');
  });
  it('có donut, ba dạng biểu đồ, danh sách cần chú ý và dòng ghi chú', () => {
    const h = view(ITEMS);
    expect(h).toContain('ah-donut');
    expect(h).toContain('Theo nhóm');
    expect(h).toContain('Priority');
    expect(h).toContain('Mức rủi ro');
    expect(h).toContain('ah-bars');
    expect(h).toContain('Cần chú ý');
    expect(h).toContain('I.A.1.1');
    expect(h).toContain('Nhóm A');
    expect(h).toContain('không gọi AI');
  });
  it('không có nháp AI chờ duyệt', () => {
    expect(view(ITEMS)).not.toContain('nháp');
  });
  it('chỉ hiện 3 dự án đầu, phần còn lại sau nút "Xem thêm"', () => {
    const h = view(ITEMS);
    expect(h).toContain('Xem thêm 1 dự án');
    expect(h).not.toContain('I.A.7.1');
  });
  it('không có dự án nào chậm: báo bình thường thay vì danh sách rỗng', () => {
    const h = view([it1(1, OK, 'a', 'P1'), it1(2, OK, 'b', 'P2')]);
    expect(h).toContain('Chưa thấy dự án chậm');
    expect(h).not.toContain('Xem thêm');
  });
  it('bảng rỗng: hướng dẫn nhập file thay vì biểu đồ trống', () => {
    const h = view([]);
    expect(h).toContain('Chưa có số liệu');
    expect(h).not.toContain('ah-donut');
  });
});
