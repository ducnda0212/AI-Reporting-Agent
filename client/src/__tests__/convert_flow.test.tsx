import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import { ImportView } from '@/views/Import/ImportView';
import { ConvertPanel } from '@/views/Import/ConvertFlow';
import { ConvertReview, describeMapping, needsAttention, relationOf, toItems, toMapping, withSaved } from '@/views/Import/ConvertReview';
import { ConvertRun } from '@/views/Import/ConvertRun';
import { Rail } from '@/components/layout/Rail';
import { analyzeConvert, analyzeConvertStream, assistConvert, AUTO_SHEETS, convError, type ConvAnalysis, type ConvEvent, exportConvert, exportTable, listRules, listSaved, previewConvert, runConvert, saveConvert, type SavedConvert, sheetsOf } from '@/lib/convert';
import { resetStore } from '@/store';
import { customId, FIELDS, GRP, isCustomTemplate, setTemplateFields } from '@/data/constants';
import { buildCustomRows, fitsStandardGrid } from '@/lib/convertToGrid';
import { cellValue, displayText, fieldById } from '@/lib/cell';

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

  it('bước 2: tab "Cần bạn xem" mở sẵn; cột AI chắc chắn nằm ở tab "AI đã tự nối" ngay đầu thẻ', () => {
    const html = renderToString(<ConvertReview res={RESULT} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} onBack={() => undefined} />);
    for (const t of ['Còn 2 chỗ AI chưa chắc, bạn chọn giúp', 'AI đã tự nối 1/3 cột', 'Cần bạn xem', 'AI đã tự nối', 'Ghi chú về file', 'Cột chưa dùng', 'AI cần bạn xem gì', 'Ví dụ dòng đầu', 'Người phụ trách', 'Ngân sách', 'Nên xem', 'Chưa có nguồn', 'Chạy thử nhanh', 'Đồng ý 1 đề xuất của AI', 'Đổi email thành tên', '← Đổi file', 'Trợ lý AI', 'Tiếp: mở bảng tính']) expect(html).toContain(t);
    expect(html).not.toContain('class="cr-done"'); // không còn mục thu gọn ở dưới
    expect(html).toMatch(/role="tab" aria-selected="true" class="cr-tabb wn on"/);
    expect(html).not.toContain('title="Hạn hoàn thành">Hạn hoàn thành'); // cột chắc chắn chỉ hiện khi mở tab "AI đã tự nối"
    expect(html).toContain('title="Ngân sách">Ngân sách');
    expect(html).toMatch(/<button[^>]*class="btn pri cv-go"[^>]*disabled=""/);
  });

  it('quan hệ 1:1 / 1:n / n:1 và nhiều nguồn được giữ khi đổi sang cấu hình gửi máy chủ', () => {
    const res: ConvAnalysis = { ...RESULT, proposals: [
      { target: 'KPI', level: 'ok', score: 0.9, source: 'Description', transform: { kind: 'rule', rule: 'tach-theo-nhan', args: { nhan: 'KPI' } }, reason: '', candidates: [], preview: [], relation: '1:n', category: 'b' },
      { target: 'Mục tiêu', level: 'ok', score: 0.9, source: 'Description', transform: { kind: 'rule', rule: 'tach-theo-nhan', args: { nhan: 'Mục tiêu' } }, reason: '', candidates: [], preview: [] },
      { target: 'Trạng thái', level: 'wn', score: 0.7, source: 'S_0', sources: ['S_0', 'S_1'], transform: { kind: 'rule', rule: 'lay-cot-co-gia-tri' }, reason: '', candidates: [], preview: [], relation: 'n:1' },
      { target: 'Khối', level: 'wn', score: 0.5, source: null, transform: { kind: 'const', value: 'Khối KD' }, reason: '', candidates: [], preview: [], category: 'd', convention: true }
    ] };
    const items = toItems(res);
    expect(items.map((i) => relationOf(i, items))).toEqual(['1:n', '1:n', 'n:1', '0:1']);
    expect(toMapping(items)[2]).toEqual({ target: 'Trạng thái', source: 'S_0', sources: ['S_0', 'S_1'], transform: { kind: 'rule', rule: 'lay-cot-co-gia-tri' } });
    expect(needsAttention(items[3])).toBe(true); // quy ước (mẫu có sẵn nội dung) luôn để người dùng xác nhận
    const html = renderToString(<ConvertReview res={res} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} onBack={() => undefined} />);
    for (const t of ['n:1 · gộp', 'S_0', 'S_1', 'Giữ nội dung mẫu', 'Theo quy ước mẫu']) expect(html).toContain(t);
  });

  it('listRules gọi kho rule một lần cho cả phiên', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ rules: [{ rule_id: 'tach-theo-nhan', name: 'Tách nội dung theo nhãn', cardinality: '1:n', when: '', params: [{ name: 'nhan', required: true, default: '', desc: '' }], builtin: true }], primitives: {} }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    expect((await listRules())[0].rule_id).toBe('tach-theo-nhan');
    await listRules();
    expect(fetchMock).toHaveBeenCalledTimes(1);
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
    expect(needsAttention({ ...bd, state: 'auto' })).toBe(false); // trợ lý AI đã tự nối, chạy thử sạch
    expect(needsAttention({ ...bd, state: 'auto' }, { ...run, target: 'Ngân sách' })).toBe(true); // ... nhưng ra cảnh báo thì hiện lại
    expect(needsAttention({ ...ok, convention: true })).toBe(true);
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
    for (const t of ['↶ Hoàn tác', 'Trợ lý AI', 'AI tự nối các cột chắc chắn', 'Nhờ AI xử lý lại các chỗ chưa chắc', 'AI tự áp dụng']) expect(html).toContain(t);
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
    expect(html).toContain('dùng lại cách chuyển');
    expect(html).toContain('Jira → tuần');
  });

  it('bước 3 (bảng tính): có nút lưu cách chuyển, tải .xlsx và .csv, gợi ý sửa ô', () => {
    const html = renderToString(<ConvertRun res={RESULT} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'Mẫu tuần.xlsx')} sheets={AUTO_SHEETS} mapping={[]} saved={null} onBack={() => undefined} />);
    for (const t of ['Bước 3 · Bảng tính', '← Quay lại rà soát', 'Tải .xlsx', 'Tải .csv', 'Lưu cách chuyển', 'Mẫu tuần', 'Tên cách chuyển', 'Mở bảng báo cáo']) expect(html).toContain(t);
    expect(html).not.toContain('chỉ dùng cho mẫu của báo cáo PMO từ Jira');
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
    expect(fd.get('journal')).toBe('[]');
    expect(fd.get('focus')).toBe('');
    await assistConvert(f, f, m, 'bỏ chữ này', [], undefined, [{ cot: 'A', trang_thai: 'edited', su_kien: [{ viec: 'Người dùng tự sửa' }] }], { cot: 'A', gia_tri: 'x' });
    const fd2 = calls[1].init.body as FormData;
    expect(JSON.parse(fd2.get('journal') as string)[0].su_kien[0].viec).toBe('Người dùng tự sửa');
    expect(JSON.parse(fd2.get('focus') as string)).toEqual({ cot: 'A', gia_tri: 'x' });
    calls.splice(1, 1);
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
    expect(html).toContain('Cột chưa dùng<b>2</b>'); // tab ngay đầu thẻ
    expect(html).toContain('title="2/3 cột của file dữ liệu chưa dùng"');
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

describe('ConvertProgress', () => {
  it('tableOf lấy dòng tiêu đề và ví dụ đầu tiên của mỗi cột', async () => {
    const { tableOf } = await import('@/views/Import/ConvertProgress');
    const parsed = { kind: 'csv', sheets: [{ name: 's', nCols: 3, nData: 2, rows: [['Báo cáo tuần', '', ''], ['Mã DA', 'Công việc', 'KPI'], ['I.A.3.1', 'Điều phối', ''], ['I.A.4.1', 'Tối ưu', 'CTR']] }] } as never;
    const t = tableOf('m.xlsx', parsed, 0);
    expect(t.heads).toEqual(['Mã DA', 'Công việc', 'KPI']);
    expect(t.examples['Mã DA']).toBe('I.A.3.1');
    expect(t.examples['KPI']).toBe('CTR');
    expect(tableOf('x', 'loading', 0).heads).toEqual([]);
  });
  const src = { name: 'a.csv', heads: ['Summary', 'Issue key'], rows: 26, cols: 96, examples: {} };
  const tpl = { name: 'm.xlsx', heads: ['Mã DA', 'Công việc'], rows: 21, cols: 49, examples: { 'Mã DA': 'I.A.3.1' } };
  const ev: ConvEvent[] = [
    { e: 'step', i: 0, status: 'end', src_rows: 26, src_cols: 96, tpl_rows: 21, tpl_cols: 49 },
    { e: 'step', i: 3, status: 'start', ai: true },
    { e: 'match', target: 'Mã DA', sources: ['Summary'], level: 'ok', score: 0.95, how: 'lấy mã ở đầu ô', kind: 'cut_code', convention: false, reason: '' },
    { e: 'match', target: 'Công việc', sources: ['Summary'], level: 'wn', score: 0.6, how: 'bỏ mã, giữ phần tên', kind: 'drop_code', convention: false, reason: '' }
  ];
  it('hiện bước đang chạy và màn chờ khi chưa có cặp nối nào', async () => {
    const { ConvertProgress } = await import('@/views/Import/ConvertProgress');
    const html = renderToString(<ConvertProgress src={src} tpl={tpl} events={[]} result={null} />);
    for (const w of ['Đọc hai file', 'Tìm hiểu các cột', 'So với mẫu', 'AI nối cột', 'Kiểm tra lại', 'File dữ liệu', 'Mẫu báo cáo', 'AI đang đọc cột', 'AI chắc', 'cần xem', 'đang chờ', 'Đang đọc file…']) expect(html).toContain(w);
    expect(html).not.toContain('Gióng ví dụ'); // các bước ghi chung chung
  });
  it('máy chủ cũ không có luồng: dựng các cặp nối từ kết quả cuối', async () => {
    const { matchesOf } = await import('@/views/Import/ConvertProgress');
    const res = { proposals: [{ target: 'Mã DA', level: 'ok', score: 0.95, source: 'Summary', sources: [], transform: { kind: 'copy' }, convention: false, reason: '' }] } as never;
    expect(matchesOf([], res).map((m) => [m.target, m.sources[0], m.how])).toEqual([['Mã DA', 'Summary', 'lấy nguyên giá trị']]);
    expect(matchesOf(ev, null)).toHaveLength(2);
  });
  it('analyzeConvertStream đọc từng dòng JSON, trả kết quả cuối và báo từng sự kiện', async () => {
    const lines = [...ev, { e: 'done', result: { fingerprint: 'f', proposals: [] } }].map((e) => JSON.stringify(e)).join('\n') + '\n';
    const half = Math.floor(lines.length / 2);
    const body = new ReadableStream({ start(c) { const t = new TextEncoder(); c.enqueue(t.encode(lines.slice(0, half))); c.enqueue(t.encode(lines.slice(half))); c.close(); } });
    vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status: 200 })));
    const got: string[] = [];
    const r = await analyzeConvertStream(new File(['a'], 'a.csv'), new File(['b'], 'm.xlsx'), AUTO_SHEETS, (e) => got.push(e.e));
    expect(r.fingerprint).toBe('f');
    expect(got).toEqual(['step', 'step', 'match', 'match', 'done']);
    vi.unstubAllGlobals();
  });
  it('analyzeConvertStream: lỗi từ máy chủ trong luồng được ném ra, 404 thì dùng analyzeConvert', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ e: 'error', message: 'V-LLM lỗi' }) + '\n', { status: 200 })));
    await expect(analyzeConvertStream(new File(['a'], 'a.csv'), new File(['b'], 'm.xlsx'), AUTO_SHEETS, () => undefined)).rejects.toThrow('V-LLM lỗi');
    const calls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (u: string) => { calls.push(u); return u.endsWith('/stream') ? new Response('', { status: 404 }) : new Response(JSON.stringify({ fingerprint: 'old' }), { status: 200 }); }));
    expect((await analyzeConvertStream(new File(['a'], 'a.csv'), new File(['b'], 'm.xlsx'), AUTO_SHEETS, () => undefined)).fingerprint).toBe('old');
    expect(calls).toHaveLength(2);
    vi.unstubAllGlobals();
  });

  it('nhật ký mô tả cách nối cho AI đọc, phiếu dọc được báo ngay dưới tiêu đề, chọn cột để nói với trợ lý', () => {
    expect(describeMapping({ source: 'PIC', transform: { kind: 'rule', rule: 'tach-theo-ngoac', args: { vi_tri: '2' } } })).toBe('lấy từ “PIC”, rule tach-theo-ngoac (vi_tri=2)');
    expect(describeMapping({ source: 'Mã', transform: { kind: 'pipeline', steps: [{ op: 'replace', find: 'GSM-', repl: '' }, { op: 'trim' }] } })).toBe('lấy từ “Mã”, các bước replace "GSM-" "" → trim');
    expect(describeMapping({ source: null, transform: { kind: 'empty' } })).toBe('để trống');
    const res: ConvAnalysis = { ...RESULT, source_profile: { rows: 1, cols: [], key_candidates: [], warnings: [{ code: 'VERTICAL_FORM', level: 'info', message: 'File là phiếu dọc. Đã xoay thành bảng ngang: 1 phiếu thành 1 dòng, 10 trường thành 10 cột.', columns: [] }] } };
    const html = renderToString(<ConvertReview res={res} src={new File(['a'], 'a.csv')} tpl={new File(['b'], 'm.csv')} onBack={() => undefined} />);
    expect(html).toContain('cr-pivot');
    expect(html).toContain('Đã xoay thành bảng ngang');
    expect(html).toContain('Bấm vào một cột bên trái để chọn');
    expect(html).toContain('Bấm để chọn cột này rồi gõ yêu cầu cho trợ lý AI');
  });

  it('mở Bảng với mẫu bất kỳ: cột của mẫu thay 49 cột chuẩn, dòng đọc đúng giá trị, về lại 49 cột khi cần', () => {
    const head = ['Mã dự án', 'Tên sáng kiến', 'Họ tên PIC', 'Email PIC'];
    expect(fitsStandardGrid(head)).toBe(false);                                   // không phải mẫu 49 cột của PMO
    expect(fitsStandardGrid(['Mã DA', 'Công việc', 'PIC'])).toBe(true);
    const std = FIELDS.length;
    setTemplateFields(head);
    try {
      expect(isCustomTemplate()).toBe(true);
      expect(FIELDS.map((f) => f.name)).toEqual(head);
      expect(FIELDS.map((f) => f.col)).toEqual(['A', 'B', 'C', 'D']);
      expect(FIELDS[0]).toMatchObject({ id: customId(0), grp: 'pin', pinned: true });
      expect(FIELDS.some((f) => f.key)).toBe(false);                               // không cột nào bị khoá, sửa được hết
      expect(GRP.info).toBe('Các cột của mẫu');
      const rows = buildCustomRows(head, [['GSM-1', 'Tự động hóa', 'Bảo', 'bao@x.vn'], ['GSM-2', 'Cảnh báo']]);
      const ctx = { phaseBucket: {}, weeks: [] } as never;
      expect(rows.map((r) => r.ma)).toEqual(['GSM-1', 'GSM-2']);
      expect(cellValue(rows[0], fieldById('c3')!, ctx)).toBe('bao@x.vn');
      expect(displayText(rows[1], fieldById('c3')!, ctx)).toBe('');                // ô thiếu = trống, không lỗi
    } finally { setTemplateFields(null); }
    expect(isCustomTemplate()).toBe(false);
    expect(FIELDS.length).toBe(std);
    expect(FIELDS.some((f) => f.id === 'ma') && GRP.info).toBe('Thông tin dự án');
  });
});
