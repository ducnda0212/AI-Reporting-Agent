import { beforeEach, describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { agentHtml } from '@/lib/agentRemote';
import type { AgentAnswer, InsightBlock, InsightView } from '@/lib/api';
import { parseViewAsk, pickFor, readViews, resolveView, slotHtml, splitInsight, viewsFor, viewsOf } from '@/lib/insight';
import { InsightPanel } from '@/views/Assistant/InsightPanel';
import { AssistantView } from '@/views/Assistant/AssistantView';
import { getState, mutate, resetStore } from '@/store';
import { askNote } from '@/store/actions/ai';
import { loadFixture } from './fixtures';

const PIE: InsightBlock = { loai: 'phan_bo', tieu_de: 'Tiến độ các dự án', ly_do: 'Tình hình chung: tròn cho thấy tỉ trọng', mac_dinh: 'tron', views: ['tron', 'cot', 'bang'],
  muc: [{ nhan: 'Đúng tiến độ', so: 6, tone: 'ok' }, { nhan: 'Chậm tiến độ', so: 2, tone: 'bad' }], tong: 8 };
const DUE: InsightBlock = { loai: 'han', tieu_de: 'Hạn sắp tới', ly_do: 'Câu hỏi về hạn', mac_dinh: 'dong_thoi_gian', views: ['dong_thoi_gian', 'bang'],
  muc: [{ ma: 'I.A.1.1', ten: 'Nền tảng A/B', han: '20/11/2026', con_ngay: -5 }, { ma: 'II.A.1.1', ten: 'OCR', han: '30/11/2026', con_ngay: 5 }], hom_nay: '25/11/2026' };
const GRID: InsightBlock = { loai: 'ma_tran', tieu_de: 'Khối lượng theo người', ly_do: 'ai gánh nhiều', mac_dinh: 'cot', views: ['cot', 'bang'], hang: ['Bùi Thanh Hằng', 'Nguyễn Văn An'], cot: ['Chậm / nguy cơ', 'Còn lại'], o: [[2, 1], [0, 2]] };
const WEEKS: InsightBlock = { loai: 'xu_huong', tieu_de: 'Các tuần', ly_do: 'so tuần', mac_dinh: 'cot', views: ['cot', 'bang'], tuan: [{ tuan: 3, co_bao_cao: 7, co_van_de: 2 }, { tuan: 4, co_bao_cao: 8, co_van_de: 4 }],
  thay_doi: { moi: ['I.A.1.1'], het: [], con: ['II.A.1.1'], chua_bao_cao: [] }, tuan_a: 3, tuan_b: 4 };
const ISSUE: InsightBlock = { loai: 'van_de', tieu_de: 'Dự án có vấn đề', ly_do: 'nhiều dự án', mac_dinh: 'the', views: ['the', 'bang'],
  muc: [{ ma: 'I.A.1.1', ten: 'Nền tảng', muc_do: 'nghiêm trọng', nguyen_nhan: 'chờ GPU', tom_tat: 'trễ 2 tuần', tien_do: 'Chậm tiến độ' }, { ma: 'II.A.1.1', ten: 'OCR', muc_do: 'nhỏ', nguyen_nhan: 'thiếu người', tom_tat: 'x', tien_do: '' }],
  nhom: [{ ten: 'Chờ hạ tầng', ma: ['I.A.1.1', 'II.A.1.1'], so_du_an: 2, so_nghiem_trong: 1 }], dem: { tong_xet: 8, co_van_de: 2, nghiem_trong: 1, nho: 1 } };
const UU: InsightBlock = { loai: 'uu_tien', tieu_de: 'Ưu tiên', ly_do: 'theo bộ tiêu chí', mac_dinh: 'the', views: ['the'],
  muc: [{ ma: 'I.A.1.1', priority: 'P4', loai: 'C7 nguy cơ trễ', canh_bao: 'green', hanh_dong: 'Theo dõi sát tuần tới', do_chac_chan: 'high', impact: 4, urgency: 4 }],
  luoi: [['P2', 'P1', 'P1', 'P1'], ['P3', 'P2', 'P1', 'P1'], ['P4', 'P3', 'P2', 'P1'], ['P4', 'P4', 'P3', 'P2']] };
const JOURNEY: InsightBlock = { loai: 'dien_bien', tieu_de: 'Diễn biến', ly_do: 'xem từng tuần', mac_dinh: 'the', views: ['the'], ma: 'I.A.1.1',
  tuan: [{ tuan: 3, da_lam: 'Xong khâu A', ke_hoach: 'Làm khâu B', van_de: '' }, { tuan: 4, da_lam: 'Xong khâu B', ke_hoach: '', van_de: 'Chờ GPU' }] };
const noop = (): void => undefined;
const RUI: Record<string, string> = { 'I.A.1.1': 'Cao', 'II.A.1.1': 'Thấp', 'III.A.1.1': 'Cao' };
const panel = (b: InsightBlock[], picked: Record<number, InsightView[]> = {}): string => renderToString(<InsightPanel blocks={b} picked={picked} onPick={noop} known={(c) => c === 'I.A.1.1'} onCode={noop} nameOf={(c) => (c === 'I.A.1.1' ? 'Nền tảng A/B' : '')} meta={(c) => (RUI[c] ? { tt: '', rui: RUI[c] } : null)} />);
const TIER: InsightBlock = { ...PIE, muc: [{ nhan: 'Đúng tiến độ', so: 2, tone: 'ok', ma: ['II.A.1.1', 'X.9'] }, { nhan: 'Chậm tiến độ', so: 3, tone: 'bad', ma: ['I.A.1.1', 'III.A.1.1'] }], tong: 5 };
const ans = (o: Partial<AgentAnswer>): AgentAnswer => ({ intent: 'chat', answer: 'Có 6 dự án đúng tiến độ.', codes: [], by: 'v-llm', grounded: true, warnings: [], mode: 'vllm', model: 'v-llm', ...o });

describe('lib/insight: khối nằm trong câu trả lời', () => {
  it('gắn vào rồi tách ra đúng nguyên vẹn, kể cả dấu nháy và ký tự HTML; phần chat không còn thẻ ẩn', () => {
    const tricky = { ...PIE, tieu_de: 'Tiến độ "A" <b>&</b>' };
    const html = '<div class="am">Câu trả lời</div>' + slotHtml([tricky, DUE]);
    const out = splitInsight(html);
    expect(out.blocks).toEqual([tricky, DUE]);
    expect(out.html).toBe('<div class="am">Câu trả lời</div>');
    expect(slotHtml(undefined)).toBe('');
    expect(slotHtml([])).toBe('');
  });
  it('câu trả lời cũ / thẻ hỏng / khối sai dạng thì không có panel nhưng không lỗi', () => {
    expect(splitInsight('<div>cũ</div>')).toEqual({ html: '<div>cũ</div>', blocks: [] });
    expect(splitInsight('<div class="ins-slot" hidden data-b="{hỏng"></div>x').blocks).toEqual([]);
    expect(splitInsight(slotHtml([{ loai: 'la_hoac' } as unknown as InsightBlock, PIE])).blocks).toEqual([PIE]);
  });
  it('agentHtml chỉ gắn thẻ khi được yêu cầu (khung chat hẹp không đổi) và thẻ không lọt vào chữ xem trước', () => {
    const res = ans({ facts: { kieu: 'chat', hinh: [PIE] } });
    expect(agentHtml(res, [])).not.toContain('ins-slot');
    const h = agentHtml(res, [], true);
    expect(h).toContain('ins-slot');
    expect(splitInsight(h).blocks).toEqual([PIE]);
    expect(splitInsight(h).html).toBe(agentHtml(res, []));
    expect(agentHtml(ans({ facts: { kieu: 'chat' } }), [], true)).not.toContain('ins-slot');
  });
  it('nhận câu chỉ để đổi cách vẽ (một hay nhiều dạng, theo thứ tự nhắc), bỏ qua câu hỏi thật', () => {
    const yes: [string, string[]][] = [['đổi sang dạng cột', ['cot']], ['Xem dạng bảng', ['bang']], ['biểu đồ tròn đi', ['tron']], ['chuyển sang dạng thẻ nhé', ['the']], ['xem dòng thời gian', ['dong_thoi_gian']], ['đổi sang ma trận', ['ma_tran']], ['doi sang dang cot', ['cot']],
      ['hiển thị dạng matrix và cột biểu đồ', ['ma_tran', 'cot']], ['cho tôi xem cột và bảng', ['cot', 'bang']], ['hiện timeline với thẻ', ['dong_thoi_gian', 'the']]];
    yes.forEach(([q, v]) => expect(parseViewAsk(q), q).toEqual(v));
    ['cho tôi xem tiến độ dạng cột', 'Có bao nhiêu dự án chậm', 'bảng', 'Tóm tắt tuần này', '', 'hiển thị hạn chót dạng timeline'].forEach((q) => expect(parseViewAsk(q), q).toBeNull());
  });
  it('readViews lấy mọi dạng được nhắc kể cả khi câu còn hỏi nội dung khác', () => {
    expect(readViews('cho tôi xem hạn chót dạng timeline và bảng')).toEqual(['dong_thoi_gian', 'bang']);
    expect(readViews('có bao nhiêu dự án chậm')).toEqual([]);
  });
  it('mỗi khối vẽ được thêm cột / ma trận / bảng từ cùng số liệu; dạng không vẽ được thì giữ mặc định', () => {
    expect(viewsOf(PIE)).toEqual(['tron', 'cot', 'bang']);
    expect(viewsOf(TIER)).toEqual(['tron', 'cot', 'ma_tran', 'bang']);
    expect(viewsOf(DUE)).toEqual(['dong_thoi_gian', 'cot', 'ma_tran', 'bang']);
    expect(viewsOf(UU)).toEqual(['the', 'cot', 'bang']);
    expect(resolveView(UU, 'ma_tran')).toBe('the');
    expect(resolveView(PIE, 'ma_tran')).toBeNull();
    expect(viewsFor(PIE, undefined)).toEqual(['tron']);
    expect(viewsFor(PIE, ['cot', 'bang'])).toEqual(['cot', 'bang']);
    expect(viewsFor(DUE, ['tron'])).toEqual(['dong_thoi_gian']);
  });
  it('pickFor áp các dạng cho từng khối và báo dạng không khối nào vẽ được', () => {
    const r = pickFor([TIER, DUE], ['ma_tran', 'cot', 'tron']);
    expect(r.picks).toEqual({ 0: ['ma_tran', 'cot', 'tron'], 1: ['ma_tran', 'cot'] });
    expect(r.bad).toEqual([]);
    const q = pickFor([DUE], ['tron', 'the']);
    expect(q.picks).toEqual({});
    expect(q.bad).toEqual(['tron', 'the']);
  });
});

describe('InsightPanel: nhiều kiểu vẽ', () => {
  it('biểu đồ tròn có tổng, chú giải và tỉ lệ; đổi sang cột và bảng cùng số liệu', () => {
    const h = panel([PIE]);
    expect(h).toContain('ix-dn-wrap');
    expect(h).toContain('conic-gradient');
    expect(h).toContain('Đúng tiến độ');
    expect(h).toContain('75% tổng số dự án');
    expect(h).toContain('6/8');
    expect(h).not.toContain('ix-ai');
    expect(h).not.toContain('Donut.');
    expect(panel([PIE], { 0: ['cot'] })).toContain('ix-bars');
    const t = panel([PIE], { 0: ['bang'] });
    expect(t).toContain('ix-tb');
    expect(t).toContain('Tỉ lệ');
    expect(t).toContain('Tổng');
    expect(t).toContain('ix-nb');
  });
  it('dòng thời gian: mốc quá hạn và sắp đến hạn có nhãn ngày; mã có trong bảng là nút, mã lạ thì không', () => {
    const h = panel([DUE]);
    expect(h).toContain('Quá hạn 5 ngày');
    expect(h).toContain('Còn 5 ngày');
    expect(h).toContain('Hôm nay (25/11)');
    expect(h).toContain('đến hạn trong 14 ngày');
    expect(h).toContain('đã quá hạn');
    expect(h).toMatch(/<button[^>]*class="ix-cd"[^>]*>I\.A\.1\.1<\/button>/);
    expect(h).toMatch(/<span class="ix-cd off">II\.A\.1\.1<\/span>/);
  });
  it('khối lượng theo người: thẻ số + cột xếp chồng + bảng', () => {
    const g = panel([GRID]);
    expect(g).toContain('ix-stk');
    expect(g).toContain('giữ nhiều dự án nhất (3)');
    expect(g).toContain('dự án có rủi ro, ở 1 người');
    expect(g).toContain('Trong đó có rủi ro');
    const t = panel([GRID], { 0: ['bang'] });
    expect(t).toContain('ix-tb');
    expect(t).toContain('Dự án phụ trách');
    expect(t).toContain('Trong đó có rủi ro');
  });
  it('xu hướng tuần: thẻ chênh lệch, cột theo tuần và nhóm thay đổi', () => {
    const w = panel([WEEKS]);
    expect(w).toContain('Tuần 4');
    expect(w).toContain('dự án có báo cáo (7 → 8)');
    expect(w).toContain('dự án ghi vấn đề (2 → 4)');
    expect(w).toContain('ix-wkb');
    expect(w).toContain('Mới phát sinh vấn đề');
    expect(panel([WEEKS], { 0: ['bang'] })).not.toContain('ix-wkb');
  });
  it('xu hướng tuần có dự án mới xuất hiện: thẻ +N, cột xanh từng tuần, nhóm mã dự án mới; dữ liệu cũ không có thì không vẽ', () => {
    const W2 = { ...WEEKS, tuan: [{ tuan: 3, co_bao_cao: 7, co_van_de: 2, moi: 2 }, { tuan: 4, co_bao_cao: 7, co_van_de: 4, moi: 1 }], tuan_b: 4,
      thay_doi: { moi: [], het: [], con: [], chua_bao_cao: ['I.C.1.1'], xuat_hien: ['I.A.1.1'] } } as InsightBlock;
    const w = panel([W2]);
    expect(w).toContain('+1'); expect(w).toContain('dự án mới xuất hiện, 1 dự án không còn báo cáo');
    expect(w).toContain('ix-wkb w3'); expect(w).toContain('Mới xuất hiện ở tuần 4');
    expect(w).toContain('Tuần 4: 7 (tuần 3) + 1 mới xuất hiện − 1 không còn báo cáo = 7 dự án có báo cáo');
    expect(panel([WEEKS])).not.toContain('Mới xuất hiện');
  });
  it('thẻ vấn đề tách nghiêm trọng / nhỏ', () => {
    const v = panel([ISSUE]);
    expect(v).toContain('dự án có vấn đề nghiêm trọng');
    expect(v).toContain('Nghiêm trọng (1)');
    expect(v).toContain('Nhỏ (1)');
    expect(v).toContain('Chờ hạ tầng');
    expect(v).toContain('<span>Nguyên nhân</span><p class="ix-clamp">chờ GPU</p>');   // đoạn có tiêu đề, không nhét vào chip
    expect(v).toContain('ix-gn'); expect(v).not.toContain('2 dự án · Chờ hạ tầng');   // nhóm vấn đề chung là danh sách
  });
  it('ưu tiên: ma trận tác động × cấp bách có ô đánh dấu, thẻ dự án có chip tiêu chí / ưu tiên / cảnh báo', () => {
    const h = panel([UU]);
    expect(h).toContain('Ma trận tác động × độ cấp bách');
    expect(h).toContain('ix-mk');
    expect(h).toContain('mức ưu tiên cao nhất đang có');
    expect(h).toContain('Nền tảng A/B');
    ['Tiêu chí C7', 'Ưu tiên P4', 'Cảnh báo Xanh', 'Theo dõi sát tuần tới'].forEach((x) => expect(h).toContain(x));
  });
  it('diễn biến dự án: dòng thời gian từng tuần với đã làm / kế hoạch / vấn đề', () => {
    const h = panel([JOURNEY]);
    ['Tuần 3', 'Tuần 4', 'Đã làm:', 'Kế hoạch:', 'Vấn đề:', 'Chờ GPU', 'Nền tảng A/B'].forEach((x) => expect(h).toContain(x));
  });
  it('mọi khối đều có nút chọn dạng, ít nhất là Bảng; không còn hộp lý do của AI', () => {
    const one = panel([{ loai: 'the_so', tieu_de: 'Con số', ly_do: 'vì sao', mac_dinh: 'the', views: ['the'], the: [{ nhan: 'Số dự án', gia_tri: 3 }] }]);
    expect(one).toContain('ix-seg');
    ['>Thẻ<', '>Bảng<'].forEach((x) => expect(one).toContain(x));
    expect(one).not.toContain('vì sao');
    const many = panel([TIER]);
    ['Donut', 'Cột', 'Ma trận', 'Bảng'].forEach((x) => expect(many).toContain('>' + x + '<'));
  });
  it('nhiều dạng một lúc xếp dọc theo thứ tự gọi, mỗi dạng có tiêu đề nhỏ', () => {
    const h = panel([TIER], { 0: ['ma_tran', 'cot'] });
    expect(h.indexOf('ix-ht')).toBeGreaterThan(-1);
    expect(h.indexOf('ix-ht')).toBeLessThan(h.indexOf('ix-bars'));
    expect(h).toContain('<h5>Ma trận</h5>');
    expect(h).toContain('<h5>Cột</h5>');
    expect(panel([TIER], { 0: ['cot'] })).not.toContain('<h5>');
  });
  it('ma trận tiến độ × rủi ro đếm đúng theo mức rủi ro của bảng hiện tại', () => {
    const h = panel([TIER], { 0: ['ma_tran'] });
    expect(h).toContain('Tiến độ ↓ · Rủi ro →');
    ['Cao', 'Trung bình', 'Thấp', 'Chưa có'].forEach((x) => expect(h).toContain('>' + x + '<'));
    expect(h).toContain('title="I.A.1.1, III.A.1.1"');
    expect(h).toContain('Mỗi nhóm chỉ tính tối đa 30');
  });
  it('khối hạn / vấn đề / ưu tiên có dạng cột; hạn và tuần có ma trận', () => {
    expect(panel([DUE], { 0: ['cot'] })).toContain('Quá 5 ngày');
    expect(panel([ISSUE], { 0: ['cot'] })).toContain('chờ GPU');
    expect(panel([UU], { 0: ['cot'] })).toContain('Ưu tiên P4');
    const m = panel([DUE], { 0: ['ma_tran'] });
    expect(m).toContain('Đã quá hạn');
    expect(m).toContain('Trong 7 ngày');
    expect(panel([WEEKS], { 0: ['ma_tran'] })).toContain('Có báo cáo');
    expect(panel([GRID], { 0: ['ma_tran'] })).toContain('Chậm / nguy cơ');
  });
  it('bảng dễ đọc: cột Dự án gộp tên + mã, nhãn màu cho hạn và mức, số có thanh tỉ lệ', () => {
    const d = panel([DUE], { 0: ['bang'] });
    expect(d).toContain('ix-pj');
    expect(d).toContain('Nền tảng A/B');
    expect(d).toContain('ix-tag');
    expect(d).toContain('Quá 5 ngày');
    const i = panel([ISSUE], { 0: ['bang'] });
    expect(i).toContain('ix-tag');
    expect(i).toContain('nghiêm trọng');
    const u = panel([UU], { 0: ['bang'] });
    expect(u).toContain('Hành động chuẩn');
    expect(u).toContain('Nền tảng A/B');
  });
});

describe('Màn Trợ lý: lịch sử trái, chat giữa, Insight phải', () => {
  beforeEach(() => { resetStore(); loadFixture('x.csv'); });
  it('lịch sử nằm trước chat (cột trái)', () => {
    mutate((d) => { d.view = 'ai'; d.askLog = []; });
    const h = renderToString(<AssistantView />);
    expect(h.indexOf('asv-side')).toBeGreaterThan(-1);
    expect(h.indexOf('asv-side')).toBeLessThan(h.indexOf('asv-col'));
    expect(h).toContain('asv-ins');   // panel luôn hiện: chưa hỏi gì thì là Insight tuần tính từ bảng
    expect(h).toContain('ah-wk');
    expect(h).not.toContain('Insight sẽ hiện ở đây');
  });
  it('câu trả lời có khối: chat chỉ còn chữ + nút insight, thẻ ẩn không lọt ra; mở màn Trợ lý thì panel hiện sẵn insight của câu mới nhất', () => {
    const html = agentHtml(ans({ facts: { kieu: 'chat', hinh: [PIE, DUE] } }), [], true);
    mutate((d) => { d.view = 'ai'; d.askLog = [{ q: 'tình hình chung', a: { html, act: [] } }]; });
    const h = renderToString(<AssistantView />);
    expect(h).toContain('6 dự án</b> đúng tiến độ.');
    expect(h).toContain('ins-open');
    expect(h).toContain('Đang xem 2 insight');
    expect(h).not.toContain('ins-slot');
    expect(h).toContain('asv-ins');   // panel luôn hiện; có câu trả lời kèm số liệu thì vẽ luôn câu mới nhất
    expect(h).toContain('ix-dn');
    expect(h).not.toContain('Insight sẽ hiện ở đây');
    expect(h).not.toContain('Thử yêu cầu');
    expect(h).not.toContain('Đóng insight');
  });
  it('câu trả lời không có khối thì không có nút insight', () => {
    mutate((d) => { d.view = 'ai'; d.askLog = [{ q: 'chào', a: { html: agentHtml(ans({ facts: { kieu: 'chat' } }), [], true), act: [] } }]; });
    expect(renderToString(<AssistantView />)).not.toContain('ins-open');
  });
  it('askNote ghi một lượt hỏi - đáp có sẵn vào lịch sử và không ghi khi đang trả lời', () => {
    mutate((d) => { d.askLog = []; });
    askNote('đổi sang dạng cột', 'Đã đổi sang dạng <b>cột</b>.');
    expect(getState().askLog).toHaveLength(1);
    expect(getState().askLog[0].a.html).toContain('dạng <b>cột</b>');
    expect(getState().chats.length).toBeGreaterThan(0);
    mutate((d) => { d.askLog.push({ q: 'x', a: { html: '', act: [] }, busy: true }); });
    askNote('y', 'z');
    expect(getState().askLog).toHaveLength(2);
  });
});
