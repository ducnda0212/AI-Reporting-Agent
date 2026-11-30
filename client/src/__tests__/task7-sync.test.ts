import { describe, expect, it } from 'vitest';
import { PROG_MAP, PROG_VALUES, STAGES } from '@/data/constants';
import { cellValue, fieldById, optsFor, spillCls } from '@/lib/cell';
import { snapshot, uidsOf, vCompare2 } from '@/lib/versions';
import { buildDraftPayload, hydrateDraft } from '@/store';
import type { AppState, Row, SessionDraftOut } from '@/types';

const ctx = { phaseBucket: {} };
const row = (i: number, ma: string, extra: Partial<Row> = {}): Row => ({
  i, ma, viec: 'V' + i, g: 'I.A.3', rawStatus: 'IN PROGRESS', rawProgress: '', rawPhase: '', end: '', ai: {}, ovr: {}, reasons: {}, stages: [], ...extra
} as Row);

describe('task 7: 4 giá trị Tiến độ, 12 bước, mã trùng', () => {
  it('PROG_VALUES / PROG_MAP / spillCls', () => {
    expect(PROG_VALUES).toEqual(['Đúng tiến độ', 'Chậm tiến độ', 'Không theo dõi', 'Có rủi ro']);
    expect(PROG_MAP['Not tracking']).toBe('Không theo dõi');
    expect(spillCls('Có rủi ro')).toBe('w');
    expect(spillCls('Không theo dõi')).toBe('n');
  });
  it('td không tự ép Tạm dừng khi Pending', () => {
    expect(cellValue(row(0, 'a', { rawStatus: 'Pending' }), fieldById('td')!, ctx)).toBeNull();
  });
  it('12 bước khớp normalizer', () => {
    expect(STAGES).toHaveLength(12);
    expect(STAGES[1]).toBe('Đặc tả yêu cầu nghiệp vụ');
    expect(optsFor(fieldById('buoc')!)![1]).toBe('2. Đặc tả yêu cầu nghiệp vụ');
  });
  it('snapshot khoá mã trùng bằng #n và giữ dữ liệu cả hai dòng', () => {
    const s = snapshot([row(0, 'x.x.x', { viec: 'A' }), row(1, 'x.x.x', { viec: 'B' })], ctx);
    expect(s['x.x.x#1|viec']).toBe('A');
    expect(s['x.x.x#2|viec']).toBe('B');
  });
  it('vCompare2 chỉ đếm Chậm tiến độ vào late', () => {
    const snap = { 'a|tt': 'Đang thực hiện', 'a|td': 'Chậm tiến độ', 'b|tt': 'Đang thực hiện', 'b|td': 'Không theo dõi', 'c|tt': 'Đang thực hiện', 'c|td': 'Tạm dừng' };
    const side = { key: 'cur', wk: 'w3' as const, snap };
    expect(vCompare2(side, side, []).B.late).toBe(1);
  });
  it('rawProgress On Hold -> td null', () => {
    expect(cellValue(row(0, 'a', { rawProgress: 'On Hold' }), fieldById('td')!, ctx)).toBeNull();
  });
  it('uid ổn định khi bật/tắt hiển thị dòng trùng mã', () => {
    const all = [row(0, 'd', { viec: 'A' }), row(1, 'd', { viec: 'B', isNew: true }), row(2, 'd', { viec: 'C' })];
    const vis = [all[0], all[2]]; // dòng B bị ẩn lúc chốt
    const snap = snapshot(vis, ctx, all);
    expect(snap['d#1|viec']).toBe('A');
    expect(snap['d#3|viec']).toBe('C');
    expect(snap['d#2|viec']).toBeUndefined();
    // lúc so sánh mọi dòng hiển thị: d#3 phải trỏ đúng dòng C
    const side = { key: 'x', wk: 'w3' as const, snap: { ...snap, 'd#3|tt': 'Đang thực hiện' } };
    const c = vCompare2(side, side, all);
    expect(c.both).toContain('d#3');
    expect(snapshot(all, ctx, all)['d#2|viec']).toBe('B');
  });
  it('ghi chú nháp theo uid: dòng trùng mã không đè nhau', () => {
    const rows = [row(0, 'd', { ovr: { tt: 'A' } }), row(1, 'd', { ovr: {} }), row(2, 'd', { ovr: { tt: 'C' } })];
    expect(uidsOf(rows)).toEqual(['d#1', 'd#2', 'd#3']);
    const p = buildDraftPayload({ allRows: rows, sessionId: 's', cycleId: 'c' } as unknown as AppState);
    expect(p.overrides).toEqual({ 'd#1': { tt: 'A' }, 'd#2': {}, 'd#3': { tt: 'C' } });
    const d = { allRows: [] } as unknown as AppState;
    hydrateDraft(d as never, { rows, overrides: p.overrides } as unknown as SessionDraftOut);
    expect(d.allRows.map((r) => r.ovr)).toEqual([{ tt: 'A' }, {}, { tt: 'C' }]);
  });
});
