/* Trợ lý AI trên mẫu riêng: mở được, vẽ được, hỏi qua /api/agent/table, đề xuất chỉ ghi khi bấm Áp dụng. */
import { createElement } from 'react';
import { renderToString } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setTemplateFields } from '@/data/constants';
import { openInGrid } from '@/lib/convertToGrid';
import { AiAssistantPanel } from '@/components/panels/AiAssistantPanel';
import { AssistantView } from '@/views/Assistant/AssistantView';
import { getState } from '@/store';
import { askSend, stgApply } from '@/store/actions/ai';
import { setPanel, setView } from '@/store/actions/flow';

afterEach(() => { vi.unstubAllGlobals(); setTemplateFields(null); });

describe('trợ lý trên mẫu riêng', () => {
  it('mở khung và màn Trợ lý, hỏi, áp dụng đề xuất', async () => {
    const calls: { url: string; body: string }[] = [];
    vi.stubGlobal('fetch', async (url: string, init?: { body?: string }) => {
      calls.push({ url, body: init?.body ?? '' });
      const body = url.includes('/api/ai/status') ? { mode: 'vllm', problems: [] }
        : url.includes('/api/agent/table') ? { answer: 'Đổi <1> ô.', edits: [{ row: 1, col: 1, from: 'Chờ', to: 'Xong' }], model: 'x' } : { title: '', source: 'rule' };
      return { ok: true, json: async () => body };
    });
    openInGrid(['Khoản mục', 'Tình trạng'], [['Điện', 'Xong'], ['Nước', 'Chờ']], 'chi-phi.xlsx');
    setPanel('ai');
    expect(getState().panel).toBe('ai');
    expect(renderToString(createElement(AiAssistantPanel))).toContain('2<!-- --> dòng');
    setView('ai');
    expect(getState().view).toBe('ai');
    expect(renderToString(createElement(AssistantView))).toContain('bạn muốn hỏi gì về bảng này?');

    askSend('đổi tình trạng của Nước thành Xong');
    await vi.waitFor(() => expect(getState().askLog.at(-1)?.stage).toBeTruthy(), { timeout: 3000 });
    const sent = JSON.parse(calls.find((c) => c.url.includes('/api/agent/table'))!.body);
    expect(sent.columns).toEqual(['Khoản mục', 'Tình trạng']);
    expect(sent.rows).toEqual([['Điện', 'Xong'], ['Nước', 'Chờ']]);
    const m = getState().askLog.at(-1)!;
    expect(m.a.html).toContain('&lt;1&gt;');
    expect(renderToString(createElement(AssistantView))).toContain('Nước');
    expect(getState().allRows[1].ovr).toEqual({});
    stgApply(m.stage!);
    expect(getState().allRows[1].ovr).toEqual({ c1: 'Xong' });
  });
});
