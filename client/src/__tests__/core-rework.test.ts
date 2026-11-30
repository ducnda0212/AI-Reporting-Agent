import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { setCycle } from '@/data/constants';
import { weeksOf } from '@/lib/cell';
import { resolvePart } from '@/lib/xlsx';
import { uidsOf, vCompare2, vhList } from '@/lib/versions';
import { api } from '@/services/api';
import { flushDraftKeepalive, getState, initialState, mutate, resetStore, scheduleDraftSync } from '@/store';
import { applyIngest, uploadFile } from '@/store/actions/flow';
import { applyEdit, arrow, grpTog, gotoRef, revertCell } from '@/store/actions/grid';
import { verOpen, vlExitEdit } from '@/store/actions/versions';
import type { IngestResponse, VersionItem } from '@/types';
import { FIXTURE_WEEKS } from './fixtures';

beforeEach(() => resetStore());
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const W4 = FIXTURE_WEEKS.map((w) => ({ ...w, cur: w.k === 'w4', future: false }));
const row = (i: number, key: string, ma: string, extra: Record<string, unknown> = {}) =>
  ({ i, key, g: 'G', real: true, ma, viec: 'V' + i, ovr: {}, ai: {}, reasons: {}, stages: [], ...extra }) as never;
const res = (sid: string, rows: unknown[] = []): IngestResponse => ({
  success: true, session_id: sid, file_name: sid + '.csv', is_duplicate_file: false, file_cols: [], groups: [], orphans: [], blockers: [], warnings: [],
  applied_mapping: { id: '', name: '', matched_cols: 0, total_cols: 0 }, rows,
  file_stats: { total_rows: 0, total_cols: 0, skipped_empty_rows: 0, matched_projects: 0, dup_groups: 0, dup_cols: 0, used_cols: 0, sheet_index: 0 },
  diff_summary: { has_previous_session: false, added_projects: [], removed_projects: [], modified_count: 0, schema_changes: [] }
}) as unknown as IngestResponse;
const VER = (extra: Partial<VersionItem> = {}): VersionItem => ({
  id: 'ver_2026_11_w4_v1', session_id: 's1', cycle_id: '2026_11_w4', wk: 'w4', v: 1, by: 'A', at: '26/11 12:00', note: '', exported: null,
  stats: { rows: 1, hand: 0, ai: 0 }, changes: [], mine: true, fileName: 'g.csv', snap: {}, ...extra
});

describe('UID khớp máy chủ (row_uids)', () => {
  it('uidsOf: Issue key khi duy nhất, ngược lại ma#lần-xuất-hiện đếm trên mọi dòng cùng mã', () => {
    expect(uidsOf([{ key: 'PKD-2', ma: 'I.A.3.1' }, { key: '', ma: 'I.A.3.1' }, { key: '', ma: 'I.A.3.1' }])).toEqual(['PKD-2', 'I.A.3.1#2', 'I.A.3.1#3']);
    expect(uidsOf([{ key: 'A', ma: 'x' }, { key: 'A', ma: 'x' }])).toEqual(['x#1', 'x#2']);
    expect(uidsOf([{ key: 'K1', ma: 'a' }, { key: 'K2', ma: 'b' }])).toEqual(['K1', 'K2']);
  });

  it('mở bản chốt cũ khoá theo mã: ghi đúng dòng có mã duy nhất', async () => {
    mutate((d) => {
      d.loaded = true; d.sessionId = 's1'; d.cycleId = '2026_11_w4'; d.weeks = W4;
      d.allRows = [row(0, 'K1', 'm1'), row(1, 'K2', 'm2'), row(2, 'K3', 'm2')];
    });
    const v = VER({ snap: { 'm1|note': 'từ bản cũ', 'm2|note': 'mã trùng không rõ dòng nào' } });
    mutate((d) => { d.versions = [v]; });
    await verOpen('w4|1');
    const rows = getState().allRows as unknown as { note?: string }[];
    expect(rows[0].note).toBe('từ bản cũ');
    expect(rows[1].note).toBe('mã trùng không rõ dòng nào'); // bản cũ khoá m2 = dòng m2 đầu tiên (m2#2 mới là dòng sau)
    expect(rows[2].note ?? '').toBe('');
  });

  it('so sánh hai bản hiển thị Mã DA, không hiện mã Jira', () => {
    const a = { key: 'A', wk: 'w4' as const, snap: { 'PKD-2|ma': 'I.A.3.1', 'PKD-2|tt': 'Đang thực hiện', 'PKD-2|viec': 'X' } };
    const b = { key: 'B', wk: 'w4' as const, snap: { 'PKD-2|ma': 'I.A.3.1', 'PKD-2|tt': 'Đã hoàn thành', 'PKD-2|viec': 'X' } };
    const c = vCompare2(a, b, [row(0, 'PKD-2', 'I.A.3.1')] as never);
    const shown = [...c.bad, ...c.good, ...c.edits].map((x) => x.ma);
    expect(shown.length).toBeGreaterThan(0);
    expect(new Set(shown)).toEqual(new Set(['I.A.3.1']));
  });
});

describe('Tuần theo kỳ trong state', () => {
  it('vhList và weeksOf dùng tuần của state, không phải biến toàn cục', () => {
    setCycle('2026-11-26', []); // toàn cục rỗng
    expect(weeksOf({ weeks: W4 }).length).toBeGreaterThan(0);
    expect(vhList([], { weeks: W4 }).some((x) => x.k === 'cur')).toBe(true);
  });
});

describe('Cô lập phiên', () => {
  it('initialState().lockBy rỗng, không mặc định tên người', () => {
    expect(initialState().lockBy).toBe('');
  });

  it('nhập phiên khác xoá hết trạng thái gắn với phiên cũ; tính lại cùng phiên thì giữ', () => {
    mutate((d) => {
      d.loaded = true; d.sessionId = 's1'; d.fmt = { '0|viec': { b: true } }; d.wrap = { '0|viec': true };
      d.log = [{ t: '1', day: '1', seq: 1, a: 'Sửa ô', o: 'x', d: '', r: 'Thành công' } as never]; d.logSeq = 1; d.lockSeq = 1;
      d.editWk = 'w3'; d.openedVer = 'w3|1'; d.exported = 'f.xlsx'; d.sel = { i: 0, f: 'viec' }; d.search = 'abc'; d.onlyFix = true;
      d.collapsed = { G: true }; d.colFilter = { tt: { x: true } } as never; d.sort = { f: 'viec', dir: 1 } as never;
    });
    applyIngest(res('s1'), { keepTouched: true });  // cùng phiên: giữ
    expect(getState().fmt).toEqual({ '0|viec': { b: true } });
    expect(getState().logSeq).toBe(1);
    applyIngest(res('s2'));                          // phiên khác: xoá
    const s = getState();
    expect([s.fmt, s.wrap, s.log, s.logSeq, s.lockSeq, s.editWk, s.openedVer, s.exported, s.sel, s.range, s.search, s.onlyFix, s.collapsed, s.colFilter, s.sort])
      .toEqual([{}, {}, [], 0, 0, null, null, null, null, null, '', false, {}, {}, null]);
    expect(s.po.open).toBe(false);
    expect(s.find.q).toBe('');
  });

  it('uploadFile gửi nốt bản nháp đang chờ của phiên cũ trước khi nạp file mới', async () => {
    mutate((d) => { d.loaded = true; d.sessionId = 'old'; d.cycleId = '2026_11_w4'; d.allRows = [row(0, 'K1', 'm1')]; });
    scheduleDraftSync(getState());
    const save = vi.spyOn(api, 'saveDraft').mockResolvedValue({ success: true, session_id: 'old', updated_at: '' });
    vi.spyOn(api, 'ingestUpload').mockRejectedValue(new Error('x'));
    await uploadFile(new File(['a'], 'a.csv'));
    expect(save).toHaveBeenCalledWith('old', expect.objectContaining({ session_id: 'old' }));
  });

  it('đóng tab: bản nháp đang chờ được gửi bằng fetch keepalive', () => {
    mutate((d) => { d.loaded = true; d.sessionId = 's1'; d.cycleId = '2026_11_w4'; d.allRows = [row(0, 'K1', 'm1')]; });
    const f = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal('fetch', f);
    flushDraftKeepalive();
    expect(f).not.toHaveBeenCalled();      // không có gì đang chờ
    scheduleDraftSync(getState());
    flushDraftKeepalive();
    expect(f).toHaveBeenCalledWith(expect.stringContaining('/sessions/s1/draft'), expect.objectContaining({ method: 'PUT', keepalive: true }));
  });
});

describe('Mở bản cũ qua phiên khác', () => {
  it('nạp phiên + nháp của bản, đặt editWk, "Về tuần này" quay lại phiên đang làm', async () => {
    mutate((d) => {
      d.loaded = true; d.sessionId = 's1'; d.cycleId = '2026_11_w4'; d.weeks = W4; d.allRows = [row(0, 'K1', 'm1')];
      d.versions = [VER({ session_id: 's2', snap: { 'm9|ma': 'm9' } })];
    });
    const sess = vi.spyOn(api, 'getSession').mockResolvedValue(res('s2', [row(0, 'K9', 'm9')]));
    const draft = vi.spyOn(api, 'getDraft').mockResolvedValue(null);
    await verOpen('w4|1');
    expect(sess).toHaveBeenCalledWith('s2');
    expect(draft).toHaveBeenCalledWith('s2');
    expect(getState().sessionId).toBe('s2');
    expect(getState().editWk).toBe('w4');          // cả khi là tuần hiện tại: banner "đang sửa bản cũ"
    const back = vi.spyOn(api, 'getSession').mockResolvedValue(res('s1', [row(0, 'K1', 'm1')]));
    vi.spyOn(api, 'getDraft').mockResolvedValue(null);
    vlExitEdit();
    await vi.waitFor(() => expect(getState().sessionId).toBe('s1'));
    expect(back).toHaveBeenCalledWith('s1');
    expect(getState().editWk).toBeNull();
  });
});

describe('Lưới: ô sửa tay, chọn dòng, đi tới ô', () => {
  const setup = (): void => mutate((d) => {
    d.loaded = true; d.sessionId = 's1'; d.cycleId = '2026_11_w4'; d.weeks = W4;
    d.allRows = [row(0, 'K1', 'I.A.1.1', { output: 'An' }), row(1, 'K2', 'I.A.1.2', { output: 'Bình' })];
  });

  it('khôi phục về nguồn bỏ dấu "đã sửa" (touched) của ô', () => {
    setup();
    applyEdit(0, 'output', 'Sửa tay');
    expect(getState().touched['0|output']).toBe(1);
    applyEdit(0, 'output', 'An');                    // gõ lại đúng giá trị nguồn
    expect(getState().touched['0|output']).toBeUndefined();
    applyEdit(0, 'output', 'Lại sửa');
    mutate((d) => { d.sel = { i: 0, f: 'output' }; });
    revertCell();
    expect(getState().touched['0|output']).toBeUndefined();
    expect(getState().allRows[0].ovr.output).toBeUndefined();
  });

  it('mũi tên đặt lại điểm neo chọn dòng; ẩn/hiện khối cột bỏ ô đang chọn nằm trong cột ẩn', () => {
    setup();
    mutate((d) => { d.sel = { i: 0, f: 'viec' }; d.rowSelAnchor = '1'; });
    arrow(1, 0, false);
    expect(getState().rowSelAnchor).toBe('#');
    mutate((d) => { d.sel = { i: 0, f: 'pic' }; });
    grpTog('info');
    expect(getState().sel).toBeNull();
  });

  it('gotoRef tìm trong các dòng đang hiển thị trước và bỏ bộ lọc khi dòng bị ẩn', () => {
    setup();
    mutate((d) => { d.search = 'không khớp'; d.onlyFix = true; });
    expect(gotoRef('I.A.1.2')).toBe(true);
    expect(getState().sel).toEqual({ i: 1, f: 'viec' });
    expect(getState().search).toBe('');
    expect(getState().onlyFix).toBe(false);
  });
});

describe('Đọc file Excel xem trước', () => {
  it('resolvePart không nhân đôi xl/ và xử lý ../', () => {
    expect(resolvePart('worksheets/sheet1.xml')).toBe('xl/worksheets/sheet1.xml');
    expect(resolvePart('/xl/worksheets/sheet1.xml')).toBe('xl/worksheets/sheet1.xml');
    expect(resolvePart('xl/worksheets/sheet1.xml')).toBe('xl/worksheets/sheet1.xml');
    expect(resolvePart('./worksheets/sheet2.xml')).toBe('xl/worksheets/sheet2.xml');
    expect(resolvePart('../xl/worksheets/sheet1.xml')).toBe('xl/worksheets/sheet1.xml');
  });
});
