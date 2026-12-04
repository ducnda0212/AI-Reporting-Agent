import { describe, expect, it } from 'vitest';
import { backToFiles, clearFiles, startConvert, useConvertUi } from '@/store/convertUi';
import { describeMapping } from '@/views/Import/ConvertReview';
import type { ConvAnalysis } from '@/lib/convert';

const res = { fingerprint: 'f', source_columns: [], source_rows: 0, template_columns: [], summary: { ok: 0, wn: 0, bd: 0, total: 0 }, proposals: [] } as ConvAnalysis;

describe('quay lại bước 1 của luồng mẫu khác', () => {
  it('giữ hai file và sheet đã chọn', () => {
    const src = new File(['a'], 'a.xlsx'), tpl = new File(['b'], 'b.xlsx');
    startConvert(res, src, tpl, null, { src: 2, tpl: 0 });
    backToFiles();
    const s = useConvertUi.getState();
    expect(s.review).toBeNull();
    expect(s.files).toEqual({ src, tpl, sheets: { src: 2, tpl: 0 } });
    startConvert(res, src, tpl, null, { src: 2, tpl: 0 });
    expect(useConvertUi.getState().files).toBeNull();
    clearFiles();
  });
});

describe('mô tả cột AI đọc hiểu cho nhật ký', () => {
  it('nêu việc và nhãn', () => {
    expect(describeMapping({ source: 'Bình luận', transform: { kind: 'ai', task: 'phan_loai', labels: ['Tài xế', 'Ứng dụng'] } }))
      .toBe('lấy từ “Bình luận”, AI phân loại nội dung theo nhãn Tài xế, Ứng dụng');
  });
});
