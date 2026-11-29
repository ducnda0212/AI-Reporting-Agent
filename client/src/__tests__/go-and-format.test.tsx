import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import { getState, mutate, resetStore } from '@/store';
import { loadFixture } from './fixtures';
import { ck } from '@/lib/cell';
import { visibleFields } from '@/lib/grid';
import { exGo } from '@/store/actions/ai';
import { fmtKeys, goHitClear, grpSel, rowSelAll, rowsPicked, selectCell, selectCol, setFmt, toggleGroup, toggleRowSel, toggleWrap } from '@/store/actions/grid';
import { CardBoard } from '@/components/grid/CardBoard';
import { FormatBar } from '@/components/grid/FormatBar';
import { Grid } from '@/components/grid/Grid';

const rowOf = (ma: string) => getState().allRows.find((r) => r.ma === ma)!;
const nCols = () => visibleFields(getState().hidden).length;
const load = () => { resetStore(); loadFixture('x.csv'); mutate((d) => { d.view = 'grid'; }); };

let errs: ReturnType<typeof vi.spyOn>;
beforeEach(() => { errs = vi.spyOn(console, 'error'); });
afterEach(() => { expect(errs).not.toHaveBeenCalled(); errs.mockRestore(); vi.unstubAllGlobals(); resetStore(); });

describe('Định dạng áp cho các dự án đang tick (như chọn cả dòng / cả bảng trong Excel)', () => {
  it('tick tất cả rồi B và xuống dòng: áp cho mọi cột đang hiện của mọi dự án', () => {
    load();
    selectCell(rowOf('I.A.3.1').i, 'viec');
    rowSelAll();
    expect(rowsPicked(getState())).toBe(true);
    const keys = fmtKeys(getState());
    expect(keys.length).toBe(56 * nCols());
    expect(setFmt('b')).toBe(true);
    expect(Object.keys(getState().fmt).length).toBe(keys.length);
    expect(keys.every((k) => getState().fmt[k]?.b)).toBe(true);
    toggleWrap();
    expect(keys.every((k) => getState().wrap[k])).toBe(true);
    const fb = renderToString(<FormatBar />);
    expect(fb).toContain('56 dự án · ' + keys.length + ' ô');
    expect(fb).toContain('áp cho mọi cột đang hiện của các dự án này');
    expect(fb).toMatch(/class="tbtn on"[^>]*data-p="b"/);
    setFmt('b');
    expect(getState().fmt).toEqual({});
    expect(getState().log[0].o).toContain('của 56 dự án');
  });

  it('tick riêng một nhóm: chỉ các dự án của nhóm đó được định dạng', () => {
    load();
    const r = rowOf('I.A.3.1'), inG = getState().allRows.filter((x) => x.g === r.g);
    grpSel(r.g);
    setFmt('fill', '#FEF3C7');
    expect(Object.keys(getState().fmt).length).toBe(inG.length * nCols());
    expect(getState().fmt[ck(r.i, 'viec')]?.fill).toBe('#FEF3C7');
    const out = getState().allRows.find((x) => x.g !== r.g)!;
    expect(getState().fmt[ck(out.i, 'viec')]).toBeUndefined();
  });

  it('chưa chọn ô nào mà đã tick dòng: thanh định dạng dùng được; bấm ô khác thì định dạng về một ô', () => {
    load();
    expect(renderToString(<FormatBar />)).toMatch(/data-p="b"[^>]*disabled/);
    const a = rowOf('I.A.3.1'), b = rowOf('I.A.4.1');
    toggleRowSel(a.i);
    expect(renderToString(<FormatBar />)).not.toMatch(/data-p="b"[^>]*disabled/);
    selectCell(b.i, 'viec');
    expect(rowsPicked(getState())).toBe(false);
    setFmt('i');
    expect(Object.keys(getState().fmt)).toEqual([ck(b.i, 'viec')]);
    expect(Object.keys(getState().rowSel)).toEqual([String(a.i)]);
  });
});

describe('Bấm mã dự án trong câu trả lời: tới giữa màn hình và nổi bật', () => {
  it('mở nhóm đang gập, bỏ bộ lọc đang che, đánh dấu dòng và thẻ', () => {
    load();
    const r = rowOf('I.A.3.1');
    toggleGroup(r.g);
    mutate((d) => { d.search = 'khong-co-du-an-nay'; });
    exGo(r.i);
    const s = getState();
    expect([s.view, s.sel, s.collapsed[r.g], s.search, s.goHit?.i]).toEqual(['grid', { i: r.i, f: 'ma' }, false, '', r.i]);
    expect(s.toast).toContain('Đã bỏ bộ lọc để hiện dự án I.A.3.1');
    expect(renderToString(<Grid />)).toMatch(/<tr class="gohit"/);
    const cards = renderToString(<CardBoard />);
    expect(cards).toMatch(new RegExp('class="pcard gohit" data-ri="' + r.i + '"'));
    expect(cards.split('pcard gohit').length - 1).toBe(1);
  });

  it('bấm lại mã khác hay cùng mã đều nháy lại; dấu cũ hết giờ không tắt dấu mới', () => {
    load();
    const a = rowOf('I.A.3.1'), b = rowOf('I.A.4.1');
    exGo(a.i);
    const h1 = getState().goHit;
    exGo(b.i);
    const h2 = getState().goHit;
    expect(h2!.n).toBeGreaterThan(h1!.n);
    goHitClear(h1);
    expect(getState().goHit?.i).toBe(b.i);
    goHitClear(h2);
    expect(getState().goHit).toBeNull();
    exGo(b.i);
    expect(getState().goHit?.i).toBe(b.i);
  });
});

describe('Nút xuống dòng: đang có ô xuống dòng thì bấm là tắt', () => {
  it('chỉ một phần ô xuống dòng: bấm một lần là tắt hết, bấm lần nữa là bật hết', () => {
    load();
    const a = rowOf('I.A.3.1'), fs = visibleFields(getState().hidden);
    selectCell(a.i, fs[1].id);
    rowSelAll();
    const keys = fmtKeys(getState());
    mutate((d) => { d.wrap[keys[0]] = true; d.wrap[keys[1]] = true; });
    toggleWrap();
    expect(keys.some((k) => getState().wrap[k])).toBe(false);
    toggleWrap();
    expect(keys.every((k) => getState().wrap[k])).toBe(true);
  });
});

describe('Bấm tiêu đề cột: chọn cả cột như Excel', () => {
  it('chọn mọi dòng đang hiện của cột, định dạng áp cho cả cột; Shift mở rộng sang cột kế', () => {
    load();
    selectCol('viec');
    const n = 56;
    expect(fmtKeys(getState()).length).toBe(n);
    expect(fmtKeys(getState()).every((k) => k.endsWith('|viec'))).toBe(true);
    expect(setFmt('b')).toBe(true);
    expect(Object.keys(getState().fmt).length).toBe(n);
    const f2 = visibleFields(getState().hidden)[3].id;
    selectCol(f2, true);
    expect(fmtKeys(getState()).length).toBe(n * (Math.abs(visibleFields(getState().hidden).findIndex((f) => f.id === f2) - visibleFields(getState().hidden).findIndex((f) => f.id === 'viec')) + 1));
    expect(renderToString(<Grid />)).toContain('class="hd colon"');
  });
  it('bấm ô khác thì bỏ chọn cột', () => {
    load();
    selectCol('viec');
    selectCell(rowOf('I.A.3.1').i, 'viec');
    expect(fmtKeys(getState()).length).toBe(1);
    expect(renderToString(<Grid />)).not.toContain('hd colon');
  });
});
