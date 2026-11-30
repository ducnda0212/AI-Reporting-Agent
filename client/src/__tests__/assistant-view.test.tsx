import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import { App } from '@/App';
import { AssistantView } from '@/views/Assistant/AssistantView';
import { Rail } from '@/components/layout/Rail';
import { getState, mutate, resetStore } from '@/store';
import { setView } from '@/store/actions/flow';
import { loadFixture } from './fixtures';

describe('Màn Trợ lý toàn trang', () => {
  beforeEach(() => { resetStore(); loadFixture('x.csv'); });

  it('Ô hỏi luôn có nút micro (.ah-mic), kể cả khi trình duyệt chưa hỗ trợ ghi âm', () => {
    expect(renderToString(<AssistantView />)).toContain('data-act="askMic"');
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn() } }); vi.stubGlobal('AudioContext', class {});
    expect(renderToString(<AssistantView />)).toContain('ah-mic');
    vi.unstubAllGlobals();
  });

  it('Rail có mục Trợ lý và bấm vào thì chuyển sang màn ai', () => {
    expect(renderToString(<Rail />)).toContain('Trợ lý');
    setView('ai');
    expect(getState().view).toBe('ai');
  });

  it('chưa hỏi gì: có lời chào, ô nhập lớn, gợi ý và cột lịch sử', () => {
    mutate((d) => { d.view = 'ai'; d.askLog = []; });
    const h = renderToString(<AssistantView />);
    expect(h).toContain('ah-main');
    expect(h).toContain('id="askIn"');
    expect(h).toContain('ah-lps');
    expect(h).toContain('Lịch sử');
    expect(h).toContain('Chưa có cuộc trò chuyện nào');
  });

  it('màn chào phương án C: nền bồng bềnh, Launchpad hai hàng, Insight tuần luôn hiện, không còn nháp AI chờ duyệt', () => {
    mutate((d) => { d.view = 'ai'; d.askLog = []; });
    const h = renderToString(<AssistantView />);
    expect(h).toContain('asv ah ah-home');
    expect(h).toContain('ah-blob');
    expect(h).toContain('Hỏi nhanh về số liệu');
    expect(h).toContain('Nhờ Agent soạn thay đổi');
    for (const t of ['Tóm tắt tuần', 'Rủi ro lớn', 'Vấn đề lan rộng', 'Dự án mới']) expect(h).toContain(t);   // 4 câu hỏi nhanh mới
    expect(h).toContain('3 vấn đề nào ảnh hưởng đến nhiều dự án nhất?');
    expect(h).toContain('asv-ins');
    expect(h).toContain('ah-wk');
    expect(h).toContain('Số liệu tính từ bảng');
    expect(h).not.toContain('nháp AI chờ duyệt');
    expect(h).not.toContain('asv-hero');
  });

  it('đã có hội thoại: hiện câu hỏi, câu trả lời và vẫn có ô nhập', () => {
    mutate((d) => { d.view = 'ai'; d.askLog = [{ q: 'Tóm tắt tuần này', a: { html: '<b>Có 7 dự án</b>', act: [] } }]; });
    const h = renderToString(<AssistantView />);
    expect(h).toContain('Tóm tắt tuần này');
    expect(h).toContain('Có 7 dự án');
    expect(h).toContain('id="askIn"');
    expect(h).not.toContain('ah-main');
    expect(h).not.toContain('ah-home');
    expect(h).toContain('asv ah');   // cùng nền kính mờ với màn chào
    expect(h).toContain('ah-bar');
    expect(h).toContain('Trả lời từ bảng');
  });

  it('App render màn ai và không mở thêm khung AI bên phải', () => {
    mutate((d) => { d.view = 'ai'; d.panel = 'ai'; d.tour = null; });
    const h = renderToString(<App />);
    expect(h).toContain('asv-col');
    expect(h).not.toContain('phub');
  });
});
