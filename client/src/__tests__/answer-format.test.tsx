import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { agentHtml } from '@/lib/agentRemote';
import type { AgentAnswer } from '@/lib/api';
import { Launchpad } from '@/views/Assistant/HomeBits';

const rows = [{ i: 3, ma: 'I.C.1.3' }, { i: 4, ma: 'I.C.1.4' }];
const ans = (answer: string): AgentAnswer => ({ intent: 'nhan_xet', answer, codes: [], by: 'v-llm-v1-medium', grounded: true, warnings: [], mode: 'vllm', model: 'm' });

describe('Câu trả lời có khung (nhận xét PMO)', () => {
  it('dòng "…:" thành tiêu đề phần, dòng "- MÃ (tên): ý" thành hàng dự án, "Đề xuất:" thành khối gợi ý; dòng đầu vẫn là kết luận', () => {
    const h = agentHtml(ans('Tuần này có 20 dự án, 45% đúng tiến độ.\nDự án chậm (8):\n- I.C.1.3 (Điều phối xe): chậm tiến độ\n- I.C.1.4 (Gán cuốc): chậm tiến độ\nRủi ro cần chú ý:\n- 4 dự án quá hạn\nĐề xuất: rà soát các dự án chậm.'), rows);
    expect(h).toContain('<p class="lead">Tuần này có');
    expect(h).toMatch(/<p class="sec">Dự án chậm \(.*8.*\)<\/p>/);
    expect(h).toContain('<p class="sec">Rủi ro cần chú ý</p>');
    expect(h).toContain('data-act="exGo" data-i="3"');
    expect(h).toContain('class="ins"');
  });
});

describe('Màn chào: xem trước câu sẽ hỏi', () => {
  it('mỗi biểu tượng có bong bóng chứa đúng câu sẽ gửi, gắn bằng aria-describedby', () => {
    const T = (label: string, q: string) => ({ label, q, icon: 'M0 0', a: '#000', b: '#111' });
    const h = renderToString(<Launchpad ask={[T('Tóm tắt tuần', 'Tóm tắt báo cáo tuần này')]} edit={[T('Điền Note', 'Điền Note "Chờ họp khối" cho các dự án đang trống')]} onAsk={() => undefined} />);
    expect(h).toContain('role="tooltip"');
    expect(h).toContain('aria-describedby="ah-tip-0"');
    expect(h).toMatch(/id="ah-tip-0"[^>]*><small>Bấm để hỏi<\/small>Tóm tắt báo cáo tuần này/);
    expect(h).toContain('<small>Bấm để nhờ Agent</small>Điền Note');
  });
});
