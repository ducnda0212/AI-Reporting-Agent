import { describe, it, expect, beforeEach, vi } from 'vitest';
import { defaultCycleFor, getState, mutate, resetStore } from '@/store';
import { setCycle, WK_TXT } from '@/data/constants';
import { activeWkOf, aiFieldsOf, isRequired, cellValue, displayText, effectiveKind, fieldById, grpName, locked, wkShort } from '@/lib/cell';
import { snapshot } from '@/lib/versions';
import { aiStart, pendingList, reviewApprove, startReview } from '@/store/actions/ai';
import { draftRequestRow } from '@/lib/draftRemote';
import { colPreset, editCell, fixCells, tvLaterGrps, tvSetWeeks } from '@/store/actions/grid';

const wk = (k: string, cur: boolean, future: boolean, name: string, range: string, start: string, end: string) => ({ k, name, range, cur, future, start, end });
const NOV_W4 = [
  wk('w1', false, false, 'Tuần 01/11 · 31/10–06/11', '31/10–06/11', '2026-10-31', '2026-11-06'),
  wk('w2', false, false, 'Tuần 02/11 · 07–14/11', '07–14/11', '2026-11-07', '2026-11-14'),
  wk('w3', false, false, 'Tuần 03/11 · 15–22/11', '15–22/11', '2026-11-15', '2026-11-22'),
  wk('w4', true, false, 'Tuần 04/11 · 23–30/11', '23–30/11', '2026-11-23', '2026-11-30')
];
const DEC_W1 = [
  wk('w1', true, false, 'Tuần 01/12 · 01–06/12', '01–06/12', '2026-12-01', '2026-12-06'),
  wk('w2', false, true, 'Tuần 02/12 · 07–14/12', '07–14/12', '2026-12-07', '2026-12-14'),
  wk('w3', false, true, 'Tuần 03/12 · 15–22/12', '15–22/12', '2026-12-15', '2026-12-22'),
  wk('w4', false, true, 'Tuần 04/12 · 23–30/12', '23–30/12', '2026-12-23', '2026-12-30')
];

describe('Giai đoạn 3 phương án 1A: tuần động w1..w4', () => {
  beforeEach(() => resetStore());

  it('mở khoá w4 và khoá w3 thành "đã qua" khi kỳ là 2026_11_w4', () => {
    setCycle('2026-11-26', NOV_W4);
    mutate((d) => {
      d.loaded = true; d.weeks = NOV_W4;
      d.allRows = [{ i: 0, ma: 'I.C.1.2', ovr: {}, ai: {}, reasons: {}, stages: [], w4ht: 'Done W4', ht: 'Done W3' } as never];
    });
    const s = getState(), fW4 = fieldById('w4ht')!, fW3 = fieldById('ht')!;
    expect(WK_TXT.w4).toEqual(['w4ht', 'w4kh', 'w4vd']);
    expect(activeWkOf(s)).toBe('w4');
    expect(effectiveKind(fW4, s)).toBe('report');
    expect(effectiveKind(fW3, s)).toBe('past');
    expect(effectiveKind(fieldById('kh')!, s)).toBe('past');
    expect(locked(fW4, s)).toBe(false);
    expect(locked(fW3, s)).toBe(false);   // tuần đã chốt vẫn sửa được
    expect(cellValue(s.allRows[0], fW4, s)).toBe('Done W4');
    expect(displayText(s.allRows[0], fW4, s)).toBe('Done W4');
    mutate((d) => { expect(editCell(d, 0, 'w4ht', 'Updated W4')).toBe(true); });
    expect(getState().allRows[0].ovr.w4ht).toBe('Updated W4');
    mutate((d) => { expect(editCell(d, 0, 'ht', 'x')).toBe(true); });
    expect(getState().allRows[0].ovr.ht).toBe('x');
  });

  it('mở khoá w1 và w2..w4 thành "tương lai" khi kỳ là 2026_12_w1', () => {
    setCycle('2026-12-02', DEC_W1);
    const s = { weeks: DEC_W1 };
    expect(activeWkOf(s)).toBe('w1');
    expect(locked(fieldById('w1ht')!, s)).toBe(false);
    expect(effectiveKind(fieldById('w2ht')!, s)).toBe('future');
    expect(effectiveKind(fieldById('w4vd')!, s)).toBe('future');
    expect(locked(fieldById('w2ht')!, s)).toBe(false);   // tuần chưa tới cũng không bị khoá
    expect(displayText({ w2ht: 'x', ovr: {}, ai: {}, reasons: {} } as never, fieldById('w2ht')!, s as never)).toBe('');
  });

  it('không có tuần nào thì giữ hành vi cũ theo f.kind (w3 là tuần làm việc)', () => {
    setCycle('2026-11-22', []);
    expect(activeWkOf()).toBe('w3');
    expect(effectiveKind(fieldById('w4ht')!)).toBe('future');
    expect(locked(fieldById('w1ht')!)).toBe(false);   // tuần đã qua vẫn sửa được
    expect(locked(fieldById('ht')!)).toBe(false);
  });

  it('nhãn tuần và Cấu hình mẫu theo kỳ: tvSetWeeks ẩn các tuần trước tuần đang làm', () => {
    setCycle('2026-11-26', NOV_W4);
    mutate((d) => { d.weeks = NOV_W4; d.cycleId = '2026_11_w4'; });
    expect([wkShort('w1', '2026_12_w1'), wkShort('w3', '2026_11_w2'), wkShort('w4', '2026_11_w4')]).toEqual(['T01/12', 'T3/11', 'T4/11']);
    expect(grpName('w4', getState())).toBe('Tuần 04/11');
    expect(tvLaterGrps(getState())).toEqual([]);
    tvSetWeeks(2);
    const h = getState().hidden;
    expect([h.w1ht, h.w2ht, h.ht, h.w4ht]).toEqual([true, true, undefined, undefined]);
    tvSetWeeks(3);
    expect(getState().hidden.w2ht).toBeUndefined();
  });
});

describe('AI Draft theo tuần đang mở (không cứng tuần 3)', () => {
  beforeEach(() => resetStore());
  const row = (ai: Record<string, unknown>, extra: Record<string, unknown> = {}) =>
    ({ i: 0, ma: 'I.C.1.2', key: 'PMO-1', real: true, g: '', ovr: {}, ai, reasons: {}, stages: [], pr: [], prw: {}, rawProgress: '', rawStatus: '', ...extra } as never);

  it('aiFieldsOf: Tuần 4 → w4kh/w4vd, Tuần 1 → w1kh/w1vd, chưa có kỳ → kh/vd', () => {
    expect(aiFieldsOf({ weeks: NOV_W4 })).toEqual(['rui', 'w4kh', 'w4vd']);
    expect(aiFieldsOf({ weeks: DEC_W1 })).toEqual(['rui', 'w1kh', 'w1vd']);
    setCycle('2026-11-22', []);
    expect(aiFieldsOf()).toEqual(['rui', 'kh', 'vd']);
  });

  it('Tuần 4: cột w4kh/w4vd là AI, w4ht là báo cáo; ô đọc nháp AI trước nội dung máy chủ', () => {
    const s = { weeks: NOV_W4, phaseBucket: {} };
    expect(['w4ht', 'w4kh', 'w4vd', 'kh', 'vd'].map((id) => effectiveKind(fieldById(id)!, s))).toEqual(['report', 'ai', 'ai', 'past', 'past']);
    expect(['w1kh', 'w1vd', 'w2kh'].map((id) => effectiveKind(fieldById(id)!, { weeks: DEC_W1 }))).toEqual(['ai', 'ai', 'future']);
    expect(cellValue(row({ w4vd: { text: 'Nháp AI', why: '', src: '', ok: false } }, { w4vd: 'Từ Jira' }), fieldById('w4vd')!, s)).toBe('Nháp AI');
    expect(cellValue(row({}, { w4vd: 'Từ Jira' }), fieldById('w4vd')!, s)).toBe('Từ Jira');
    expect(cellValue(row({ w4kh: { text: 'x', why: '', src: '', ok: false } }), fieldById('w4kh')!, { weeks: DEC_W1, phaseBucket: {} })).toBeNull();
  });

  it('Tuần 4: soạn nháp, đếm chờ duyệt và ảnh chụp chốt bản đều theo w4kh/w4vd', () => {
    setCycle('2026-11-26', NOV_W4);
    mutate((d) => {
      d.loaded = true; d.weeks = NOV_W4;
      d.allRows = [row({}, { prw: { w4: { date: '2026-11-25', done: 'Blockers:\nchờ GPU', plan: 'chạy pilot' } } })];
    });
    aiStart();
    const a = getState().allRows[0].ai as Record<string, { text: string; ok: boolean }>;
    expect(Object.keys(a).sort()).toEqual(['rui', 'w4kh', 'w4vd']);
    expect(pendingList(getState())).toEqual(['0|rui', '0|w4kh', '0|w4vd']);
    mutate((d) => { (d.allRows[0].ai as Record<string, { ok: boolean }>).w4vd.ok = true; });
    const snap = snapshot(getState().allRows, getState());
    expect(snap['I.C.1.2|w4vd']).toBe(a.w4vd.text);
    expect(snap['I.C.1.2|w4kh']).toBeNull();   // nháp chưa duyệt không vào bản chốt
  });

  it('Tuần 1 (2026_12_w1): gửi prw.w1, soạn w1kh/w1vd, duyệt nháp trong chế độ duyệt từng ô', () => {
    setCycle('2026-12-02', DEC_W1);
    const prw = { w1: { date: '2026-12-02', done: 'Blockers:\nchờ dữ liệu', plan: 'chạy SIT' } };
    mutate((d) => { d.loaded = true; d.weeks = DEC_W1; d.allRows = [row({}, { prw })]; });
    expect(draftRequestRow(getState().allRows[0], () => '', false, getState()).weekReport).toEqual(prw.w1);
    aiStart();
    expect(Object.keys(getState().allRows[0].ai).sort()).toEqual(['rui', 'w1kh', 'w1vd']);
    expect(pendingList(getState())).toEqual(['0|rui', '0|w1kh', '0|w1vd']);
    startReview(['0|w1kh', '0|w1vd']);
    reviewApprove();
    const a = getState().allRows[0].ai as Record<string, { ok: boolean }>;
    expect([a.w1kh.ok, a.w1vd.ok, a.rui.ok]).toEqual([true, false, false]);
  });

  it('"Cột cần rà" ở Tuần 4 hiện cột AI của tuần 4, không hiện kh/vd của tuần 3 đã qua', () => {
    setCycle('2026-11-26', NOV_W4);
    mutate((d) => { d.weeks = NOV_W4; });
    colPreset('review');
    const h = getState().hidden;
    expect([h.w4kh, h.w4vd, h.rui, h.kh, h.vd]).toEqual([undefined, undefined, undefined, true, true]);
  });

  it('ô Vấn đề bắt buộc là của tuần đang mở: Tuần 4 đòi w4vd (nháp AI gỡ được), không đòi vd tuần 3 đã qua', () => {
    setCycle('2026-11-26', NOV_W4);
    mutate((d) => { d.loaded = true; d.weeks = NOV_W4; d.allRows = [row({})]; });
    expect(['vd', 'w4vd', 'w1vd', 'rui', 'ma'].map((id) => isRequired(fieldById(id)!, getState()))).toEqual([false, true, false, true, true]);
    const ofVd = (): string[] => fixCells(getState(), '').filter((x) => /vd$/.test(x.f)).map((x) => x.f + ': ' + x.why);
    expect(ofVd()).toEqual(['w4vd: chưa có nội dung — nhấp đúp để nhập']);
    aiStart();
    expect(ofVd()).toEqual(['w4vd: nháp AI chờ duyệt — nhấp đúp để duyệt']);
  });

  it('Tuần 3 giữ như cũ: vd bắt buộc, w4vd không', () => {
    setCycle('2026-11-20', []);
    mutate((d) => { d.loaded = true; d.weeks = []; d.allRows = [row({})]; });
    expect(['vd', 'w4vd', 'rui'].map((id) => isRequired(fieldById(id)!, getState()))).toEqual([true, false, true]);
    expect(fixCells(getState(), '').filter((x) => /vd$/.test(x.f)).map((x) => x.f)).toEqual(['vd']);
  });

  it('defaultCycleFor theo đúng luật tuần của backend (cycles.py), kể cả ngày 31 và cuối tháng 2', () => {
    const at = (y: number, m: number, d: number): string => defaultCycleFor(new Date(y, m - 1, d));
    expect([at(2026, 11, 6), at(2026, 11, 7), at(2026, 11, 23), at(2026, 11, 29), at(2026, 12, 15), at(2026, 12, 22)])
      .toEqual(['2026_11_w1', '2026_11_w2', '2026_11_w4', '2026_11_w4', '2026_12_w3', '2026_12_w3']);
    expect([at(2026, 10, 31), at(2026, 12, 31), at(2026, 2, 28), at(2026, 1, 31), at(2026, 12, 1), at(2026, 4, 30)])
      .toEqual(['2026_11_w1', '2027_01_w1', '2026_02_w4', '2026_02_w1', '2026_12_w1', '2026_04_w4']);
  });

  it('resetStore lấy kỳ mặc định theo ngày hiện tại', () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date(2026, 11, 2, 9));
      resetStore();
      expect([getState().cycleId, getState().po.wkOpen]).toEqual(['2026_12_w1', { w1: true }]);
      vi.setSystemTime(new Date(2026, 10, 26, 9));
      resetStore();
      expect([getState().cycleId, getState().po.wkOpen]).toEqual(['2026_11_w4', { w4: true }]);
    } finally { vi.useRealTimers(); }
  });
});
