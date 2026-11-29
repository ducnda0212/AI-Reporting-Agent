/* Màn "Trợ lý" toàn trang (kiểu SchoolAI): lịch sử ở cột trái, lời chào + ô nhập lớn + chat ở giữa, panel Insight ở bên phải
   (chỉ hiện khi câu trả lời có số liệu cần vẽ; kéo giãn, thu gọn, mở rộng được).
   Dùng chung dữ liệu chat với khung AI bên phải (state.askLog, state.chats). Agent không ghi thẳng vào bảng:
   lệnh sửa chỉ tạo bản xem trước, bảng chỉ đổi khi bấm "Áp dụng". Chỉ gắn khi state.view === 'ai'. */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ASKQ } from '@/data/constants';
import { agExamples, exTT } from '@/lib/ai';
import { activeWkOf } from '@/lib/cell';
import { rowsOf, useAppState } from '@/store';
import { askNote, askSend, chatNew, exGo, warmAgent } from '@/store/actions/ai';
import type { InsightBlock, InsightView } from '@/lib/api';
import { LOAI_LABEL, VIEW_LABEL, parseViewAsk, pickFor, readViews, splitInsight, viewsOf } from '@/lib/insight';
import { wkName } from '@/store/actions/versions';
import { useMic } from '@/hooks/useMic';
import { useAutoGrow } from '@/hooks/useAutoGrow';
import { AgentRun } from '@/components/panels/AgentRun';
import { History, Stage } from '@/components/panels/AiAssistantPanel';
import { InsightPanel } from './InsightPanel';
import '@/styles/ai-answer.css';
import '@/styles/agent-extra.css';
import '@/styles/insight.css';

const SIDE_MIN = 240, SIDE_MAX = 520, SIDE_RAIL = 52, SIDE_KEY = 'pmo.asv.side';
const readSide = (): { open: boolean; w: number } => {
  const narrow = typeof window !== 'undefined' && window.innerWidth < 1100;
  try { const v = JSON.parse(localStorage.getItem(SIDE_KEY) || 'null'); if (v && typeof v.w === 'number') return { open: narrow ? false : !!v.open, w: Math.min(SIDE_MAX, Math.max(SIDE_MIN, v.w)) }; } catch { /* bộ nhớ trình duyệt bị chặn: dùng mặc định */ }
  return { open: !narrow, w: 300 };
};
const INS_MIN = 320, INS_MAX = 760, INS_DEF = 440, INS_RAIL = 44, INS_KEY = 'pmo.asv.ins';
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
const MIC_I = <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>;

export function AssistantView(): JSX.Element {
  const s = useAppState((x) => x), [q, setQ] = useState('');
  const [side, setSide] = useState(readSide), [drag, setDrag] = useState(false), secRef = useRef<HTMLElement>(null);
  const saveSide = useCallback((v: { open: boolean; w: number }) => { setSide(v); try { localStorage.setItem(SIDE_KEY, JSON.stringify(v)); } catch { /* không lưu được thì thôi */ } }, []);
  const secW = (): number => secRef.current?.clientWidth || 1200;
  const CHAT_MIN = 360;   // chat luôn còn ít nhất ngần này, dù kéo cột nào
  const maxW = (): number => Math.min(SIDE_MAX, Math.max(SIDE_MIN, secW() - (showIns && ins.open ? insW : 0) - CHAT_MIN));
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
  const L = s.askLog, busy = !!L[L.length - 1]?.busy, r0 = s.sel ? s.allRows[s.sel.i] : null;
  const scroll = useRef<HTMLDivElement>(null), ta = useRef<HTMLTextAreaElement>(null);
  useAutoGrow(ta, q, L.length ? 1 : 0);
  const { mic, micMsg, micOk, toggleMic } = useMic((t) => { setQ((p) => (p.trim() ? p.trim() + ' ' : '') + t); ta.current?.focus(); });   // nói xong chỉ điền vào ô chat; người dùng kiểm tra rồi Enter, hoặc Ctrl+M nói tiếp (chữ mới nối vào sau)
  useEffect(() => { void warmAgent(); }, []);   // nạp sẵn embeddings cho bảng: câu hỏi đầu tiên không phải chờ
  useEffect(() => { const el = scroll.current; if (el) el.scrollTop = el.scrollHeight; }, [L.length, busy]);
  /* Insight: khối dữ liệu nằm trong HTML câu trả lời (thẻ ẩn); tách ra để vẽ ở panel bên phải, phần chat chỉ còn chữ */
  const parsed = useMemo<{ html: string; blocks: InsightBlock[] }[]>(() => L.map((x) => (x.busy ? { html: '', blocks: [] } : splitInsight(x.a.html))), [L]);
  const [ins, setIns] = useState(readIns), [focus, setFocus] = useState<{ i: number; q: string } | null>(null), [big, setBig] = useState(false);
  const [picked, setPicked] = useState<Record<number, Record<number, InsightView[]>>>({});
  const pend = useRef<InsightView[] | null>(null);   // dạng người dùng gọi tên kèm một câu hỏi mới: áp lên panel khi câu trả lời về
  const saveIns = useCallback((v: { open: boolean; w: number }) => { setIns(v); try { localStorage.setItem(INS_KEY, JSON.stringify(v)); } catch { /* không lưu được thì thôi */ } }, []);
  const fe = focus && L[focus.i]?.q === focus.q ? focus : null, blocks: InsightBlock[] = fe ? parsed[fe.i]?.blocks ?? [] : [], showIns = !!fe && blocks.length > 0;
  const insW = ins.open ? (big ? insMax() : Math.min(ins.w, insMax())) : INS_RAIL;
  const prevBusy = useRef(false);
  useEffect(() => {   // câu trả lời vừa xong: có khối thì mở panel (màn hẹp chỉ hiện thanh gập), không có thì ẩn panel
    if (prevBusy.current && !busy) {
      const k = L.length - 1, has = k >= 0 && !!parsed[k]?.blocks.length;
      setFocus(has ? { i: k, q: L[k].q } : null); setBig(false);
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
    if (b.dataset.act === 'askIdea') askSend(b.dataset.q || ''); else if (b.dataset.act === 'exGo') exGo(+(b.dataset.i || 0));
  };
  const rows = rowsOf(s), wk = wkName(activeWkOf(s), true);
  /* Điều cần chú ý: tính ngay trên trình duyệt từ bảng (không gọi AI); bấm nút mới hỏi Agent */
  const late = rows.filter((r) => exTT(r, s) === 'Chậm tiến độ').length, risk = rows.filter((r) => exTT(r, s) === 'Có nguy cơ chậm').length;
  const drafts = rows.reduce((n, r) => n + (['rui', 'kh', 'vd'] as const).filter((k) => r.ai[k] && !r.ai[k]!.ok).length, 0);
  const att: [string, string][] = [];
  if (late) att.push([late + ' dự án chậm tiến độ', 'Liệt kê các dự án chậm tiến độ và nói ngắn lý do']);
  if (risk) att.push([risk + ' dự án có nguy cơ chậm', 'Liệt kê các dự án có nguy cơ chậm']);
  if (drafts) att.push([drafts + ' ô nháp AI chờ duyệt', 'Những dự án nào đang có ô nháp AI chờ duyệt']);
  const Q = [r0 ? 'Tóm tắt dự án đang chọn' : ASKQ[0], ASKQ[1], ASKQ[2], ASKQ[3]], D = agExamples(r0, rows).slice(0, 3);
  const composer = (
    <div className="asv-in">
      <textarea id="askIn" ref={ta} rows={L.length ? 1 : 2} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Hỏi Trợ lý AI"
        placeholder={r0 ? 'Hỏi về ' + r0.ma + ' hoặc cả tuần…' : 'Hỏi về dữ liệu ' + wk.toLowerCase() + ' hoặc nhờ Agent sửa bảng…'}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(q); } }} />
      <div className="r"><small className={mic === 'rec' ? 'rec' : ''} role="status">{micMsg || 'Trả lời từ bảng ' + wk.toLowerCase() + ', ghi rõ cột nguồn'}</small>
        {micOk && <button className={'aimic' + (mic === 'rec' ? ' on' : '')} data-act="askMic" aria-label={mic === 'rec' ? 'Dừng ghi âm' : 'Nói để hỏi (Ctrl+M)'} title="Nói để hỏi (Ctrl+M)" disabled={mic === 'busy'} onClick={() => { void toggleMic(); }}>{MIC_I}</button>}
        <button className="asv-send" data-act="askSend" aria-label="Gửi" disabled={busy || !q.trim()} onClick={() => send(q)}>↑</button></div>
    </div>
  );
  const sug = (t: string, ag: boolean, i: number): JSX.Element => (
    <li key={t} style={{ '--i': i } as React.CSSProperties}>
      <button className={'asv-cd' + (ag ? ' asv-agt' : '')} data-act="askIdea" data-q={t} onClick={() => askSend(t)}>
        <span className="asv-ci" aria-hidden="true">{ag ? '✦' : '?'}</span>
        <span className="asv-ct">{t}</span>
        <span className="asv-cg" aria-hidden="true">→</span>
      </button>
    </li>
  );
  /* gợi ý hỏi tiếp: bỏ những câu đã hỏi */
  const asked = L.map((x) => x.q), FQ = ASKQ.filter((x) => !asked.includes(x)).slice(0, 1), FD = agExamples(r0, rows).filter((x) => !asked.includes(x)).slice(0, 2);   // tối đa 3 gợi ý chung, một hàng
  return (
    <section className={'asv' + (side.open ? '' : ' sc') + (drag ? ' dragging' : '')} aria-label="Trợ lý AI" ref={secRef}>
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
          <>
            <div className="asv-hero">
              <div className="asv-orb" aria-hidden="true"><i /><span>✦</span></div>
              <h2>Chào bạn,<br /><span>hôm nay bạn muốn xem gì ở {wk.toLowerCase()}?</span></h2>
              <p>Agent trả lời từ bảng hiện tại. Lệnh sửa chỉ hiện bản xem trước, bạn duyệt rồi mới áp dụng.</p>
            </div>
            {composer}
            {rows.length > 0 && (
              <div className="asv-att" aria-label={'Điều cần chú ý ở ' + wk.toLowerCase()}>
                <h3>Điều cần chú ý ở {wk.toLowerCase()}</h3>
                {att.length > 0
                  ? <ul>{att.map(([t, q]) => <li key={t}><button data-act="askIdea" data-q={q} onClick={() => askSend(q)}>{t}</button></li>)}</ul>
                  : <p>Chưa thấy dự án chậm, nguy cơ chậm hay nháp AI đang chờ duyệt.</p>}
                <button className="asv-att-go" data-act="askIdea" data-q="Soạn nhận xét PMO ngắn cho tuần này: tình hình chung, dự án chậm và rủi ro cần chú ý" onClick={() => askSend('Soạn nhận xét PMO ngắn cho tuần này: tình hình chung, dự án chậm và rủi ro cần chú ý')}>✦ Soạn nhận xét PMO tuần này</button>
              </div>
            )}
            <div className="asv-sec">
              <h3 className="asv-lb">Hỏi nhanh về số liệu</h3>
              <ul className="asv-grid">{Q.map((t, i) => sug(t, false, i))}</ul>
              <h3 className="asv-lb">Nhờ Agent soạn thay đổi</h3>
              <ul className="asv-grid">{D.map((t, i) => sug(t, true, Q.length + i))}</ul>
            </div>
          </>
        ) : (
          <>
            <div className="asv-scroll" id="askScroll" ref={scroll} onClick={onAns}>
              <div className="aiwrap asv-wrap">
                {r0 && <div className="ctxchip">◎ <span>Đang chọn <b>{r0.ma}</b> · {r0.viec}</span></div>}
                {L.map((x, k) => {
                  const nw = k === L.length - 1, S = x.stage ? s.stages[x.stage] : undefined;
                  return (
                    <Fragment key={k}>
                      <div className={'askme' + (nw && x.busy ? ' nw' : '')}>{x.q}</div>
                      {x.busy
                        ? <div className="askai nw agrun"><AgentRun q={x.q} /></div>
                        : <div className={'askai' + (nw ? ' nw' : '')}><div style={{ display: 'contents' }} dangerouslySetInnerHTML={{ __html: parsed[k]?.html ?? x.a.html }} />{!!parsed[k]?.blocks.length && (
                          <button type="button" className={'ins-open' + (fe?.i === k ? ' on' : '')} aria-pressed={fe?.i === k} onClick={() => openInsight(k)}>
                            {BAR_I}{(fe?.i === k ? 'Đang xem ' : 'Xem ') + (parsed[k].blocks.length > 1 ? parsed[k].blocks.length + ' insight' : LOAI_LABEL[parsed[k].blocks[0].loai].toLowerCase())}
                          </button>)}{S && x.stage && <Stage id={x.stage} S={S} s={s} />}</div>}
                    </Fragment>
                  );
                })}
              </div>
            </div>
            {!busy && !(L[L.length - 1]?.a?.html || '').includes('fx-fu') && (FQ.length > 0 || FD.length > 0) && (   // câu trả lời đã có gợi ý theo ngữ cảnh thì không hiện thêm gợi ý chung
              <div className="asv-fu" aria-label="Gợi ý hỏi tiếp">
                {FQ.map((t) => <button key={t} className="asv-fc" data-act="askIdea" data-q={t} onClick={() => askSend(t)}>{t}</button>)}
                {FD.map((t) => <button key={t} className="asv-fc asv-agt" data-act="askIdea" data-q={t} onClick={() => askSend(t)}><span aria-hidden="true">✦</span>{t}</button>)}
              </div>
            )}
            {composer}
          </>
        )}
      </div>
      {fe && blocks.length > 0 && (
        <>
          {ins.open && <div className={'asv-isep' + (drag ? ' on' : '')} role="separator" aria-orientation="vertical" aria-label="Kéo để đổi độ rộng panel Insight" aria-valuemin={INS_MIN} aria-valuemax={INS_MAX} aria-valuenow={Math.round(insW)} tabIndex={0}
            onPointerDown={onInsSep} onKeyDown={onInsKey} onDoubleClick={() => { setBig(false); saveIns({ ...ins, w: INS_DEF }); }} title="Kéo để đổi độ rộng, bấm đúp để về mặc định, Enter để mở rộng" />}
          <aside className={'asv-ins' + (ins.open ? ' open in' : ' rail')} aria-label="Insight" style={{ width: insW }}>
            {ins.open ? (
              <>
                <div className="asv-ih"><div><small>Insight</small><b title={fe.q}>{blocks.length === 1 ? blocks[0].tieu_de : blocks.length + ' insight'}</b></div>
                  <button type="button" className="asv-sb" aria-label={big ? 'Thu nhỏ panel' : 'Mở rộng panel'} aria-pressed={big} title={big ? 'Thu nhỏ' : 'Mở rộng'} onClick={() => setBig((v) => !v)}>{big ? SHR_I : EXP_I}</button>
                  <button type="button" className="asv-sb" aria-label="Thu gọn insight" aria-expanded="true" title="Thu gọn" onClick={() => { setBig(false); saveIns({ ...ins, open: false }); }}>{INS_I}</button>
</div>
                <div className="asv-ib" key={fe.i}>
                  <InsightPanel blocks={blocks} picked={picked[fe.i] || {}} onPick={(bi, v) => setPicked((p) => ({ ...p, [fe.i]: { ...(p[fe.i] || {}), [bi]: v } }))}
                    meta={(c) => { const r = rows.find((x) => x.ma.toUpperCase() === c.toUpperCase()); return r ? { tt: exTT(r, s), rui: r.ai.rui?.text || '' } : null; }}
                    nameOf={(c) => rows.find((r) => r.ma.toUpperCase() === c.toUpperCase())?.viec || ''}
                    known={(c) => rows.some((r) => r.ma.toUpperCase() === c.toUpperCase())} onCode={(c) => { const r = rows.find((x) => x.ma.toUpperCase() === c.toUpperCase()); if (r) exGo(r.i); }} />
                </div>
              </>
            ) : (
              <div className="asv-irail">
                <button type="button" className="asv-sb" aria-label="Mở insight" aria-expanded="false" title="Mở insight" onClick={() => saveIns({ ...ins, open: true })}>{INS_I}</button>
                <em>Insight</em>
              </div>
            )}
          </aside>
        </>
      )}
    </section>
  );
}
