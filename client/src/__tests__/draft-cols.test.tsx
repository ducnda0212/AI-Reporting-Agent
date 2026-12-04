import { beforeEach, describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { getState, resetStore, rowsOf } from '@/store';
import { aiDraftCols, dfAll, dfOne } from '@/store/actions/ai';
import { asksEmptyCols, detectDraftFields, emptyColsHtml, isDraftAsk, wantsAllAi, wantsDraftNow } from '@/lib/draftCols';
import { aiFieldsOf } from '@/lib/cell';
import { DraftStage } from '@/components/panels/DraftStage';
import type { AiFieldId } from '@/types';
import { loadFixture } from './fixtures';

describe('Hiểu câu nhờ soạn theo cột', () => {
  it('nêu cột nào soạn cột đó; câu chung "các ô còn trống" là cả 3 cột AI; chưa rõ thì không đoán', () => {
    expect(detectDraftFields('soạn các mức độ rủi ro')).toEqual(['rui']);
    expect(detectDraftFields('điền progress report còn thiếu')).toEqual([aiFieldsOf()[1]]);
    expect(detectDraftFields('viết vấn đề rủi ro cho I.A.4.1')).toEqual([aiFieldsOf()[2]]);
    expect(detectDraftFields('điền next step còn trống')).toEqual(['nextstep']);
    expect(detectDraftFields('soạn domain và cải tiến')).toEqual(['caitien', 'domain']);
    expect(detectDraftFields('Soạn nháp cột Ước tính chi tiết giá trị mang lại còn trống')).toEqual(['uoctinh']);
    expect(detectDraftFields('soạn nháp đi')).toEqual([]);
    expect(wantsAllAi('Soạn nháp các ô còn trống')).toBe(true);
    expect(isDraftAsk('soạn các mức độ rủi ro')).toBe(true);
    expect(isDraftAsk('Soạn nhận xét PMO ngắn')).toBe(false);
    expect(isDraftAsk('Điền Note "Chờ họp" cho tất cả dự án')).toBe(false);   // lệnh sửa có giá trị cụ thể
  });
  it('câu nhờ soạn đã rõ việc đi thẳng vào bước soạn, không chờ V-LLM trả lời bằng chữ', () => {
    expect(wantsDraftNow('Soạn nháp cột Mức độ rủi ro còn trống')).toBe(true);
    expect(wantsDraftNow('Soạn nháp cột Note còn trống')).toBe(true);
    expect(wantsDraftNow('Nhờ AI soạn nháp đi')).toBe(true);
    expect(wantsDraftNow('soạn giúp mình đoạn tóm tắt gửi sếp')).toBe(false);   // không nêu cột / ô: để V-LLM hiểu
    expect(wantsDraftNow('Dự án nào còn ô trống?')).toBe(false);
  });
});

describe('Nhờ AI soạn: bản xem trước trong chat, duyệt từng ô', () => {
  beforeEach(() => { resetStore(); loadFixture(undefined, { drafts: false }); });   // chưa có nháp AI: các ô AI đều trống
  const last = () => { const s = getState(), L = s.askLog[s.askLog.length - 1]; return { L, S: L.stage ? s.stages[L.stage] : undefined }; };

  it('soạn mức độ rủi ro: chỉ cột đó, bảng chưa đổi; duyệt / bỏ từng ô, rồi duyệt hết', async () => {
    const empty = rowsOf(getState()).filter((r) => !r.ai.rui).length;
    expect(empty).toBeGreaterThan(2);
    await aiDraftCols('soạn các mức độ rủi ro');
    const { L, S } = last(), id = L.stage!;
    expect(S?.draft?.mode).toBe('list');
    expect(S!.items).toHaveLength(empty);
    expect(S!.items.every((x) => x.f === 'rui' && x.kind === 'draft')).toBe(true);
    expect(rowsOf(getState()).filter((r) => !r.ai.rui)).toHaveLength(empty);   // chưa duyệt thì chưa ghi
    expect(L.a.html).toContain('Mức độ rủi ro');
    const [a, b] = S!.items;
    dfOne(id, 0, true);
    expect(getState().allRows[a.i].ai.rui).toMatchObject({ text: a.to, ok: true });
    dfOne(id, 1, false);
    expect(getState().allRows[b.i].ai.rui).toBeUndefined();
    dfAll(id, true);
    const S2 = getState().stages[id];
    expect(S2.st).toBe('applied');
    expect(S2.n).toBe(empty - 1);
  });

  it('Kế hoạch tuần sau (chữ dài): thẻ lần lượt, sửa chữ rồi duyệt thì ghi đúng chữ đã sửa', async () => {
    const KH = aiFieldsOf(getState())[1] as AiFieldId;
    await aiDraftCols('điền progress report còn thiếu');
    const { L, S } = last();
    expect(S?.draft?.mode).toBe('card');
    expect(S!.items.every((x) => x.f === KH)).toBe(true);
    dfOne(L.stage!, 0, true, 'Chốt PRD trong tuần');
    expect(getState().allRows[S!.items[0].i].ai[KH]).toMatchObject({ text: 'Chốt PRD trong tuần', ok: true });
    expect(getState().stages[L.stage!].draft?.cur).toBe(1);
    const html = renderToString(<DraftStage id={L.stage!} S={getState().stages[L.stage!]} s={getState()} />);
    expect(html).toContain('dfs-ta');
    expect(html.replace(/<!-- -->/g, '')).toMatch(/Dự án 2\/\d+/);   // renderToString chèn <!-- --> giữa các mẩu chữ
  });

  it('chưa rõ cột: hỏi lại bằng danh sách cột kèm số ô trống, không tạo nháp', async () => {
    await aiDraftCols('soạn nháp đi');
    const { L, S } = last();
    expect(S).toBeUndefined();
    expect(L.a.html).toContain('class="dfc"');
    expect(L.a.html).toMatch(/Mức độ rủi ro<\/b><em>\d+ ô trống/);
    expect(L.a.html).toContain('data-q="Soạn nháp cột Mức độ rủi ro còn trống"');
  });

  it('cột ngoài 3 cột AI cần V-LLM: không có backend thì nói rõ, không tạo nháp', async () => {
    await aiDraftCols('điền note còn trống');
    const { L, S } = last();
    expect(S).toBeUndefined();
    expect(L.a.html).toContain('cần V-LLM');
  });

  it('danh sách: có nút duyệt / bỏ từng dòng và "Duyệt N nháp đã chọn"', async () => {
    await aiDraftCols('soạn các mức độ rủi ro');
    const { L } = last();
    const html = renderToString(<DraftStage id={L.stage!} S={getState().stages[L.stage!]} s={getState()} />);
    expect(html).toContain('class="dfs-ok"');
    expect(html).toContain('class="dfs-no"');
    expect(html).toMatch(/Duyệt \d+ nháp đã chọn/);
  });
});

describe('Hỏi cột nào còn trống', () => {
  beforeEach(() => { resetStore(); loadFixture(undefined, { drafts: false }); });
  it('nhận đúng câu hỏi về cột trống, không nhầm với lệnh soạn hay ẩn cột', () => {
    expect(asksEmptyCols('cho tôi biết các cột nào còn trống')).toBe(true);
    expect(asksEmptyCols('cho tôi biết các cột nào còn thiếu')).toBe(true);
    expect(asksEmptyCols('cột Note còn trống bao nhiêu dự án?')).toBe(true);
    expect(asksEmptyCols('Soạn nháp cột Note còn trống')).toBe(false);
    expect(asksEmptyCols('Ẩn các cột trống')).toBe(false);
    expect(asksEmptyCols('Dự án nào còn ô trống?')).toBe(false);
  });
  it('liệt kê cột còn trống theo nhóm, kèm số dự án; nêu tên cột thì chỉ trả lời cột đó', () => {
    const s = getState(), rows = rowsOf(s);
    const all = emptyColsHtml(rows, s, 'Tuần 04/11', 'các cột nào còn trống');
    expect(all).toContain('cột còn ô trống');
    expect(all).toContain('Mức độ rủi ro');          // chưa có nháp AI: cột này trống ở mọi dự án
    expect(all).toContain('data-act="askIdea"');      // cột soạn được có nút soạn nháp
    expect(all).not.toContain('Mình chưa');
    const one = emptyColsHtml(rows, s, 'Tuần 04/11', 'cột Mức độ rủi ro còn trống không');
    expect(one).toContain('Mức độ rủi ro');
    expect(one).not.toContain('Bảng tuần');
  });
});
