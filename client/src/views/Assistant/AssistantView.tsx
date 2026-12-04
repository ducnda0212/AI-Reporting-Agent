/* Màn "Trợ lý" toàn trang: lịch sử ở cột trái, lời chào + ô nhập lớn + chat ở giữa, panel Insight kính mờ ở bên phải luôn hiện
   (chưa hỏi gì thì là Insight tuần tính từ bảng; hỏi xong thì vẽ số liệu của câu trả lời; kéo giãn, thu gọn, mở rộng được).
   Màn chào theo phương án C đã chốt: nền gradient bồng bềnh, ô hỏi kính mờ, Launchpad hai hàng biểu tượng.
   Dùng chung dữ liệu chat với khung AI bên phải (state.askLog, state.chats). Agent không ghi thẳng vào bảng:
   lệnh sửa chỉ tạo bản xem trước, bảng chỉ đổi khi bấm "Áp dụng". Chỉ gắn khi state.view === 'ai'. */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ASKQ, isCustomTemplate } from '@/data/constants';
import { tableAsks } from '@/lib/tableAgent';
import { agExamples, exTT } from '@/lib/ai';
import { activeWkOf } from '@/lib/cell';
import { rowsOf, useAppState } from '@/store';
import { askNote, askSend, chatNew, warmAgent } from '@/store/actions/ai';
import { poOpen } from '@/store/actions/popout';
import type { InsightBlock, InsightView } from '@/lib/api';
import { LOAI_LABEL, VIEW_LABEL, fold, parseViewAsk, pickFor, readViews, splitInsight, viewsOf } from '@/lib/insight';
import { wkName } from '@/store/actions/versions';
import { useMic } from '@/hooks/useMic';
import { useAutoGrow } from '@/hooks/useAutoGrow';
import { RawHtml, useChatFlow } from '@/hooks/useChatFlow';
import { AgentRun } from '@/components/panels/AgentRun';
import { History, Stage } from '@/components/panels/AiAssistantPanel';
import { DraftStage } from '@/components/panels/DraftStage';
import { InsightPanel } from './InsightPanel';
import { TableInsight } from '@/views/Custom/TableInsight';
import { WeekInsight } from './WeekInsight';
import { weekStats } from '@/lib/weekInsight';
import { Launchpad, TypedPh, homeData } from './HomeBits';
import '@/styles/ai-answer.css';
import '@/styles/agent-extra.css';
import '@/styles/insight.css';
import '@/styles/assistant-home.css';

const SIDE_MIN = 240, SIDE_MAX = 520, SIDE_RAIL = 52, SIDE_KEY = 'pmo.asv.side';
const readSide = (): { open: boolean; w: number } => {
  const narrow = typeof window !== 'undefined' && window.innerWidth < 1100;
  try { const v = JSON.parse(localStorage.getItem(SIDE_KEY) || 'null'); if (v && typeof v.w === 'number') return { open: narrow ? false : !!v.open, w: Math.min(SIDE_MAX, Math.max(SIDE_MIN, v.w)) }; } catch { /* bộ nhớ trình duyệt bị chặn: dùng mặc định */ }
  return { open: !narrow, w: 300 };
};
const INS_MIN = 320, INS_MAX = 760, INS_DEF = 420, INS_RAIL = 64, INS_KEY = 'pmo.asv.ins';
const readIns = (): { open: boolean; w: number } => {
  try { const v = JSON.parse(localStorage.getItem(INS_KEY) || 'null'); if (v && typeof v.w === 'number') return { open: v.open !== false, w: Math.min(INS_MAX, Math.max(INS_MIN, v.w)) }; } catch { /* bộ nhớ trình duyệt bị chặn: dùng mặc định */ }
  return { open: true, w: INS_DEF };
};
const SIDE_I = <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M15 4v16" /></svg>;
const NEW_I = <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>;

const EXP_I = <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7" /></svg>;
const SHR_I = <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7" /></svg>;
const INS_I = <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" /></svg>;

const BAR_I = <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M4 16V9M10 16V4M16 16v-5" /></svg>;
const SEARCH_I = <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-3.5-3.5" /></svg>;
const MIC_I = <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>;
const UP_I = <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V6M6 11l6-6 6 6" /></svg>;
const SPARK_I = <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" /></svg>;

export function AssistantView(): JSX.Element {
  const s = useAppState((x) => x), [q, setQ] = useState('');
  const [side, setSide] = useState(readSide), [drag, setDrag] = useState(false), secRef = useRef<HTMLElement>(null);
  const saveSide = useCallback((v: { open: boolean; w: number }) => { setSide(v); try { localStorage.setItem(SIDE_KEY, JSON.stringify(v)); } catch { /* không lưu được thì thôi */ } }, []);
  const secW = (): number => secRef.current?.clientWidth || 1200;
  const CHAT_MIN = 360;   // chat luôn còn ít nhất ngần này, dù kéo cột nào
  const maxW = (): number => Math.min(SIDE_MAX, Math.max(SIDE_MIN, secW() - insW - CHAT_MIN));
  const insMax = (): number => Math.min(INS_MAX, Math.max(INS_MIN, secW() - (side.open ? side.w : SIDE_RAIL) - CHAT_MIN));
  const onSep = (e: React.PointerEvent<HTMLDivElement>): void => {   // kéo thanh chia để đổi độ rộng cột lịch sử (bên trái)
    e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); setDrag(true);
    const left = secRef.current?.getBoundingClientRect().left || 0;
    const mv = (ev: PointerEvent): void => setSide((p) => ({ ...p, w: Math.round(Math.min(maxW(), Math.max(SIDE_MIN, ev.clientX - left))) }));
    const up = (): void => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); setDrag(false); setSide((p) => { try { localStorage.setItem(SIDE_KEY, JSON.stringify(p)); } catch { /* bỏ qua */ } return p; }); };
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
  };
  const onSepKey = (e: React.KeyboardEvent): void => {
    const d = e.key === 'ArrowRight' ? 24 : e.key === 'ArrowLeft' ? -24 : 0;
    if (d) { e.preventDefault(); saveSide({ ...side, w: Math.round(Math.min(maxW(), Math.max(SIDE_MIN, side.w + d))) }); }
  };
  const L = s.askLog, busy = !!L[L.length - 1]?.busy;
  const scroll = useRef<HTMLDivElement>(null), ta = useRef<HTMLTextAreaElement>(null);
  useAutoGrow(ta, q, L.length ? 1 : 0);
  const { mic, micMsg, toggleMic } = useMic((t) => { setQ((p) => (p.trim() ? p.trim() + ' ' : '') + t); ta.current?.focus(); });   // nói xong chỉ điền vào ô chat; người dùng kiểm tra rồi Enter, hoặc Ctrl+M nói tiếp (chữ mới nối vào sau)
  useEffect(() => { void warmAgent(); }, []);   // nạp sẵn embeddings cho bảng: câu hỏi đầu tiên không phải chờ
  /* khung chat: ô hỏi cao dần theo nội dung (tối đa ~8 dòng, quá thì mới cuộn) */
  useEffect(() => { const el = ta.current; if (!el || L.length === 0) return; el.style.setProperty('--ta-h', 'auto'); el.style.setProperty('--ta-h', Math.min(el.scrollHeight, 200) + 'px'); }, [q, L.length]);
  /* gửi câu hỏi: câu hỏi lên đầu khung; câu trả lời hiện dần, không tự cuộn (xem useChatFlow) */
  const flow = useChatFlow(scroll, L.length, busy);
  /* Insight: khối dữ liệu nằm trong HTML câu trả lời (thẻ ẩn); tách ra để vẽ ở panel bên phải, phần chat chỉ còn chữ */
  const parsed = useMemo<{ html: string; blocks: InsightBlock[] }[]>(() => L.map((x) => (x.busy ? { html: '', blocks: [] } : splitInsight(x.a.html))), [L]);
  const [ins, setIns] = useState(readIns), [focus, setFocus] = useState<{ i: number; q: string } | null>(() => {   // mở từ nút "Mở rộng" ở khung AI: xem insight của câu đó, không thì câu mới nhất có số liệu
    let want = -1; try { want = Number(sessionStorage.getItem('pmo.asv.focus') ?? -1); sessionStorage.removeItem('pmo.asv.focus'); } catch { /* bộ nhớ phiên bị chặn */ }
    if (want >= 0 && parsed[want]?.blocks.length) return { i: want, q: L[want].q };
    for (let k = L.length - 1; k >= 0; k--) if (parsed[k]?.blocks.length) return { i: k, q: L[k].q };
    return null;
  }), [big, setBig] = useState(false);
  const [picked, setPicked] = useState<Record<number, Record<number, InsightView[]>>>({});
  const pend = useRef<InsightView[] | null>(null);   // dạng người dùng gọi tên kèm một câu hỏi mới: áp lên panel khi câu trả lời về
  const saveIns = useCallback((v: { open: boolean; w: number }) => { setIns(v); try { localStorage.setItem(INS_KEY, JSON.stringify(v)); } catch { /* không lưu được thì thôi */ } }, []);
  const fe = focus && L[focus.i]?.q === focus.q ? focus : null, blocks: InsightBlock[] = fe ? parsed[fe.i]?.blocks ?? [] : [], showIns = !!fe && blocks.length > 0;
  const insW = ins.open ? (big ? insMax() : Math.min(ins.w, insMax())) : INS_RAIL;
  const prevBusy = useRef(false);
  useEffect(() => {   // câu trả lời vừa xong: có khối thì mở panel (màn hẹp chỉ hiện thanh gập), không có thì ẩn panel
    if (prevBusy.current && !busy) {
      const k = L.length - 1, has = k >= 0 && !!parsed[k]?.blocks.length;
      if (has) setFocus({ i: k, q: L[k].q });   // câu trả lời không có số liệu thì panel giữ nguyên insight đang xem
      setBig(false);
      if (has) setIns((p) => ({ ...p, open: window.innerWidth >= 900 }));
      const want = pend.current; pend.current = null;
      if (has && want?.length) { const { picks } = pickFor(parsed[k].blocks, want); if (Object.keys(picks).length) setPicked((p) => ({ ...p, [k]: picks })); }
    }
    prevBusy.current = busy;
  }, [busy, L, parsed]);
  const openInsight = (k: number): void => { setFocus({ i: k, q: L[k].q }); setBig(false); setIns((p) => ({ ...p, open: true })); };
  const canView = [...new Set(blocks.flatMap((b) => viewsOf(b)))];
  const applyViews = (want: InsightView[]): { done: InsightView[]; bad: InsightView[] } => {   // đổi các khối vẽ được; trả dạng đã đổi và dạng không khối nào vẽ được
    if (!fe) return { done: [], bad: want };
    const { picks, bad } = pickFor(blocks, want);
    if (Object.keys(picks).length) setPicked((p) => ({ ...p, [fe.i]: { ...(p[fe.i] || {}), ...picks } }));
    return { done: want.filter((v) => !bad.includes(v)), bad };
  };
  const onInsSep = (e: React.PointerEvent<HTMLDivElement>): void => {   // kéo thanh chia để đổi độ rộng panel Insight (bên phải)
    e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); setDrag(true); setBig(false);
    const right = secRef.current?.getBoundingClientRect().right || window.innerWidth;
    const mv = (ev: PointerEvent): void => setIns((p) => ({ ...p, w: Math.round(Math.min(insMax(), Math.max(INS_MIN, right - ev.clientX))) }));
    const up = (): void => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); setDrag(false); setIns((p) => { try { localStorage.setItem(INS_KEY, JSON.stringify(p)); } catch { /* bỏ qua */ } return p; }); };
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
  };
  const onInsKey = (e: React.KeyboardEvent): void => {
    const d = e.key === 'ArrowLeft' ? 24 : e.key === 'ArrowRight' ? -24 : 0;
    if (d) { e.preventDefault(); setBig(false); saveIns({ ...ins, w: Math.round(Math.min(insMax(), Math.max(INS_MIN, insW + d))) }); }
    else if (e.key === 'Enter') { e.preventDefault(); setBig((v) => !v); }
  };
  const names = (vs: InsightView[]): string => vs.map((v) => '<b>' + VIEW_LABEL[v].toLowerCase() + '</b>').join(' và ');
  const send = (t: string): void => {
    if (!t.trim() || busy) return;
    if (/\binsight\b/.test(fold(t)) && fold(t).length <= 40 && !readViews(t).length) {   // "cho tôi xem insight": chỉ mở panel, không hỏi AI
      setIns((p) => ({ ...p, open: true }));
      askNote(t.trim(), showIns ? 'Panel Insight đang hiện ở bên phải. Bạn có thể gõ dạng muốn xem: cột, bảng, ma trận, thẻ, donut, timeline.' : 'Câu trả lời gần nhất chưa có số liệu để vẽ. Hãy hỏi về tiến độ, hạn chót, rủi ro hoặc vấn đề trong tuần, panel sẽ vẽ ngay.');
      setQ(''); return;
    }
    const want = fe ? parseViewAsk(t) : null;   // "hiển thị dạng matrix và cột": chỉ đổi cách vẽ ở panel, không hỏi lại AI
    if (want) {
      const { done, bad } = applyViews(want);
      askNote(t.trim(), done.length
        ? 'Đã hiển thị ' + names(done) + ' ở panel Insight bên phải.' + (bad.length ? ' Số liệu này không vẽ được dạng ' + names(bad) + '.' : '') + '<div class="ins-src">Chỉ đổi cách hiển thị, số liệu giữ nguyên</div>'
        : 'Số liệu này không vẽ được dạng ' + names(want) + '. Có thể xem dạng: ' + canView.map((v) => VIEW_LABEL[v].toLowerCase()).join(', ') + '.');
      if (done.length) setIns((p) => ({ ...p, open: true }));
      setQ(''); return;
    }
    const vs = readViews(t); pend.current = vs.length ? vs : null;   // câu hỏi mới kèm "dạng cột": hỏi AI, rồi áp dạng đó lên panel mới
    askSend(t); setQ('');
  };
  const onAns = (e: React.MouseEvent): void => {
    const b = (e.target as Element).closest('[data-act]') as HTMLElement | null; if (!b) return;
    if (b.dataset.act === 'askIdea') askSend(b.dataset.q || ''); else if (b.dataset.act === 'exGo') poOpen(+(b.dataset.i || 0));   // mã dự án: mở bảng dự án dạng popup, không chuyển sang Bảng tính
  };
  const rows = rowsOf(s), wk = wkName(activeWkOf(s), true);
  /* Insight tuần và hai hàng biểu tượng: dữ liệu chung với khung Trợ lý AI (HomeBits.homeData), tính từ bảng, không gọi AI */
  const custom = isCustomTemplate();   // mẫu riêng: không có số liệu tuần, Insight hay gợi ý của báo cáo PMO
  const { items, groupName, Q, D, ask: T_ASK, edit: T_EDIT } = custom ? { items: [], groupName: (k: string) => k, Q: [], D: [], ask: [], edit: [] } : homeData(s);
  const wst = custom || ins.open ? { n: 0, late: 0, risk: 0 } : weekStats(items, groupName);   // số cho cột Insight khi thu gọn
  const phDef = custom ? 'Hỏi về bảng này hoặc nhờ Agent sửa ô…' : 'Hỏi về dữ liệu ' + wk.toLowerCase() + ' hoặc nhờ Agent sửa bảng…';
  const phs = custom ? tableAsks() : [Q[1], 'Tóm tắt ' + wk.toLowerCase() + ' cho tôi', D[2]];
  /* ô hỏi: một thanh kính mờ dùng cho cả màn chào lẫn lúc chat (chat thì cao dần theo nội dung, có chữ mờ thường) */
  const bar = (home: boolean): JSX.Element => (
    <div className={'ah-bar' + (home ? '' : ' ah-cb')}>
      {SEARCH_I}
      <div className="ah-in">
        <textarea id="askIn" ref={ta} rows={1} wrap={home ? 'off' : undefined} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Hỏi Trợ lý AI" placeholder={home ? '' : phDef}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(q); } }} />
        {home && !q && <TypedPh phrases={phs} fallback={phDef} />}
      </div>
      <button type="button" className={'ah-mic' + (mic === 'rec' ? ' on' : '')} data-act="askMic" aria-label={mic === 'rec' ? 'Dừng ghi âm' : 'Nói để hỏi (Ctrl+M)'} title="Nói để hỏi (Ctrl+M)" disabled={mic === 'busy'} onClick={() => { void toggleMic(); }}>{MIC_I}</button>
      {!home && flow.revealing ? <button type="button" className="ah-send" data-act="askSkip" aria-label="Hiện hết câu trả lời" title="Hiện hết" onClick={flow.skip}><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" /></svg></button> : <button type="button" className="ah-send" data-act="askSend" aria-label="Gửi" disabled={busy || !q.trim()} onClick={() => send(q)}>{UP_I}</button>}
    </div>
  );
  /* gợi ý hỏi tiếp: bỏ những câu đã hỏi */
  const asked = L.map((x) => x.q), FQ = (custom ? tableAsks() : ASKQ).filter((x) => !asked.includes(x)).slice(0, 1), FD = custom ? [] : agExamples(null, rows).filter((x) => !asked.includes(x)).slice(0, 2);   // tối đa 3 gợi ý chung, một hàng
  return (
    <section className={'asv' + (side.open ? '' : ' sc') + (drag ? ' dragging' : '') + ' ah' + (L.length === 0 ? ' ah-home' : '')} aria-label="Trợ lý AI" ref={secRef}>
      <div className="ah-blob b1" aria-hidden="true" /><div className="ah-blob b2" aria-hidden="true" /><div className="ah-blob b3" aria-hidden="true" />
      <aside className={'asv-side phai trai' + (side.open ? ' open' : ' rail')} aria-label="Lịch sử trò chuyện" style={side.open ? { width: side.w } : { width: SIDE_RAIL }}>
        {side.open ? (
          <>
            <div className="asv-sideh"><b>Lịch sử</b>
              <button type="button" className="asv-sb" aria-label="Thu gọn lịch sử" aria-expanded="true" title="Thu gọn" onClick={() => saveSide({ ...side, open: false })}>{SIDE_I}</button></div>
            <History s={s} busy={busy} />
          </>
        ) : (
          <div className="asv-railb">
            <button type="button" className="asv-sb" aria-label="Mở lịch sử" aria-expanded="false" title="Mở lịch sử" onClick={() => saveSide({ ...side, open: true })}>{SIDE_I}</button>
            <button type="button" className="asv-sb" aria-label="Chat mới" title="Chat mới" disabled={busy || !L.length} onClick={() => chatNew()}>{NEW_I}</button>
          </div>
        )}
      </aside>
      {side.open && <div className={'asv-sep' + (drag ? ' on' : '')} role="separator" aria-orientation="vertical" aria-label="Kéo để đổi độ rộng cột lịch sử" aria-valuemin={SIDE_MIN} aria-valuemax={SIDE_MAX} aria-valuenow={side.w} tabIndex={0}
        onPointerDown={onSep} onKeyDown={onSepKey} onDoubleClick={() => saveSide({ ...side, w: 300 })} title="Kéo để đổi độ rộng, bấm đúp để về mặc định" />}
      <div className={'asv-col' + (L.length ? ' chat' : '')}>
        {L.length === 0 ? (
          <div className="ah-main">
            <div className="ah-head">
              <div className="ah-orb" aria-hidden="true"><i /><u />{SPARK_I}</div>
              <div>
                <p className="ah-hi">Chào bạn,</p>
                <h2 className="ah-title">{custom ? 'bạn muốn hỏi gì về bảng này?' : 'hôm nay bạn muốn xem gì ở ' + wk.toLowerCase() + '?'}</h2>
              </div>
            </div>
            {bar(true)}
            {custom
              ? <div className="asv-fu" aria-label="Gợi ý câu hỏi">{micMsg && <small role="status">{micMsg}</small>}{tableAsks().map((t) => <button key={t} className="asv-fc" data-act="askIdea" data-q={t} onClick={() => askSend(t)}>{t}</button>)}</div>
              : <Launchpad ask={T_ASK} edit={T_EDIT} note={micMsg || undefined} noteClass={mic === 'rec' ? 'mic' : ''} onAsk={askSend} />}
          </div>
        ) : (
          <>
            <div className="asv-scroll" id="askScroll" ref={scroll} onClick={onAns} onScroll={flow.onScroll}>
              <div className="aiwrap asv-wrap">
                {L.map((x, k) => {
                  const nw = k === L.length - 1, S = x.stage ? s.stages[x.stage] : undefined;
                  return (
                    <Fragment key={k}>
                      <div className={'askme' + (nw && x.busy ? ' nw' : '')}>{x.q}</div>
                      {x.busy
                        ? <div className="askai nw agrun"><AgentRun q={x.q} /></div>
                        : <div className={'askai' + (nw ? ' nw' : '')} data-ans={k}><RawHtml html={parsed[k]?.html ?? x.a.html} />{!!parsed[k]?.blocks.length && (
                          <button type="button" className={'ins-open' + (fe?.i === k ? ' on' : '')} aria-pressed={fe?.i === k} onClick={() => openInsight(k)}>
                            {BAR_I}{(fe?.i === k ? 'Đang xem ' : 'Xem ') + (parsed[k].blocks.length > 1 ? parsed[k].blocks.length + ' insight' : LOAI_LABEL[parsed[k].blocks[0].loai].toLowerCase())}
                          </button>)}{S && x.stage && (S.draft ? <DraftStage id={x.stage} S={S} s={s} /> : <Stage id={x.stage} S={S} s={s} />)}</div>}
                    </Fragment>
                  );
                })}
                <div ref={flow.spacerRef} className="aispace" aria-hidden="true" style={{ height: flow.spacer }} />
              </div>
            </div>
            {flow.down && <div className="aidown-w"><button type="button" className="aidown" aria-label="Cuộn xuống cuối câu trả lời" title="Xuống cuối" onClick={flow.toBottom}><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6" /></svg></button></div>}
            {!busy && !(L[L.length - 1]?.a?.html || '').includes('fx-fu') && (FQ.length > 0 || FD.length > 0) && (   // câu trả lời đã có gợi ý theo ngữ cảnh thì không hiện thêm gợi ý chung
              <div className="asv-fu" aria-label="Gợi ý hỏi tiếp">
                {FQ.map((t) => <button key={t} className="asv-fc" data-act="askIdea" data-q={t} onClick={() => askSend(t)}>{t}</button>)}
                {FD.map((t) => <button key={t} className="asv-fc asv-agt" data-act="askIdea" data-q={t} onClick={() => askSend(t)}><span aria-hidden="true">✦</span>{t}</button>)}
              </div>
            )}
            {bar(false)}
            <div className={'ah-note' + (mic === 'rec' ? ' mic' : '')} role="status">{micMsg || (custom ? 'Trả lời từ bảng đang mở' : 'Trả lời từ bảng ' + wk.toLowerCase() + ', ghi rõ cột nguồn')}</div>
          </>
        )}
      </div>
      {(
        <>
          {ins.open && <div className={'asv-isep' + (drag ? ' on' : '')} role="separator" aria-orientation="vertical" aria-label="Kéo để đổi độ rộng panel Insight" aria-valuemin={INS_MIN} aria-valuemax={INS_MAX} aria-valuenow={Math.round(insW)} tabIndex={0}
            onPointerDown={onInsSep} onKeyDown={onInsKey} onDoubleClick={() => { setBig(false); saveIns({ ...ins, w: INS_DEF }); }} title="Kéo để đổi độ rộng, bấm đúp để về mặc định, Enter để mở rộng" />}
          <aside className={'asv-ins' + (ins.open ? ' open in' : ' rail')} aria-label="Insight" style={{ width: insW }}>
            {ins.open ? (
              <>
                <div className="asv-ih">
                  {(custom || L.length === 0) && !showIns
                    ? <div className="ah-ttl"><b>Insight</b>{!custom && <span className="ah-pill">{wk}</span>}</div>
                    : <div><small>Insight</small><b title={fe?.q}>{!fe || !blocks.length ? 'Chưa có số liệu để vẽ' : blocks.length === 1 ? blocks[0].tieu_de : blocks.length + ' insight'}</b></div>}
                  {(L.length > 0 || showIns) && <button type="button" className="asv-sb" aria-label={big ? 'Thu nhỏ panel' : 'Mở rộng panel'} aria-pressed={big} title={big ? 'Thu nhỏ' : 'Mở rộng'} onClick={() => setBig((v) => !v)}>{big ? SHR_I : EXP_I}</button>}
                  <button type="button" className="asv-sb" aria-label="Thu gọn insight" aria-expanded="true" title="Thu gọn" onClick={() => { setBig(false); saveIns({ ...ins, open: false }); }}>{INS_I}</button>
</div>
                <div className="asv-ib" key={fe?.i ?? -1}>
                  {fe && blocks.length > 0 ? (
                  <InsightPanel blocks={blocks} picked={picked[fe.i] || {}} onPick={(bi, v) => setPicked((p) => ({ ...p, [fe.i]: { ...(p[fe.i] || {}), [bi]: v } }))}
                    meta={(c) => { const r = rows.find((x) => x.ma.toUpperCase() === c.toUpperCase()); return r ? { tt: exTT(r, s), rui: r.ai.rui?.text || '' } : null; }}
                    nameOf={(c) => rows.find((r) => r.ma.toUpperCase() === c.toUpperCase())?.viec || ''}
                    known={(c) => rows.some((r) => r.ma.toUpperCase() === c.toUpperCase())} onCode={(c) => { const r = rows.find((x) => x.ma.toUpperCase() === c.toUpperCase()); if (r) poOpen(r.i); }} />
                  ) : custom ? <TableInsight onAsk={askSend} />
                    : L.length === 0
                    ? <WeekInsight week={wk} items={items} groupName={groupName} onAsk={askSend} />
                    : <div className="asv-ie"><b>Insight sẽ hiện ở đây</b><p>Hỏi về tiến độ, hạn chót, rủi ro, vấn đề trong tuần… Số liệu nào vẽ được sẽ hiện thành thẻ, biểu đồ, bảng, và bạn có thể gõ "dạng cột", "dạng bảng", "ma trận" để đổi.</p></div>}
                </div>
              </>
            ) : (
              <div className="asv-irail ah-rl">   {/* thu gọn: một cột nhỏ có số chính của tuần, bấm số nào cũng mở lại panel */}
                <button type="button" className="asv-sb" aria-label="Mở insight" aria-expanded="false" title="Mở insight" onClick={() => saveIns({ ...ins, open: true })}>{INS_I}</button>
                {fe && blocks.length > 0 && <button type="button" className="ah-rs ins" title={'Mở ' + blocks.length + ' insight của câu trả lời'} onClick={() => saveIns({ ...ins, open: true })}>{BAR_I}<small>{blocks.length + ' insight'}</small></button>}
                {wst.n > 0 && <>
                  <i className="ah-rdiv" aria-hidden="true" />
                  <button type="button" className="ah-rs" title={wst.n + ' dự án ' + wk.toLowerCase()} onClick={() => saveIns({ ...ins, open: true })}><b>{wst.n}</b><small>dự án</small></button>
                  <button type="button" className="ah-rs late" title={wst.late + ' dự án chậm tiến độ'} onClick={() => saveIns({ ...ins, open: true })}><b>{wst.late}</b><small>chậm</small></button>
                  <button type="button" className="ah-rs risk" title={wst.risk + ' dự án có nguy cơ chậm'} onClick={() => saveIns({ ...ins, open: true })}><b>{wst.risk}</b><small>nguy cơ</small></button>
                </>}
              </div>
            )}
          </aside>
        </>
      )}
    </section>
  );
}
