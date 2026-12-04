/* Trợ lý AI (prototype hubAI lớp cuối L12435 + chat mượt L12167 + bản xem trước stgHtml L11941 + khung nhập panelHub L4283).
   Màn chào G1 (lời chào + Launchpad + Insight tuần, như màn Trợ lý), hội thoại có "đang gõ…", MỘT hàng .aisug phía trên ô nhập. Agent không ghi thẳng vào bảng:
   lệnh sửa chỉ tạo bản xem trước (state.stages), bảng chỉ đổi khi bấm "Áp dụng". App chỉ gắn khi state.panel === 'ai'. */
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { transcribeAudio } from '@/lib/api';
import { Recorder, voiceIssue, voiceSupported } from '@/lib/voice';
import { useAutoGrow } from '@/hooks/useAutoGrow';
import { RawHtml, useChatFlow } from '@/hooks/useChatFlow';
import { ASKQ, isCustomTemplate } from '@/data/constants';
import { tableAsks } from '@/lib/tableAgent';
import { TableInsight } from '@/views/Custom/TableInsight';
import { homeData, Launchpad } from '@/views/Assistant/HomeBits';
import { WeekInsight } from '@/views/Assistant/WeekInsight';
import { agExamples, exTT } from '@/lib/ai';
import type { InsightBlock, InsightView } from '@/lib/api';
import { splitInsight } from '@/lib/insight';
import { setView } from '@/store/actions/flow';
import { InsightPanel } from '@/views/Assistant/InsightPanel';
import { activeWkOf, fieldById } from '@/lib/cell';
import { now, rowsOf, useAppState } from '@/store';
import '@/styles/agent-extra.css';
import { warmAgent, chatClear, chatDelete, chatHistory, chatNew, chatOpen, chatSearch, askSend, stgApply, stgDrop, stgGo, stgMore, stgShow, stgToggle } from '@/store/actions/ai';
import { poOpen } from '@/store/actions/popout';
import { groupChats, previewOf, whenLabel } from '@/lib/chatHistory';
import { wkName } from '@/store/actions/versions';
import type { AgStage, AppState } from '@/types';
import '@/styles/ai-answer.css';
import '@/styles/insight.css';
import '@/styles/assistant-home.css';
import { AgentRun } from './AgentRun';
import { DraftStage } from './DraftStage';
import { PanelShell, PnClose, PnExpand } from './PanelShell';

const short = (name: string): string => name.split(' (')[0];

/** Bản xem trước các thay đổi Agent đề xuất: tick từng dòng, "Xem thêm", "Áp dụng N thay đổi", "Bỏ". */
export function Stage({ id, S, s }: { id: string; S: AgStage; s: AppState }): JSX.Element {
  if (S.st !== 'open') {
    return (
      <div className="stg done"><div className="stgh"><b>{S.st === 'applied' ? '✓ Đã áp dụng ' + S.n + ' thay đổi lên bảng' : 'Đã bỏ bản xem trước'}</b>
        {S.st === 'applied' && <button className="alink" data-act="stgShow" data-s={id} onClick={() => stgShow(id)}>Xem trên bảng</button>}</div></div>
    );
  }
  const on = S.items.filter((x) => !x.off).length, shown = S.more ? S.items : S.items.slice(0, 8);
  const fields = S.items.map((x) => x.f).filter((v, i, A) => A.indexOf(v) === i).map((fid) => short(fieldById(fid)!.name)).join(', ');
  return (
    <div className="stg agfill">
      <div className="stgh"><b><span className="agsp" aria-hidden="true">✦</span> Agent đã soạn · xem trước</b><span>{S.items.length + ' ô · ' + fields}</span></div>
      <table className="stgt"><thead><tr><th /><th>{isCustomTemplate() ? 'Dòng' : 'Mã DA'}</th><th>Hiện tại</th><th>Đề xuất</th></tr></thead><tbody>
        {shown.map((x, k) => {
          const rr = s.allRows[x.i], f = fieldById(x.f)!;
          return (
            <tr key={k} className={'agr' + (x.off ? ' off' : '')} style={{ animationDelay: Math.min(k, 9) * 80 + 150 + 'ms' }}>
              <td><input type="checkbox" data-act="stgTog" data-s={id} data-k={k} checked={!x.off} onChange={() => stgToggle(id, k)} aria-label={'Chọn thay đổi ' + (rr.ma || 'dòng ' + (x.i + 1))} /></td>
              <td onClick={() => stgGo(x.i, x.f)}><span className="c2code">{rr.ma || 'Dòng ' + (x.i + 1)}</span><small>{f.col + ' · ' + short(f.name)}</small></td>
              <td className="stgf" title={x.from}>{x.kind === 'approve' ? <em>nháp AI</em> : x.from ? x.from : <i>trống</i>}</td>
              <td className="stgn" title={x.to}>{(x.kind === 'approve' ? 'Duyệt: ' : '') + x.to}</td>
            </tr>
          );
        })}
      </tbody></table>
      {S.items.length > 8 && !S.more && <button className="alink stgm" data-act="stgMore" data-s={id} onClick={() => stgMore(id)}>{'Xem thêm ' + (S.items.length - 8) + ' thay đổi'}</button>}
      <div className="stga">
        <button className="btn sm pri" data-act="stgApply" data-s={id} disabled={!on} onClick={() => stgApply(id)}>{'Áp dụng ' + on + ' thay đổi'}</button>
        <button className="btn sm" data-act="stgDrop" data-s={id} onClick={() => stgDrop(id)}>Bỏ</button>
      </div>
    </div>
  );
}

/** Màn chào của khung Trợ lý AI (phương án G1 đã chốt): cùng bố cục với màn Trợ lý toàn trang, thu gọn cho khung hẹp.
    Lời chào, hai hàng biểu tượng (hỏi nhanh / nhờ Agent soạn), Insight tuần (donut + "Cần chú ý") tính từ bảng, không gọi AI. */
function Welcome({ s }: { s: AppState }): JSX.Element {
  return isCustomTemplate() ? <TableWelcome s={s} /> : <PmoWelcome s={s} />;
}

/** Màn chào cho mẫu riêng: không có Insight tuần, chỉ vài câu hỏi chung theo cột của mẫu. */
function TableWelcome({ s }: { s: AppState }): JSX.Element {
  return (
    <div className="aiwel">
      <div className="aiwel-hi">
        <span className="aiwel-orb" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" /></svg></span>
        <div><p>Chào bạn,</p><h3>bạn muốn hỏi gì về bảng {rowsOf(s).length} dòng này?</h3></div>
      </div>
      <div className="aisugs">{tableAsks().map((x) => <button key={x} type="button" className="aisp" data-act="askIdea" data-q={x} title={x} onClick={() => askSend(x)}><span>{x}</span></button>)}</div>
      <TableInsight onAsk={askSend} />
    </div>
  );
}

function PmoWelcome({ s }: { s: AppState }): JSX.Element {
  const h = homeData(s), wk = wkName(activeWkOf(s), true);
  return (
    <div className="aiwel">
      <div className="aiwel-hi">
        <span className="aiwel-orb" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" /></svg></span>
        <div><p>Chào bạn,</p><h3>hôm nay bạn muốn xem gì ở {wk.toLowerCase()}?</h3></div>
      </div>
      <Launchpad ask={h.ask} edit={h.edit} onAsk={askSend} />
      <section className="aiwel-ins" aria-label={'Insight ' + wk.toLowerCase()}>
        <div className="aiwel-h"><b>Insight {wk.toLowerCase()}</b></div>
        <WeekInsight compact week={wk} items={h.items} groupName={h.groupName} onAsk={askSend} />
      </section>
    </div>
  );
}

const ico = (d: string): JSX.Element => <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
const BAR_I = ico('M4 20V10M10 20V4M16 20v-7M22 20H2'), UP_I = ico('M6 15l6-6 6 6'), DOWN_I = ico('M6 9l6 6 6-6'), EXT_I = ico('M14 4h6v6M20 4l-8 8M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5');
const PLUS_I = ico('M12 5v14M5 12h14'), CLOCK_I = ico('M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z'), BACK_I = ico('M15 18l-6-6 6-6'),
  TRASH_I = ico('M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v6M14 11v6'), ASKQ_I = ico('M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.4A8 8 0 1 1 21 12z'), EDIT_I = ico('M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z'), SEARCH_I = ico('M21 21l-4.3-4.3M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0z');

/** Màn "Lịch sử": ô tìm kiếm, nhóm theo ngày, mỗi dòng có tiêu đề, câu trả lời gần nhất, giờ. Xoá từng cuộc hoặc xoá tất cả đều hỏi lại một bước ngay trên dòng. */
export function History({ s, busy }: { s: AppState; busy: boolean }): JSX.Element {
  const [askDel, setAskDel] = useState(''), [askAll, setAskAll] = useState(false);
  const nowMs = now().getTime(), groups = groupChats(s.chats, nowMs, s.chatQ), n = s.chats.length;
  return (
    <div className="hbd chh">
      <div className="chhtop">
        <label className="chhs">{SEARCH_I}<input className="chhq" type="search" value={s.chatQ} placeholder="Tìm trong lịch sử" aria-label="Tìm trong lịch sử trò chuyện" onChange={(e: React.ChangeEvent<HTMLInputElement>) => chatSearch(e.target.value)} /></label>
        <button type="button" className="chnew" disabled={busy} onClick={() => chatNew()}>{PLUS_I}<span>Chat mới</span></button>
      </div>
      {n > 0 && (askAll
        ? <div className="chhcf" role="alertdialog" aria-label="Xoá toàn bộ lịch sử">
            <p>Xoá toàn bộ <b>{n}</b> cuộc trò chuyện? Việc này không hoàn tác được.</p>
            <div className="acts"><button className="btn sm" onClick={() => setAskAll(false)}>Hủy</button>
              <button className="btn sm dng" data-act="chatClear" disabled={busy} onClick={() => { chatClear(); setAskAll(false); setAskDel(''); }}>Xoá tất cả</button></div>
          </div>
        : <div className="chhmeta"><span>{n} cuộc trò chuyện</span>
            <button className="chhall" data-act="chatClearAsk" disabled={busy} title={busy ? 'Đợi Agent trả lời xong' : 'Xoá toàn bộ lịch sử'} onClick={() => { setAskAll(true); setAskDel(''); }}>Xoá tất cả</button></div>)}
      {!n ? <p className="chhe">Chưa có cuộc trò chuyện nào. Hỏi Agent một câu, cuộc trò chuyện sẽ được lưu ở đây.</p>
        : !groups.length ? <p className="chhe">Không có cuộc trò chuyện nào khớp “{s.chatQ}”.</p>
        : groups.map((g) => (
          <section key={g.label} className="chhg">
            <h4>{g.label}</h4>
            {g.items.map((c) => askDel === c.id
              ? <div key={c.id} className="chhrc" role="alertdialog" aria-label={'Xoá cuộc trò chuyện ' + c.title}>
                  <span>Xoá “{c.title}”?</span>
                  <button className="btn sm" onClick={() => setAskDel('')}>Hủy</button>
                  <button className="btn sm dng" data-act="chatDelete" disabled={busy} onClick={() => { chatDelete(c.id); setAskDel(''); }}>Xoá</button>
                </div>
              : <div key={c.id} className={'chhr' + (c.id === s.chatId ? ' cur' : '')}>
                  <button className="chho" disabled={busy} onClick={() => chatOpen(c.id)}>
                    <span className="chht">{c.title}{c.id === s.chatId && <em>đang mở</em>}</span>
                    <span className="chhp">{previewOf(c)}</span>
                  </button>
                  <time>{whenLabel(c.at, nowMs)}</time>
                  <button className="chhx" aria-label={'Xoá cuộc trò chuyện ' + c.title} title={busy ? 'Đợi Agent trả lời xong' : 'Xoá cuộc trò chuyện này'} disabled={busy} onClick={() => setAskDel(c.id)}>{TRASH_I}</button>
                </div>)}
          </section>
        ))}
    </div>
  );
}

export function AiAssistantPanel(): JSX.Element {
  const s = useAppState((x) => x), [q, setQ] = useState('');
  const scroll = useRef<HTMLDivElement>(null), L = s.askLog, busy = !!L[L.length - 1]?.busy;
  useEffect(() => { void warmAgent(); }, []);   // nạp sẵn embeddings cho bảng: câu hỏi đầu tiên không phải chờ
  /* gửi câu hỏi: câu hỏi lên đầu khung; câu trả lời hiện dần, không tự cuộn (xem useChatFlow) */
  const flow = useChatFlow(scroll, L.length, busy);
  const send = (t: string): void => { if (t.trim()) { askSend(t); setQ(''); } };
  const busyRef = useRef(busy); busyRef.current = busy;
  /* giọng nói: Ctrl+M (hoặc Alt+M) bật/tắt thu âm; nói xong chữ nhận được chỉ điền vào ô chat, người dùng kiểm tra rồi Enter hoặc Ctrl+M nói tiếp */
  const [mic, setMic] = useState<'idle' | 'rec' | 'busy'>('idle'), [micMsg, setMicMsg] = useState(''), rec = useRef<Recorder | null>(null), taRef = useRef<HTMLTextAreaElement>(null);
  useAutoGrow(taRef, q);
  const micOk = voiceSupported();
  const finish = async (): Promise<void> => {
    const r = rec.current; rec.current = null; if (!r) return;
    const wav = r.stop();
    if (!wav) { setMic('idle'); setMicMsg('Không nghe thấy tiếng. Kiểm tra micro rồi thử lại.'); return; }
    setMic('busy'); setMicMsg('Đang chuyển giọng nói thành chữ…');
    try {
      const out = await transcribeAudio(wav);
      if (!out.text) { setMicMsg('Không nhận ra lời nói. Hãy nói rõ hơn.'); }
      else { setQ((p) => (p.trim() ? p.trim() + ' ' : '') + out.text); setMicMsg('Đã điền vào ô chat. Kiểm tra rồi nhấn Enter để gửi, hoặc Ctrl+M để nói tiếp.'); taRef.current?.focus(); }
    } catch (e) { setMicMsg(e instanceof Error ? e.message : 'Không nhận dạng được giọng nói.'); }
    setMic('idle');
  };
  const toggleMic = async (): Promise<void> => {
    if (mic === 'busy') return;
    if (mic === 'rec') { await finish(); return; }
    if (!micOk) { setMicMsg(voiceIssue() || 'Trình duyệt hoặc địa chỉ này chưa hỗ trợ ghi âm. Hãy mở app bằng localhost hoặc HTTPS rồi thử lại.'); return; }
    try {
      const r = new Recorder(); await r.start(() => { void finish(); }); rec.current = r; setMic('rec'); setMicMsg('Đang nghe… bấm Ctrl+M để dừng, Esc để hủy.');
    } catch { setMicMsg('Chưa được dùng micro. Cho phép micro cho trang này trong trình duyệt.'); }
  };
  const micRef = useRef(toggleMic); micRef.current = toggleMic;
  useEffect(() => {
    if (!micOk) return undefined;
    const onKey = (e: KeyboardEvent): void => {
      if ((e.altKey || e.ctrlKey) && !e.shiftKey && !e.metaKey && e.key.toLowerCase() === 'm') { e.preventDefault(); void micRef.current(); }
      else if (e.key === 'Escape' && rec.current) { rec.current.cancel(); rec.current = null; setMic('idle'); setMicMsg('Đã hủy ghi âm.'); }
    };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); rec.current?.cancel(); rec.current = null; };
  }, [micOk]);
  /* nút trong câu trả lời (HTML của lib/ai): chip gợi ý và mã DA */
  const onAns = (e: React.MouseEvent): void => {
    const b = (e.target as Element).closest('[data-act]') as HTMLElement | null; if (!b) return;
    if (b.dataset.act === 'askIdea') askSend(b.dataset.q || ''); else if (b.dataset.act === 'exGo') poOpen(+(b.dataset.i || 0));   // mã dự án: mở bảng dự án dạng popup, không rời khung chat
  };
  /* Insight gắn ngay dưới câu trả lời (phương án E1): khối số liệu nằm trong HTML câu trả lời (thẻ ẩn), tách ra để vẽ.
     Câu trả lời mới nhất mở sẵn, câu cũ thu gọn; người dùng mở / thu từng cái. Mỗi câu nhớ dạng đã chọn theo khoá (vị trí + câu hỏi). */
  const parsed = useMemo<{ html: string; blocks: InsightBlock[] }[]>(() => L.map((x) => (x.busy ? { html: '', blocks: [] } : splitInsight(x.a.html))), [L]);
  const [insOpen, setInsOpen] = useState<Record<string, boolean>>({}), [picked, setPicked] = useState<Record<string, Record<number, InsightView[]>>>({});
  const rows = rowsOf(s), byCode = (c: string): (typeof rows)[number] | undefined => rows.find((r) => r.ma.toUpperCase() === c.toUpperCase());
  const openFull = (k: number): void => { try { sessionStorage.setItem('pmo.asv.focus', String(k)); } catch { /* không lưu được thì màn Trợ lý mở câu mới nhất */ } setView('ai'); };
  const insight = (k: number, q: string, blocks: InsightBlock[], latest: boolean): JSX.Element => {
    const key = k + '|' + q, open = insOpen[key] ?? latest, title = blocks.length === 1 ? blocks[0].tieu_de : blocks.length + ' insight';
    return (
      <div className={'aiins' + (open ? ' on' : '')}>
        <div className="aiins-h">{BAR_I}<b>{title}</b>
          <button type="button" className="aiins-t" aria-expanded={open} aria-label={open ? 'Thu gọn insight' : 'Mở insight'} title={open ? 'Thu gọn' : 'Mở insight'} onClick={() => setInsOpen((m) => ({ ...m, [key]: !open }))}>{open ? UP_I : DOWN_I}</button>
        </div>
        {open && <>
          <InsightPanel blocks={blocks} picked={picked[key] || {}} onPick={(bi, v) => setPicked((p) => ({ ...p, [key]: { ...(p[key] || {}), [bi]: v } }))}
            meta={(c) => { const r = byCode(c); return r ? { tt: exTT(r, s), rui: r.ai.rui?.text || '' } : null; }}
            nameOf={(c) => byCode(c)?.viec || ''} known={(c) => !!byCode(c)} onCode={(c) => { const r = byCode(c); if (r) poOpen(r.i); }} />
          <div className="aiins-f"><button type="button" className="aiins-x" data-act="insFull" onClick={() => openFull(k)}>Mở rộng để xem đủ insight{EXT_I}</button></div>
        </>}
      </div>
    );
  };
  /* chữ trả lời → khối insight → dòng nguồn và gợi ý hỏi tiếp (cắt HTML ngay trước dòng nguồn) */
  const answer = (k: number, q: string, html: string, blocks: InsightBlock[], latest: boolean): JSX.Element => {
    const raw = (h: string): JSX.Element => <RawHtml html={h} />;
    if (!blocks.length) return raw(html);
    const cut = html.indexOf('<div class="src"');
    return cut > 0 ? <>{raw(html.slice(0, cut))}{insight(k, q, blocks, latest)}{raw(html.slice(cut))}</> : <>{raw(html)}{insight(k, q, blocks, latest)}</>;
  };
  const asked = L.map((x) => x.q), custom = isCustomTemplate();
  const Q = (custom ? tableAsks() : ASKQ).filter((x) => !asked.includes(x)).slice(0, 2), D = custom ? [] : agExamples(null, rowsOf(s)).filter((x) => !asked.includes(x)).slice(0, 2);
  return (
    <PanelShell k="hub" cls="phub phai" label="Trợ lý AI">
      <div className="ph2">
        {s.chatView === 'history'
          ? <><button className="chbtn" aria-label="Quay lại cuộc trò chuyện" title="Quay lại" onClick={() => chatHistory(false)}>{BACK_I}</button><b className="phtitle">Lịch sử</b></>
          : <b className="phtitle">Trợ lý AI</b>}
        {s.chatView !== 'history' && <>
          <button className="chbtn" data-act="chatNew" aria-label="Chat mới" title={busy ? 'Đợi Agent trả lời xong' : 'Chat mới'} disabled={busy || !L.length} onClick={() => chatNew()}>{PLUS_I}</button>
          <button className="chbtn" data-act="chatHist" aria-label="Lịch sử trò chuyện" title="Lịch sử trò chuyện" onClick={() => chatHistory(true)}>{CLOCK_I}{s.chats.length > 0 && <i>{s.chats.length}</i>}</button>
        </>}
        <PnExpand k="hub" /><PnClose />
      </div>
      {s.chatView === 'history' ? <History s={s} busy={busy} /> : <>
      <div className="hbd" id="askScroll" ref={scroll} onClick={onAns} onScroll={flow.onScroll}>
        <div className="aiwrap">
          {!L.length ? <Welcome s={s} /> : L.map((x, k) => {
            const nw = k === L.length - 1, S = x.stage ? s.stages[x.stage] : undefined;
            return (
              <Fragment key={k}>
                <div className={'askme' + (nw && x.busy ? ' nw' : '')}>{x.q}</div>
                {x.busy
                  ? <div className="askai nw agrun"><AgentRun q={x.q} /></div>
                  : <div className={'askai' + (nw ? ' nw' : '')} data-ans={k}>{answer(k, x.q, parsed[k]?.html ?? x.a.html, parsed[k]?.blocks ?? [], nw)}{S && x.stage && (S.draft ? <DraftStage id={x.stage} S={S} s={s} /> : <Stage id={x.stage} S={S} s={s} />)}</div>}
              </Fragment>
            );
          })}
          {L.length > 0 && <div ref={flow.spacerRef} className="aispace" aria-hidden="true" style={{ height: flow.spacer }} />}
        </div>
      </div>
      {flow.down && <div className="aidown-w"><button type="button" className="aidown" aria-label="Cuộn xuống cuối câu trả lời" title="Xuống cuối" onClick={flow.toBottom}><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6" /></svg></button></div>}
      {/* gợi ý hỏi tiếp: lưới 2 cột cùng một kiểu nút (biểu tượng hỏi / biểu tượng bút cho việc nhờ Agent sửa), hiện sau khi chữ trả lời đã hiện xong;
          câu trả lời đã có gợi ý theo ngữ cảnh (.fx-fu) thì không thêm gợi ý chung */}
      {L.length > 0 && !busy && !flow.revealing && (Q.length > 0 || D.length > 0) && !(L[L.length - 1]?.a?.html || '').includes('fx-fu') && (
        <div className="aisug" role="group" aria-label="Gợi ý hỏi tiếp"><div className="aisugs">
          {Q.map((x) => <button key={x} type="button" className="aisp" data-act="askIdea" data-q={x} title={x} onClick={() => askSend(x)}>{ASKQ_I}<span>{x}</span></button>)}
          {D.map((x) => <button key={x} type="button" className="aisp agp" data-act="askIdea" data-q={x} title={'Nhờ Agent: ' + x} onClick={() => askSend(x)}>{EDIT_I}<span>{x}</span></button>)}
        </div></div>
      )}
      <div className="aiin">
        <textarea id="askIn" ref={taRef} rows={1} value={q} onChange={(e) => setQ(e.target.value)} placeholder={custom ? 'Hỏi về bảng này…' : 'Hỏi về dữ liệu tuần này…'}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(q); } }} />
        <div className="r"><small className={mic === 'rec' ? 'rec' : ''} role="status">{micMsg || (custom ? 'Trả lời từ bảng đang mở' : 'Trả lời từ bảng ' + wkName(activeWkOf(s), true).toLowerCase() + ', ghi rõ cột nguồn')}</small>
          <button className={'aimic' + (mic === 'rec' ? ' on' : '')} data-act="askMic" aria-label={mic === 'rec' ? 'Dừng ghi âm' : 'Nói để hỏi (Ctrl+M)'} title="Nói để hỏi (Ctrl+M)" disabled={mic === 'busy'} onClick={() => { void toggleMic(); }}><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg></button>
          {flow.revealing ? <button type="button" className="aiskip" data-act="askSkip" aria-label="Hiện hết câu trả lời" title="Hiện hết" onClick={flow.skip}><svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" /></svg></button> : <button data-act="askSend" aria-label="Gửi" onClick={() => send(q)}>↑</button>}</div>
      </div>
      </>}
    </PanelShell>
  );
}
