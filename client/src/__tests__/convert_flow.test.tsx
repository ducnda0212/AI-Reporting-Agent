import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import { ImportView } from '@/views/Import/ImportView';
import { ConvertPanel } from '@/views/Import/ConvertFlow';
import { ConvertReview, needsAttention, toItems, toMapping, withSaved } from '@/views/Import/ConvertReview';
import { ConvertRun } from '@/views/Import/ConvertRun';
import { Rail } from '@/components/layout/Rail';
import { analyzeConvert, assistConvert, AUTO_SHEETS, convError, type ConvAnalysis, exportConvert, exportTable, listSaved, previewConvert, runConvert, saveConvert, type SavedConvert, sheetsOf } from '@/lib/convert';
import { resetStore } from '@/store';

const RESULT: ConvAnalysis = {
  fingerprint: 'abc', source_columns: ['Hạn'], source_rows: 3, template_columns: ['Hạn hoàn thành'],
  summary: { ok: 1, wn: 1, bd: 1, total: 3 },
  proposals: [
    { target: 'Hạn hoàn thành', level: 'ok', score: 0.95, source: 'Hạn', transform: { kind: 'date' }, reason: 'Tên cùng nghĩa', candidates: [{ source: 'Hạn', score: 0.95, reason: '', transform: { kind: 'date' } }], preview: [{ before: '2026-03-14', after: '14/03/2026', warning: null }] },
    { target: 'Người phụ trách', level: 'wn', score: 0.7, source: 'Assignee', transform: { kind: 'email_to_name' }, reason: '', candidates: [], preview: [{ before: 'an@vin.vn', after: 'an@vin.vn', warning: 'chưa có tên cho an@vin.vn' }] },
    { target: 'Ngân sách', level: 'bd', score: 0.4, source: null, transform: { kind: 'empty' }, reason: '', candidates: [], preview: [] }
  ]
};

describe('Nhập file: hai luồng (H18)', () => {
  beforeEach(() => resetStore());
  afterEach(() => vi.unstubAllGlobals());

  it('mặc định mở luồng Jira, luồng mới thu nhỏ với nút chọn', () => {
    const html = renderToString(<ImportView />);
    expect(html).toContain('Báo cáo PMO từ Jira');
    expect(html).toContain('Chuyển sang mẫu báo cáo khác');
    expect(html).toContain('id="dropzone"');
    expect(html).toContain('Chọn file CSV / Excel');
    expect(html).toContain('Chọn luồng này'); // chỉ khung thu nhỏ có nút này
    expect(html).not.toContain('Để AI nối cột');
    expect(html).toContain('Chưa có lần nhập nào');
  });

  it('luồng mới: hai ô thả file, nút AI khoá tới khi có đủ hai file', () => {
    const html = renderToString(<ConvertPanel onAnalyzed={() => undefined} />);
    expect(html).toContain('File dữ liệu');
    expect(html).toContain('Mẫu báo cáo muốn ra');
    expect(html).toMatch(/<button[^>]*class="btn pri cv-go"[^>]*disabled=""/);
  });

  it('bước rà soát (H5): chỉ liệt kê cột cần xem, có ô chọn nguồn, cách đổi và thanh chạy thử nhanh', () => {
    const html = renderToString(<ConvertReview res={RESULT} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} onBack={() => undefined} />);
    for (const t of ['Còn 2 chỗ cần bạn xác nhận', 'Cần xem (2)', 'Tất cả (3)', 'Người phụ trách', 'Ngân sách', 'Nên xem', 'Chưa có nguồn', 'Chạy thử nhanh', 'Xác nhận 1 cột &quot;Nên xem&quot;', 'Đổi email thành tên', '← Đổi file', 'Trợ lý AI', 'Lần sau nhanh hơn']) expect(html).toContain(t);
    expect(html).not.toContain('<b class="cr-t">Hạn hoàn thành</b>'); // cột chắc chắn bị lọc khỏi "Cần xem"
    expect(html).toMatch(/<button[^>]*class="btn pri cv-go"[^>]*disabled=""/);
  });

  it('needsAttention: cột chắc chắn nhưng phép đổi có cảnh báo vẫn cần xem; xác nhận hoặc sửa thì hết', () => {
    const [ok, wn, bd] = toItems(RESULT);
    const run = { target: 'Hạn hoàn thành', filled: 3, warn_count: 2, warn_examples: ['x'], preview: [] };
    expect(needsAttention(ok)).toBe(false);
    expect(needsAttention(ok, run)).toBe(true);
    expect(needsAttention(wn)).toBe(true);
    expect(needsAttention(bd)).toBe(true);
    expect(needsAttention({ ...wn, state: 'confirmed' })).toBe(false);
    expect(needsAttention({ ...bd, state: 'edited' })).toBe(false);
    expect(toMapping([wn])).toEqual([{ target: 'Người phụ trách', source: 'Assignee', transform: { kind: 'email_to_name' } }]);
  });

  it('previewConvert gửi file và cấu hình nối cột dạng JSON, trả số liệu chạy thử', async () => {
    const calls: { url: string; body: FormData }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => { calls.push({ url, body: init.body as FormData }); return new Response(JSON.stringify({ rows_in: 3, rows_out: 3, warnings_total: 1, columns: [] }), { status: 200 }); }));
    const r = await previewConvert(new File(['a'], 'a.csv'), [{ target: 'T', source: 'S', transform: { kind: 'copy' } }]);
    expect(r.warnings_total).toBe(1);
    expect(calls[0].url).toContain('/api/v1/convert/preview');
    expect(JSON.parse(calls[0].body.get('mapping') as string)[0].target).toBe('T');
  });

  it('analyzeConvert gửi multipart tới /api/v1/convert/analyze và đọc lỗi tiếng Việt', async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      return calls.length === 1 ? new Response(JSON.stringify(RESULT), { status: 200 }) : new Response(JSON.stringify({ detail: { code: 'E_FILE_INVALID_SCHEMA', message: 'file rỗng' } }), { status: 422 });
    }));
    const a = new File(['a,b\n1,2'], 'a.csv'), b = new File(['A'], 'm.csv');
    const r = await analyzeConvert(a, b);
    expect(r.summary.total).toBe(3);
    expect(calls[0].url).toContain('/api/v1/convert/analyze');
    expect(calls[0].init.body).toBeInstanceOf(FormData);
    expect((calls[0].init.headers as Record<string, string> | undefined)?.['Content-Type']).toBeUndefined();
    await expect(analyzeConvert(a, b)).rejects.toThrow('file rỗng');
  });

  it('convError đọc cả lỗi dạng chuỗi và lỗi không có nội dung', () => {
    expect(convError({ detail: 'sai' }, 400)).toBe('sai');
    expect(convError(null, 500)).toBe('Máy chủ trả lỗi 500');
  });

  it('bước rà soát: có Hoàn tác, trợ lý AI và nút Tiếp mở khóa khi có onNext (bị khóa tới khi chạy thử xong)', () => {
    const html = renderToString(<ConvertReview res={RESULT} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} onNext={() => undefined} onBack={() => undefined} />);
    for (const t of ['↶ Hoàn tác', 'Trợ lý AI', 'AI đọc giá trị từng cột', 'Nhờ AI đề xuất cho cột chưa nối', 'AI chỉ đề xuất']) expect(html).toContain(t);
    expect(html).toMatch(/<button[^>]*class="btn pri cv-go"[^>]*disabled=""/); // chưa có kết quả chạy thử thì chưa cho đi tiếp
  });

  it('withSaved: dùng lại cách chuyển đã lưu cho cột còn khớp, bỏ qua cột có cột nguồn không còn trong file', () => {
    const saved: SavedConvert = { id: 's1', name: 'Jira → tuần', fingerprint: 'abc', source_columns: [], template_columns: [], use_count: 2, created_at: '', last_used_at: null,
      mapping: [{ target: 'Người phụ trách', source: 'Hạn', transform: { kind: 'copy' } }, { target: 'Ngân sách', source: 'Cột đã mất', transform: { kind: 'copy' } }] };
    const out = withSaved(toItems(RESULT), saved, RESULT.source_columns);
    expect(out[1]).toMatchObject({ source: 'Hạn', state: 'confirmed', transform: { kind: 'copy' } });
    expect(out[2].state).toBe('ai'); // cột nguồn đã biến mất: để AI hỏi lại
    expect(out[0].state).toBe('ai');
    const html = renderToString(<ConvertReview res={RESULT} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} saved={saved} onBack={() => undefined} />);
    expect(html).toContain('Đã dùng lại cách chuyển');
    expect(html).toContain('Jira → tuần');
  });

  it('bước 3 (bảng tính): có nút lưu cách chuyển, tải .xlsx và .csv, gợi ý sửa ô', () => {
    const html = renderToString(<ConvertRun res={RESULT} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'Mẫu tuần.xlsx')} sheets={AUTO_SHEETS} mapping={[]} saved={null} onBack={() => undefined} />);
    for (const t of ['Bước 3 · Bảng tính', '← Quay lại rà soát', 'Tải .xlsx', 'Tải .csv', 'Lưu cách chuyển', 'Mẫu tuần', 'Bảng đã chuyển']) expect(html).toContain(t);
  });

  it('thanh trái ở bước rà soát có mục Nhập file đang sáng; mặc định vẫn 4 mục', () => {
    const withImp = renderToString(<Rail onImport={() => undefined} />);
    expect(withImp.match(/class="ri/g)).toHaveLength(5);
    expect(withImp).toMatch(/class="ri on"[^>]*data-v="import"/);
    expect(withImp).toContain('Nhập file');
    expect(renderToString(<Rail />).match(/class="ri/g)).toHaveLength(4);
  });

  it('assist, run, export, kho lưu gọi đúng đường dẫn máy chủ', async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith('/sheets')) return new Response(JSON.stringify({ sheets: [{ index: 0, name: 'Ghi chú', cols: 2, rows: 5, best: false }, { index: 1, name: 'Mẫu', cols: 8, rows: 3, best: true }] }), { status: 200 });
      if (url.endsWith('/export')) return new Response('xlsx', { status: 200, headers: { 'X-Exported-Filename': encodeURIComponent('Báo cáo.xlsx') } });
      if (init.method === 'DELETE') return new Response(null, { status: 204 });
      const body = url.endsWith('/assist') ? { mode: 'vllm', reply: 'ok', changes: [] } : url.endsWith('/run') ? { rows_in: 1, rows_out: 1, warnings_total: 0, columns: [], targets: ['A'], rows: [['x']], truncated: false } : [];
      return new Response(JSON.stringify(body), { status: 200 });
    }));
    const f = new File(['a'], 'a.csv'), m = [{ target: 'A', source: 'B', transform: { kind: 'copy' } }];
    expect((await assistConvert(f, f, m, 'đề xuất', [{ role: 'user', text: 'xin chào' }])).reply).toBe('ok');
    const fd = calls[0].init.body as FormData;
    expect(calls[0].url).toContain('/api/v1/convert/assist');
    expect(fd.get('message')).toBe('đề xuất');
    expect(JSON.parse(fd.get('history') as string)[0].role).toBe('user');
    expect((await runConvert(f, m)).rows[0][0]).toBe('x');
    const ex = await exportConvert(f, m, 'xlsx', 'Báo cáo');
    expect(ex.name).toBe('Báo cáo.xlsx');
    expect((calls[2].init.body as FormData).get('fmt')).toBe('xlsx');
    const sh = await sheetsOf(f);
    expect(sh.sheets.find((x) => x.best)?.name).toBe('Mẫu');
    await exportTable(['A'], [['x']], 'csv', 'n');
    expect(JSON.parse((calls[calls.length - 1].init.body as FormData).get('table') as string)).toEqual({ head: ['A'], rows: [['x']] });
    await listSaved();
    await saveConvert({ name: 'n', fingerprint: 'f', source_columns: [], template_columns: [], mapping: [] });
    const last = calls[calls.length - 1];
    expect(last.init.method).toBe('POST');
    expect(JSON.parse(last.init.body as string).name).toBe('n');
  });

  it('bước rà soát liệt kê cột của file dữ liệu chưa dùng, để thấy đủ cột của cả hai file', () => {
    const res: ConvAnalysis = { ...RESULT, source_columns: ['Hạn', 'Epic Link', 'Sprint'] };
    const html = renderToString(<ConvertReview res={res} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} onBack={() => undefined} />);
    expect(html).toContain('Cột của file dữ liệu chưa dùng (2/3)');
    expect(html).toContain('Epic Link');
    expect(html).toContain('Sprint');
  });

  it('analyzeConvert gửi sheet đã chọn của hai file', async () => {
    const calls: FormData[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_u: string, init: RequestInit) => { calls.push(init.body as FormData); return new Response(JSON.stringify(RESULT), { status: 200 }); }));
    await analyzeConvert(new File(['a'], 'a.xlsx'), new File(['b'], 'm.xlsx'), { src: 2, tpl: 1 });
    expect(calls[0].get('source_sheet')).toBe('2');
    expect(calls[0].get('template_sheet')).toBe('1');
    await previewConvert(new File(['a'], 'a.xlsx'), [], 3);
    expect(calls[1].get('source_sheet')).toBe('3');
  });
});
