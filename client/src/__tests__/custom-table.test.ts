/* Mẫu riêng được lưu như phiên Jira: tạo, tự lưu (không hỏng khi rời bảng), mở lại; so sánh bản và Insight theo cột. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setTemplateFields } from '@/data/constants';
import { openInGrid } from '@/lib/convertToGrid';
import { openSavedTable, watchCustomTable } from '@/lib/customTables';
import { diffTables } from '@/lib/tableDiff';
import { tableInsights } from '@/lib/tableInsight';
import { getState } from '@/store';
import { setView } from '@/store/actions/flow';
import { applyEdit } from '@/store/actions/grid';

afterEach(() => { vi.unstubAllGlobals(); setTemplateFields(null); });

describe('mẫu riêng lưu trên máy chủ', () => {
  it('tạo bảng, lưu ô sửa kể cả khi rời bảng ngay, rồi mở lại giữ dấu sửa', async () => {
    const calls: { url: string; method: string; body: { rows?: string[][]; state?: { ovr: unknown } } }[] = [];
    let saved: unknown = null;
    vi.stubGlobal('fetch', async (url: string, init: { method?: string; body?: string }) => {
      const method = init.method ?? 'GET', body = init.body ? JSON.parse(init.body) : {};
      calls.push({ url, method, body });
      if (method === 'PUT') saved = body;
      const out = method === 'POST' ? { id: 'cust_1' } : method === 'GET' ? { id: 'cust_1', file_name: 'cp.xlsx', columns: ['Khoản', 'Tiền'], ...(saved as object) } : {};
      return { ok: true, json: async () => out };
    });
    const stop = watchCustomTable();
    openInGrid(['Khoản', 'Tiền'], [['Điện', '10'], ['Nước', '20']], 'cp.xlsx');
    await vi.waitFor(() => expect(getState().tableId).toBe('cust_1'));
    applyEdit(1, 'c1' as never, '25');
    setView('import');   // rời bảng trước khi hết 800ms chờ lưu
    expect(getState().tableId).toBeNull();
    await vi.waitFor(() => expect(saved).not.toBeNull());
    const put = calls.filter((c) => c.method === 'PUT').at(-1)!;
    expect(put.body.rows).toEqual([['Điện', '10'], ['Nước', '20']]);
    expect(put.body.state!.ovr).toEqual({ 1: { c1: '25' } });
    await openSavedTable('cust_1');
    expect(getState().view).toBe('grid');
    expect(getState().allRows[1].ovr).toEqual({ c1: '25' });
    stop();
  });

  it('so sánh theo cột đầu và tóm tắt theo loại cột', () => {
    expect(diffTables(['Mã', 'TT'], [['a', 'x'], ['b', 'y']], [['b', 'z'], ['c', 'x']])).toEqual({ added: ['c'], removed: ['a'], changed: [{ row: 'b', col: 'TT', from: 'y', to: 'z' }] });
    const out = tableInsights(['Mã', 'TT', 'Tiền', 'Ngày'], [['a', 'Xong', '1.000', '02/12/2026'], ['b', 'Xong', '500', '01/12/2026'], ['c', 'Chờ', '', '']]);
    expect(out.map((x) => x.kind)).toEqual(['group', 'number', 'date']);
    expect(out[1]).toMatchObject({ sum: 1500, empty: 1 });
    expect(out[2]).toMatchObject({ first: '01/12/2026', last: '02/12/2026' });
  });
});
