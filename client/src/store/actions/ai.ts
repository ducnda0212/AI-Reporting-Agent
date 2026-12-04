/* Trợ lý AI: hỏi đáp + Agent sửa bảng qua BẢN XEM TRƯỚC (chỉ áp dụng khi duyệt), khung "AI soạn nháp", Gọi AI soạn ô trống,
   con trỏ ✦ Agent. Port từ prototype v4 (askSend R8f, stgAdd/stgHtml R8, panelTrace/trSet, aiStart, agWalk). */
import type { Draft } from 'immer';
import { FIELDS, isCustomTemplate, WEEKS } from '@/data/constants';
import { aiDrafts, askAnswer, exTT, isLate, trDraft, trInputs, trText, type TrVariant } from '@/lib/ai';
import { agentAsk, agentEdit, agentTable, agentTitle, agentWarm, aiStatus, draftColumn, draftRemote, type AgentAnswer, type AgentRow, type AgentTurn, type AiStatus } from '@/lib/api';
import { tableAnswerHtml, tableStageItems } from '@/lib/tableAgent';
import { editFields, editHtml, editRows, looksLikeEdit, toStageItems } from '@/lib/agentEdit';
import { DRAFT_CHUNK, draftRequestRow, mergeRemote, type RemoteDrafts } from '@/lib/draftRemote';
import { fromRec, toRec, upsert } from '@/lib/chatHistory';
import { asksEmptyCols, chooserHtml, codesIn, emptyColsHtml, detectDraftFields, draftableFields, isAiField, isDraftAsk, isEmpty, isLongField, wantsDraftNow, wantsAllAi } from '@/lib/draftCols';
import { REMOTE_MAX_QUESTION, REMOTE_MAX_ROWS, agentHtml, intentCommand, keepLocal, subtaskText, textColumns } from '@/lib/agentRemote';
import { activeWkOf, aiColsOf, aiFieldsOf, ck, displayText, fieldById, optsFor } from '@/lib/cell';
import { groupedRows } from '@/lib/grid';
import type { AgStageItem, AiFieldId, AppState, ChatRec, FieldId, Row, TraceTarget } from '@/types';
import { getState, inBrowser, log, mutate, now, rowsOf, toast } from '@/store';
import { editCell, gridRows } from './grid';
import { goStep } from './flow';

/* ---------- con trỏ ✦ Agent: UI đọc `walk` (đổi `seq` mỗi lần) để cuộn bảng và nháy ô ---------- */
function walk(d: Draft<AppState>, items: (Pick<AgStageItem, 'i' | 'f' | 'off'> & Partial<Pick<AgStageItem, 'to' | 'kind'>>)[], cls: 'aiflash' | 'aiwalk', n: number): void {
  const on = items.filter((x) => !x.off);
  /* cột đang ẩn thì ô không có trên bảng, con trỏ Agent không có chỗ để đi: hiện lại các cột Agent sắp sửa / soạn */
  const shown = [...new Set(on.map((x) => x.f))].filter((f) => d.hidden[f]);
  if (shown.length) {
    shown.forEach((f) => { delete d.hidden[f]; });
    if (cls === 'aiwalk') toast(d, 'Đã hiện cột ' + shown.map((f) => '“' + (fieldById(f)?.name.split(' (')[0] ?? f) + '”').join(', ') + ' để xem Agent sửa', 3200);
  }
  /* `tags`: chữ hiện trên con trỏ ✦ Agent, cùng thứ tự với `list` ("Indo", "Duyệt") */
  d.walk = { list: on.map((x) => [x.i, x.f]), cls, n, seq: (d.walk ? d.walk.seq : 0) + 1, tags: on.map((x) => (x.kind === 'approve' ? 'Duyệt nháp' : x.to ? String(x.to) : '')) };
}

/* ---------- lịch sử trò chuyện ---------- */
/** Lưu cuộc trò chuyện đang mở vào lịch sử (tạo mới nếu chưa có). Gọi sau mỗi câu trả lời. */
function syncChat(d: Draft<AppState>): void {
  if (!d.chatId) d.chatId = 'c' + now().getTime().toString(36) + d.chats.length;
  const id = d.chatId, prev = d.chats.find((x: ChatRec) => x.id === id);
  const rec = toRec(id, now().getTime(), d.askLog, prev);
  if (!rec) return;
  d.chats = upsert(d.chats, rec);
  if (!rec.named && inBrowser()) setTimeout(() => { void nameChat(id); }, 0);   // AI đặt tên sau khi state đã ghi xong
}

/* AI đặt tên cuộc trò chuyện (như ChatGPT): sau câu trả lời đầu, V-LLM đọc tối đa 3 câu hỏi đầu và viết tiêu đề 3–7 chữ.
   Đặt được một lần thì giữ; backend tắt hoặc lỗi thì giữ tiêu đề tạm và thử lại ở câu trả lời sau. Chỉ gửi câu hỏi, không gửi bảng. */
const naming = new Set<string>();
async function nameChat(id: string): Promise<void> {
  const c = getState().chats.find((x) => x.id === id);
  if (!c || c.named || naming.has(id)) return;
  naming.add(id);
  try {
    if (!(await backendReady())) return;
    const r = await agentTitle(c.log.slice(0, 3).map((m) => m.q));
    const t = (r.title || '').trim();
    if (r.source !== 'ai' || !t) return;
    mutate((d) => { const x = d.chats.find((y: ChatRec) => y.id === id); if (x && !x.named) { x.title = t; x.named = true; } }, { track: false });
  } catch { /* giữ tiêu đề tạm */ } finally { naming.delete(id); }
}
const answering = (): boolean => { const L = getState().askLog; return !!L.length && !!L[L.length - 1].busy; };

/** Chat mới: cuộc đang mở đã nằm sẵn trong lịch sử, chỉ cần mở trang trống. Không đổi khi Agent đang trả lời. */
export function chatNew(): void {
  if (answering()) return;
  mutate((d) => { d.askLog = []; d.chatId = ''; d.chatView = 'chat'; d.chatQ = ''; }, { track: false });
}
/** Mở lại một cuộc trong lịch sử để xem và hỏi tiếp. */
export function chatOpen(id: string): void {
  if (answering()) return;
  mutate((d) => {
    const c = d.chats.find((x: ChatRec) => x.id === id); if (!c) return;
    d.askLog = fromRec(c); d.chatId = c.id; d.chatView = 'chat'; d.chatQ = '';
  }, { track: false });
}
/** Xoá một cuộc khỏi lịch sử; nếu là cuộc đang mở thì về trang trống. */
export function chatDelete(id: string): void {
  if (answering()) return;
  mutate((d) => { d.chats = d.chats.filter((x: ChatRec) => x.id !== id); if (d.chatId === id) { d.askLog = []; d.chatId = ''; } }, { track: false });
}
/** Xoá toàn bộ lịch sử; cuộc đang mở cũng về trang trống. Không đổi khi Agent đang trả lời. */
export function chatClear(): void {
  if (answering()) return;
  mutate((d) => { d.chats = []; d.askLog = []; d.chatId = ''; d.chatQ = ''; }, { track: false });
}
/** Bật/tắt màn lịch sử trong khung Trợ lý AI. */
export function chatHistory(on: boolean): void { mutate((d) => { d.chatView = on ? 'history' : 'chat'; if (!on) d.chatQ = ''; }, { track: false }); }
export function chatSearch(q: string): void { mutate((d) => { d.chatQ = q; }, { track: false }); }

/* ---------- hỏi đáp / Agent ---------- */
/** Trí nhớ hội thoại gửi backend: vài câu gần nhất, kèm mã dự án đã nêu hoặc đã được Agent đề xuất sửa, và tóm tắt câu trả lời. */
function memoryOf(s: AppState, n = 8): AgentTurn[] {
  return s.askLog.filter((m) => !m.busy).slice(-n).map((m) => {
    const st = m.stage ? s.stages[m.stage] : undefined;
    const staged = st ? [...new Set(st.items.map((x) => s.allRows[x.i]?.ma).filter((c): c is string => !!c))].slice(0, 20) : [];
    // bỏ dòng nguồn và nút gợi ý hỏi tiếp: chỉ gửi nội dung câu trả lời (chế độ chat đọc lại gần đủ câu trả lời trước)
    const a = m.a.html.replace(/<div class="(?:src|fx-fu)"[^>]*>[\s\S]*?<\/div>/g, ' ').replace(/<\/(?:p|li|div)>/g, '\n').replace(/<[^>]*>/g, ' ')
      .replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n').trim().slice(0, 1500);
    return { q: m.q.slice(0, 600), codes: m.scope?.length ? m.scope : staged, a };
  });
}

function answer(q: string, replaceBusy: boolean, cmd?: string | string[]): string | null {
  const s = getState();
  /* ô đang chọn trên bảng KHÔNG còn là ngữ cảnh cho Trợ lý: câu hỏi chỉ dựa vào chữ người dùng gõ và các câu đã hỏi */
  const ctx = { rows: rowsOf(s), allRows: s.allRows, sel: null, phaseBucket: s.phaseBucket };
  /* V-LLM đã đọc ý định: `cmd` là lệnh chuẩn để chạy đúng chức năng có sẵn (ẩn cột, soạn nháp, duyệt…), khung chat vẫn hiện câu gốc của người dùng */
  const list = cmd === undefined ? [q] : Array.isArray(cmd) ? cmd : [cmd];
  const rs = list.map((c) => askAnswer(c, ctx));
  const res = rs.length === 1 ? rs[0] : { ...rs[0], stagedItems: rs.flatMap((r) => r.stagedItems), html: rs[0].html.replace(/<b>\d+ thay đổi<\/b>/, '<b>' + rs.reduce((n, r) => n + r.stagedItems.length, 0) + ' thay đổi</b>') };
  let id: string | null = null;
  mutate((d) => {
    if (replaceBusy && d.askLog.length && d.askLog[d.askLog.length - 1].busy) d.askLog.pop();
    let a = { html: res.html, act: res.act };
    if (res.stagedItems.length) {
      d.stgSeq++; id = 's' + d.stgSeq;
      d.stages[id] = { q, items: res.stagedItems, st: 'open' };
      walk(d, res.stagedItems, 'aiwalk', 6);
      if (d.view === 'grid') { const x0 = res.stagedItems.find((x) => !x.off); if (x0) { d.sel = { i: x0.i, f: x0.f }; d.scrollSel = true; } } // đưa ô đầu vào khung nhìn để con trỏ Agent tìm thấy
    } else if (/^Đã đổi <b>/.test(res.html)) a = { html: 'Không có gì cần thay đổi.', act: [] }; // sửa trùng giá trị hiện tại
    if (res.hide) { if (res.hide.on) d.hidden[res.hide.f] = true; else delete d.hidden[res.hide.f]; }
    if (res.onlyFix !== undefined) d.onlyFix = res.onlyFix;
    d.askLog.push(id ? { q, a, stage: id } : { q, a });
    syncChat(d);
    if (res.log) log(d, ...res.log);
    log(d, 'Hỏi AI', q, '');
  });
  return id;
}

/** Ghi một lượt hỏi - đáp có sẵn vào cuộc trò chuyện, không gọi AI (vd "đổi sang dạng cột" chỉ đổi cách vẽ ở panel Insight). */
export function askNote(q: string, html: string): void {
  const L = getState().askLog;
  if (!q.trim() || (L.length && L[L.length - 1].busy)) return;
  mutate((d) => { d.askLog.push({ q: q.trim(), a: { html, act: [] } }); syncChat(d); });
}

/** Hỏi ngay (không hiệu ứng gõ). Lệnh sửa bảng chỉ tạo bản xem trước trong `stages`; trả id bản đó, hoặc `null`. */
export function askSubmit(q: string): string | null {
  const t = q.trim();
  if (t && isCustomTemplate()) { askSend(t); return null; }
  return t ? answer(t, false) : null;
}

/** Ô nhập #askIn / chip gợi ý: trên trình duyệt hiện "đang gõ…" 650ms + 8ms/ký tự (tối đa 450ms) rồi mới trả lời. */
export function askSend(q: string): void {
  const t = q.trim(), L = getState().askLog;
  if (!t || (L.length && L[L.length - 1].busy)) return;
  if (!inBrowser() && !isCustomTemplate()) { answer(t, false); return; }
  mutate((d) => { d.askLog.push({ q: t, a: { html: '', act: [] }, busy: true }); });
  void (isCustomTemplate() ? respondTable(t) : respond(t));
}

/* ---------- mẫu riêng (cột bất kỳ): hỏi đáp / đề xuất sửa qua /api/agent/table, không dùng luật PMO tại chỗ ---------- */
const TABLE_MAX_ROWS = 2000;
async function respondTable(q: string): Promise<void> {
  const s = getState(), rows = rowsOf(s), cols = [...FIELDS];
  let html = '', items: AgStageItem[] = [];
  if (ACK.test(q)) html = 'Mình sẵn sàng. Bạn muốn hỏi gì về bảng, hay nhờ mình sửa ô nào?';
  else if (!rows.length) html = 'Bảng đang trống nên mình chưa có dữ liệu để trả lời.';
  else if (rows.length > TABLE_MAX_ROWS) html = 'Bảng có ' + rows.length + ' dòng, Trợ lý chỉ đọc được tối đa ' + TABLE_MAX_ROWS + ' dòng.';
  else if (!(await backendReady())) html = 'Chưa kết nối được V-LLM nên mình chưa đọc được bảng này. Bạn thử lại sau ít phút.';
  else {
    try {
      const res = await agentTable(q.slice(0, 500), cols.map((f) => f.name), rows.map((r) => cols.map((f) => displayText(r, f, s))), memoryOf(s));
      items = tableStageItems(res, rows, cols);
      const v = res.view;
      if (v) mutate((d) => {   // ẩn / hiện cột chỉ đổi cách xem nên làm ngay; cột đầu (ghim) không ẩn
        if (v.showAll) d.hidden = {};
        v.show.forEach((i) => { if (cols[i]) delete d.hidden[cols[i].id]; });
        v.hide.forEach((i) => { if (i > 0 && cols[i]) d.hidden[cols[i].id] = true; });
      });
      html = tableAnswerHtml(res, items.length);
    } catch (e) { html = 'Chưa hỏi được AI: ' + escH(e instanceof Error ? e.message : 'không rõ lỗi') + '. Bảng chưa đổi.'; }
  }
  if (getState().askLog[getState().askLog.length - 1]?.q !== q) return;   // đã đổi bảng / mở cuộc khác trong lúc chờ
  if (items.length) { answerEdit(q, { html, items }); return; }
  mutate((d) => {
    if (d.askLog.length && d.askLog[d.askLog.length - 1].busy) d.askLog.pop();
    d.askLog.push({ q, a: { html, act: [] } });
    syncChat(d);
    log(d, 'Hỏi AI', q, 'Trợ lý mẫu riêng');
  });
}

/* ---------- hỏi đáp qua backend (/api/agent/ask) ---------- */
/** Backend có sẵn sàng trả lời bằng V-LLM không (nhớ kết quả 30 giây để không gọi lại mỗi câu). */
let backend: { at: number; st: AiStatus | null } | null = null;
async function backendReady(): Promise<boolean> {
  if (!backend || Date.now() - backend.at > 30000) backend = { at: Date.now(), st: await aiStatus() };
  const st = backend.st;
  return !!st && st.mode === 'vllm' && st.problems.length === 0;
}

/** Người theo từng vai trò của một dự án (các cột nhóm tổ chức: PO, AI Engineer, AI researcher, MLOps…), để Trợ lý trả lời "ai làm vai gì". */
const TEAM_IDS = ['gdk', 'tp', 'bo', 'po', 'aieng', 'airs', 'mlops', 'swe'] as const;
function teamText(show: (id: string) => string): string {
  return TEAM_IDS.map((id) => { const v = show(id).trim(); return v ? fieldById(id)!.name.split(' (')[0] + ': ' + v : ''; }).filter(Boolean).join('; ');
}

const OTHER_IDS = ['output', 'caitien', 'giatri', 'tt1', 'action', 'nextstep', 'loai', 'link', 'domain', 'market', 'uoctinh'] as const;
/** Các cột còn lại chưa có chỗ riêng trong dòng gửi Trợ lý: để hỏi gì về một dự án cũng có dữ liệu để trả lời. */
function otherCells(show: (id: string) => string): Record<string, string> {
  const out: Record<string, string> = {};
  OTHER_IDS.forEach((id) => { const v = show(id).trim(); if (v) out[fieldById(id)!.name] = v.slice(0, 300); });
  return out;
}

/** Một dòng bảng theo đúng giá trị đang hiển thị; "Tiến độ" dùng cùng quy tắc với câu trả lời tại chỗ. */
function agentRow(r: Row, s: AppState): AgentRow {
  const show = (id: string): string => displayText(r, fieldById(id)!, s) || '';
  return {
    code: r.ma, name: r.viec, group: show('mang'), status: show('tt'), progress: exTT(r, s), risk: r.ai.rui?.text || show('rui'),
    pic: show('pic'), team: teamText(show), cells: otherCells(show), start: show('start'), end: show('end'), pending: aiFieldsOf(s).some((k) => !!r.ai[k] && !r.ai[k]!.ok),
    ...textColumns(show, r.comment, activeWkOf(s)),
    step: show('buoc'), priority: show('prio'), jiraProgress: (r.rawProgress || '').trim(), subtasks: subtaskText(r.subtasks),
  };
}

/** Gửi câu chat cho V-LLM (qua backend) để đọc Ý ĐỊNH: hỏi gì, hay muốn sửa / soạn nháp / duyệt / đổi cách xem bảng. `null` = backend tắt/lỗi, bảng quá lớn → dùng luật tại chỗ. */
async function remoteAsk(q: string): Promise<AgentAnswer | null> {
  const s = getState(), rows = rowsOf(s);
  if (q.length > REMOTE_MAX_QUESTION || !rows.length || rows.length > REMOTE_MAX_ROWS) return null;
  if (!(await backendReady())) return null;
  /* chỉ gửi các câu đã hỏi; ô đang chọn trên bảng không được tự thêm vào ngữ cảnh */
  const history = memoryOf(s);
  const wk = activeWkOf(s), week = (s.weeks?.find((w) => w.k === wk) ?? WEEKS.find((w) => w.k === wk))?.name ?? '';
  try { return await agentAsk(q, rows.map((r) => agentRow(r, s)), history, editFields(), week); } catch { return null; }
}

/** Nạp sẵn embeddings cho bảng khi mở Trợ lý, để câu hỏi đầu tiên không phải chờ. Chạy ngầm, lỗi thì bỏ qua (câu hỏi tự nạp lúc cần); nội dung bảng không đổi thì không gửi lại. */
let warmed = '';
export async function warmAgent(): Promise<void> {
  const s = getState(), rows = rowsOf(s);
  if (isCustomTemplate() || !rows.length || rows.length > REMOTE_MAX_ROWS) return;
  try {
    if (!(await backendReady())) return;
    const send = rows.map((r) => agentRow(r, s));
    const sig = JSON.stringify(send);
    let h = 5381;
    for (let i = 0; i < sig.length; i++) h = ((h << 5) + h + sig.charCodeAt(i)) | 0;
    const key = `${send.length}:${sig.length}:${h}`;
    if (key === warmed) return;
    warmed = key;
    const res = await agentWarm(send);
    if (!res.ok) warmed = '';
  } catch { warmed = ''; }
}

/** Lệnh sửa bảng: nhờ V-LLM đọc ý, chỉ đề xuất; kết quả thành bản xem trước. `null` = V-LLM lỗi. */
interface RemoteEdit { html: string; items: AgStageItem[] }
async function remoteEdit(q: string): Promise<RemoteEdit | null> {
  const s = getState(), rows = rowsOf(s);
  if (!rows.length || rows.length > REMOTE_MAX_ROWS) return null;
  try {
    const res = await agentEdit(q, editRows(rows, s), editFields(), memoryOf(s));
    const items = toStageItems(res, rows);
    return { html: editHtml(res, items.length), items };
  } catch { return null; }
}

/** Hiện câu trả lời lệnh sửa do V-LLM đọc ý: có đề xuất thì tạo bản xem trước như lệnh sửa tại chỗ. */
function answerEdit(q: string, e: RemoteEdit): void {
  mutate((d) => {
    if (d.askLog.length && d.askLog[d.askLog.length - 1].busy) d.askLog.pop();
    let id: string | null = null;
    if (e.items.length) {
      d.stgSeq++; id = 's' + d.stgSeq;
      d.stages[id] = { q, items: e.items, st: 'open' };
      walk(d, e.items, 'aiwalk', 6);
      if (d.view === 'grid') { const x0 = e.items[0]; d.sel = { i: x0.i, f: x0.f }; d.scrollSel = true; }
    }
    const a = { html: e.html, act: [] };
    d.askLog.push(id ? { q, a, stage: id } : { q, a });
    syncChat(d);
    log(d, 'Hỏi AI', q, 'V-LLM đọc ý lệnh sửa · ' + e.items.length + ' đề xuất');
  });
}

type Decision =
  | { kind: 'html'; html: string; scope: string[] }
  | { kind: 'edit'; edit: RemoteEdit }
  | { kind: 'local'; cmd: string | string[] }
  | { kind: 'say'; html: string }
  | { kind: 'draft'; fields: string[]; codes: string[] }
  | { kind: 'export' }
  | { kind: 'undo' }
  | { kind: 'fallback' };

const EDIT_DOWN = 'Mình hiểu đây là lệnh sửa bảng nhưng chưa đọc được ý vì V-LLM đang lỗi, nên mình chưa sửa gì. Bạn thử lại sau ít phút, hoặc gõ theo mẫu: <i>Đổi Note "Chờ họp" cho các dự án chậm tiến độ</i> hoặc <i>Đổi Tiến độ của I.A.3.1, I.A.4.1 thành Chậm tiến độ</i>.';

/** V-LLM đọc ý định trước, rồi gọi đúng chức năng. Không đoán ý bằng từ khóa khi V-LLM đang chạy. */
/** Câu chỉ xác nhận ("ok", "đồng ý"…): không có việc mới để làm. */
const ACK = /^(ok|oke|okay|ok nhé|được|đồng ý|ừ|ừm|vâng|dạ|cảm ơn|thanks?)[\s.!]*$/i;
async function decide(q: string): Promise<Decision> {
  const res = await remoteAsk(q);
  if (!res) return { kind: 'fallback' };
  if (res.intent === 'edit') {
    const edit = await remoteEdit(q);
    return edit ? { kind: 'edit', edit } : { kind: 'say', html: EDIT_DOWN };
  }
  if (res.intent === 'draft') return { kind: 'draft', fields: res.draft?.fields ?? [], codes: res.target ?? [] };
  if (res.intent === 'export') return { kind: 'export' };
  if (res.intent === 'undo') return { kind: 'undo' };
  if (res.intent === 'view' || res.intent === 'approve') {
    const cmd = intentCommand(res);
    return cmd ? { kind: 'local', cmd } : { kind: 'say', html: 'Mình hiểu bạn muốn đổi cách xem bảng nhưng chưa rõ cột nào. Bạn nói tên hoặc ký hiệu cột nhé, ví dụ: <i>Ẩn cột Note</i>.' };
  }
  return { kind: 'html', html: agentHtml(res, rowsOf(getState()), true), scope: res.scope ?? [] };
}

const weekNameOf = (s: ReturnType<typeof getState>): string => { const wk = activeWkOf(s); return (s.weeks?.find((w) => w.k === wk) ?? WEEKS.find((w) => w.k === wk))?.name ?? ''; };

/** Hiện câu trả lời sau tối thiểu 650ms + 8ms/ký tự (như hiệu ứng gõ cũ); backend tắt/lỗi thì rơi về luật tại chỗ. */
async function respond(q: string): Promise<void> {
  const t0 = Date.now(), min = 650 + Math.min(q.length * 8, 450);
  /* "Soạn nháp cột Mức độ rủi ro còn trống": đi thẳng vào bước soạn (bản xem trước để duyệt), không gửi V-LLM trả lời bằng chữ */
  const d0: Decision = ACK.test(q.trim()) ? { kind: 'say', html: 'Mình sẵn sàng. Bạn muốn hỏi số liệu, hay nhờ mình sửa/soạn nháp ô nào trong bảng?' }
    : asksEmptyCols(q) ? { kind: 'say', html: emptyColsHtml(rowsOf(getState()), getState(), weekNameOf(getState()), q) }   /* "cột nào còn trống": đếm ô trống từng cột ngay trên bảng đang mở */
    : wantsDraftNow(q, getState()) ? { kind: 'draft', fields: [], codes: [] } : await decide(q);
  const wait = min - (Date.now() - t0);
  if (wait > 0) await new Promise((res) => setTimeout(res, wait));
  const say = (html: string): void => mutate((d) => {
    if (d.askLog.length && d.askLog[d.askLog.length - 1].busy) d.askLog.pop();
    d.askLog.push({ q, a: { html, act: [] } });
    syncChat(d);
  });
  if (d0.kind === 'edit') { answerEdit(q, d0.edit); return; }
  if (d0.kind === 'local') { answer(q, true, d0.cmd); return; }
  if (d0.kind === 'say') { say(d0.html); return; }
  if (d0.kind === 'export') {
    say('Mình mở bước <b>Chốt &amp; xuất</b>. Bạn kiểm tra lại rồi tự bấm <b>Xuất file</b>; mình không tự chốt hay xuất báo cáo.');
    goStep(4); return;
  }
  if (d0.kind === 'undo') {
    say(getState().undoStack.length
      ? 'Mình không tự hoàn tác. Bạn bấm <b>Ctrl+Z</b> để hoàn tác thay đổi gần nhất (Ctrl+Y để làm lại).'
      : 'Chưa có thay đổi nào trên bảng để hoàn tác.');
    return;
  }
  if (d0.kind === 'draft') { await draftFlow(q, d0.fields, d0.codes); return; }
  if (d0.kind === 'html') {
    mutate((d) => {
      if (d.askLog.length && d.askLog[d.askLog.length - 1].busy) d.askLog.pop();
      d.askLog.push({ q, a: { html: d0.html, act: [] }, scope: d0.scope });
      syncChat(d);
      log(d, 'Hỏi AI', q, 'V-LLM qua backend');
    });
    return;
  }
  /* V-LLM không dùng được: luật từ khóa tại chỗ (câu sửa viết tự nhiên thì nói rõ là chưa đọc được) */
  if (isDraftAsk(q)) { await draftFlow(q, [], []); return; }   // nhờ soạn: cột AI vẫn soạn được theo luật tại chỗ
  if (!keepLocal(q) && looksLikeEdit(q)) { say(EDIT_DOWN); return; }
  answer(q, true);
}

/* ---------- bản xem trước ---------- */
export function stgToggle(id: string, k: number): void {
  mutate((d) => { const x = d.stages[id]?.items[k]; if (x) x.off = !x.off; });
}
export function stgMore(id: string): void { mutate((d) => { const S = d.stages[id]; if (S) S.more = true; }); }
export function stgDrop(id: string): void {
  mutate((d) => {
    const S = d.stages[id]; if (!S || S.st !== 'open') return;
    S.st = 'dropped';
    log(d, 'Bỏ đề xuất của Agent', S.items.length + ' thay đổi', S.q);
  });
}
/** Áp dụng các dòng đang tick, trong MỘT bước hoàn tác; sửa qua cùng đường ghi với sửa tay. */
export function stgApply(id: string): void {
  mutate((d) => {
    const S = d.stages[id]; if (!S || S.st !== 'open') return;
    let n = 0;
    S.items.forEach((x) => {
      if (x.off) return;
      if (x.kind === 'approve') { const a = d.allRows[x.i].ai[x.f as AiFieldId]; if (a && !a.ok) { a.ok = true; n++; } }
      else if (x.kind === 'draft') { if (!x.st && writeDraft(d, x, x.to)) n++; }
      else if (editCell(d, x.i, x.f, x.to)) n++;
    });
    S.st = 'applied'; S.n = n;
    log(d, 'Áp dụng đề xuất của Agent', n + ' ô', S.q);
    toast(d, 'Đã áp dụng ' + n + ' thay đổi');
    walk(d, S.items, 'aiflash', 6);
  });
}
/** "Xem trên bảng" sau khi áp dụng. */
export function stgShow(id: string): void {
  mutate((d) => {
    const S = d.stages[id]; if (!S) return;
    const x0 = S.items.find((x) => !x.off);
    if (x0) { d.view = 'grid'; d.sel = { i: x0.i, f: x0.f }; d.range = null; d.scrollSel = true; }
    walk(d, S.items, 'aiflash', 6);
  });
}
/** Bấm một dòng của bản xem trước: bảng đi tới ô đó. */
export function stgGo(i: number, f: FieldId): void { mutate((d) => walk(d, [{ i, f }], 'aiwalk', 1)); }

/* ---------- Gọi AI soạn các ô trống ---------- */
function writeDrafts(d: Draft<AppState>, remote?: RemoteDrafts): void {
  const rows = rowsOf(d), local = aiDrafts(rows, d);
  const m = remote ? mergeRemote(local, remote) : null, L = m ? m.cells : local;
  L.forEach((x) => { d.allRows[x.i].ai[x.f] = x.d; });
  const failed = remote ? Object.keys(remote.errors).length : 0, c = aiColsOf(d);
  log(d, 'Gọi AI đọc Progress Report', rows.length + ' dòng',
    (remote ? 'V-LLM ' + remote.model + ' · ' + m!.fromAi + ' ô do AI soạn (' + c[0] + ', ' + c[2] + '), ' + m!.byRule + ' ô theo luật từ Progress Report' + (failed ? ', ' + failed + ' dòng AI lỗi nên dùng nháp theo luật' : '')
      : 'Theo luật tại chỗ · ' + L.length + ' ô nháp (' + c.join(', ') + ')') + ', chờ duyệt từng ô');
  d.modal = L.length ? 'aiDone' : null;
  if (!L.length) toast(d, 'Mọi ô đã có nội dung — không có gì để soạn thêm');
  else if (failed) toast(d, 'AI lỗi ở ' + failed + ' dòng, các dòng đó dùng nháp theo luật');
}

/** Gọi backend soạn nháp cho các dòng còn thiếu ô AC hoặc AT. Trả `null` khi backend tắt/chưa sẵn sàng hoặc không có dòng nào cần AI (dùng bản theo luật). */
async function remoteDrafts(only?: Row[]): Promise<RemoteDrafts | null> {
  const s = getState(), rows = only ?? rowsOf(s);
  if (!rows.length || !(await backendReady())) return null;
  const need = new Set(aiDrafts(rows, s).filter((x) => x.f === 'rui' || x.f.endsWith('vd')).map((x) => x.i));
  const send = rows.filter((r) => need.has(r.i));
  if (!send.length) return null;
  const show = (r: Row) => (id: string): string => displayText(r, fieldById(id)!, s) || '';
  const out: RemoteDrafts = { drafts: {}, errors: {}, model: '' };
  mutate((d) => { d.aiRun = { n: 0, total: send.length }; }, { track: false });
  for (let k = 0; k < send.length; k += DRAFT_CHUNK) {
    const part = send.slice(k, k + DRAFT_CHUNK);
    try {
      const res = await draftRemote(part.map((r) => draftRequestRow(r, show(r), isLate(r, s), s)));
      Object.assign(out.drafts, res.drafts); Object.assign(out.errors, res.errors); out.model = res.model || out.model;
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Lỗi gọi AI';
      part.forEach((r) => { out.errors[String(r.i)] = msg; });
    }
    mutate((d) => { if (d.aiRun) d.aiRun.n = Math.min(d.aiRun.total, k + part.length); }, { track: false });
  }
  if (!Object.keys(out.drafts).length) return null;  // cả lô lỗi: dùng bản theo luật, không báo AI đã soạn
  return out;
}

/** Thanh tiến trình giả khi không gọi được backend, rồi ghi nháp theo luật. */
function animateLocal(): void {
  const total = rowsOf(getState()).length;
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { mutate((d) => { d.aiRun = null; writeDrafts(d); }); return; }
  mutate((d) => { d.aiRun = { n: 0, total }; d.modal = null; }, { track: false });
  const tick = (): void => {
    const R = getState().aiRun; if (!R) return;
    const n = Math.min(R.total, R.n + Math.ceil(R.total / 7));
    mutate((d) => { if (d.aiRun) d.aiRun.n = n; }, { track: false });
    if (n >= R.total) { setTimeout(() => mutate((d) => { d.aiRun = null; writeDrafts(d); }), 260); return; }
    setTimeout(tick, 230);
  };
  setTimeout(tick, 200);
}

/** Nút "✦ Nhờ AI soạn các ô trống": backend sẵn sàng thì V-LLM soạn AC và AT (AS lấy theo luật từ Progress Report), không thì chạy bản theo luật tại chỗ.
    Mọi nháp chờ duyệt từng ô. */
export function aiStart(): void {
  const s = getState();
  if (isCustomTemplate()) return;   // soạn nháp theo Progress Report chỉ có ở báo cáo PMO
  if (!inBrowser()) { mutate((d) => writeDrafts(d)); return; }
  if (s.aiRun) return;
  mutate((d) => { d.aiRun = { n: 0, total: rowsOf(s).length }; d.modal = null; }, { track: false });
  void remoteDrafts().then((remote) => {
    if (remote) mutate((d) => { d.aiRun = null; writeDrafts(d, remote); });
    else animateLocal();
  });
}

/* ---------- "Nhờ AI soạn" theo đúng cột: bản xem trước trong chat, duyệt từng ô ---------- */
const escH = (t: string): string => t.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
const fname = (f: FieldId): string => fieldById(f)!.name.split(' (')[0];

/** Ghi một nháp đã duyệt: cột AI lưu vào `row.ai` (đã duyệt), cột khác ghi thẳng vào ô qua cùng đường sửa tay. */
function writeDraft(d: Draft<AppState>, x: AgStageItem, text: string): boolean {
  const t = text.trim(); if (!t) return false;
  if (isAiField(x.f, d)) {
    d.allRows[x.i].ai[x.f as AiFieldId] = { text: t, why: x.why || 'AI soạn', src: x.src || '', ok: true };
    d.touched[ck(x.i, x.f)] = 1;
    return true;
  }
  return editCell(d, x.i, x.f, t);
}

/** Câu nhờ soạn → cột cần soạn → nháp (cột AI: V-LLM + luật tại chỗ; cột khác: V-LLM qua /api/ai/draft-col) → bản xem trước trong chat.
    Chưa rõ cột thì hỏi lại bằng danh sách cột kèm số ô trống. Không ghi gì vào bảng cho tới khi người dùng duyệt. */
async function draftFlow(q: string, srvFields: string[], srvCodes: string[]): Promise<void> {
  const s = getState(), all = rowsOf(s), ok = new Set(draftableFields(s).map((f) => f.id as string));
  let fields = detectDraftFields(q, s);
  if (!fields.length) fields = srvFields.filter((id) => ok.has(id)) as FieldId[];
  if (!fields.length && wantsAllAi(q)) fields = [...aiFieldsOf(s)];
  const codes = (srvCodes.length ? srvCodes : codesIn(q, all)).filter((c) => all.some((r) => r.ma === c));
  const rows = codes.length ? all.filter((r) => codes.includes(r.ma)) : all;
  const wk = activeWkOf(s), week = (s.weeks?.find((w) => w.k === wk) ?? WEEKS.find((w) => w.k === wk))?.name ?? '';
  const post = (html: string, items: AgStageItem[] = []): void => mutate((d) => {
    if (d.askLog.length && d.askLog[d.askLog.length - 1].busy) d.askLog.pop();
    let id: string | null = null;
    if (items.length) {
      d.stgSeq++; id = 's' + d.stgSeq;
      d.stages[id] = { q, items, st: 'open', draft: { mode: items.some((x) => isLongField(x.f, d) || x.to.length > 90) ? 'card' : 'list', cur: 0 } };
      walk(d, items, 'aiwalk', 6);
    }
    const a = { html, act: [] };
    d.askLog.push(id ? { q, a, stage: id } : { q, a });
    syncChat(d);
    log(d, 'Nhờ AI soạn', q, items.length + ' nháp chờ duyệt');
  });
  if (!fields.length) { post(chooserHtml(rows, s, week, codes)); return; }

  const items: AgStageItem[] = [], notes: string[] = [], per: string[] = [];
  const empties = new Map(fields.map((f) => [f, rows.filter((r) => isEmpty(r, f, s))]));
  /* 3 cột AI: nháp theo luật tại chỗ, V-LLM thay cho Mức độ rủi ro và Vấn đề khi backend sẵn sàng */
  const aiF = fields.filter((f) => isAiField(f, s));
  if (aiF.length) {
    const need = rows.filter((r) => aiF.some((f) => empties.get(f)!.includes(r)));
    let cells = aiDrafts(need, s).filter((x) => aiF.includes(x.f));
    if (need.length && aiF.some((f) => f === 'rui' || f.endsWith('vd'))) {
      const remote = await remoteDrafts(need);
      mutate((d) => { d.aiRun = null; }, { track: false });
      if (remote) cells = mergeRemote(cells, remote).cells;
    }
    cells.forEach((x) => items.push({ i: x.i, f: x.f, from: '', to: x.d.text, kind: 'draft', why: x.d.why, src: x.d.src }));
  }
  /* cột khác: V-LLM soạn qua backend; không có backend thì nói rõ */
  const other = fields.filter((f) => !isAiField(f, s) && empties.get(f)!.length);
  if (other.length && !(await backendReady())) notes.push('Soạn cột ' + other.map(fname).join(', ') + ' cần V-LLM; hiện chưa kết nối được nên mình chưa soạn.');
  else {
    for (const f of other) {
      const fd = fieldById(f)!, list = empties.get(f)!;
      let failed = 0;
      for (let k = 0; k < list.length; k += 40) {
        const part = list.slice(k, k + 40);
        try {
          const res = await draftColumn({ id: f, name: fd.name, options: [...(optsFor(fd) || [])] }, part.map((r) => agentRow(r, getState())), week);
          if (res.loi) { notes.push(escH(res.loi)); break; }
          failed += Object.keys(res.errors || {}).length;
          part.forEach((r) => { const x = res.drafts[r.ma]; if (x?.text) items.push({ i: r.i, f, from: '', to: x.text, kind: 'draft', why: x.why || '' }); });
        } catch (e) { failed += part.length; if (k === 0) notes.push('AI lỗi khi soạn cột ' + escH(fname(f)) + ': ' + escH(e instanceof Error ? e.message : 'không rõ lỗi')); }
      }
      if (failed) notes.push(failed + ' dự án ở cột ' + escH(fname(f)) + ' AI chưa soạn được.');
    }
  }
  const order = new Map(rows.map((r, k) => [r.i, k]));
  items.sort((a, b) => (order.get(a.i) ?? 0) - (order.get(b.i) ?? 0) || fields.indexOf(a.f) - fields.indexOf(b.f));
  fields.forEach((f) => {
    const n = items.filter((x) => x.f === f).length, e = empties.get(f)!.length;
    per.push('<li><b>' + escH(fname(f)) + '</b>: ' + (e ? n + ' nháp cho ' + e + '/' + rows.length + ' ô trống' + (n < e ? ' (' + (e - n) + ' dự án không đủ thông tin nên để trống)' : '') : 'không còn ô trống') + '</li>');
  });
  const head = items.length
    ? '<p class="lead">Đã soạn <b>' + items.length + ' nháp</b> cho ' + fields.map((f) => '<b>' + escH(fname(f)) + '</b>').join(', ') + (codes.length ? ' của ' + escH(codes.join(', ')) : '') + '. Bảng chưa đổi cho tới khi bạn duyệt.</p>'
    : '<p class="lead">Chưa có nháp nào để duyệt cho ' + fields.map((f) => '<b>' + escH(fname(f)) + '</b>').join(', ') + '.</p>';
  post(head + '<ul class="bl">' + per.join('') + '</ul>' + notes.map((n) => '<div class="ins"><span aria-hidden="true">✦</span><p>' + n + '</p></div>').join(''), items);
}

/** Gọi thẳng luồng "nhờ AI soạn" (không qua bước đọc ý): dùng cho kiểm thử và các nút gợi ý. */
export const aiDraftCols = (q: string, fields: string[] = [], codes: string[] = []): Promise<void> => draftFlow(q, fields, codes);

/** Bản xem trước của nháp: còn ô chưa xử lý thì để mở; hết thì ghi số ô đã duyệt. */
function settle(S: { items: AgStageItem[]; st: string; n?: number }): void {
  if (S.items.some((x) => !x.st)) return;
  const n = S.items.filter((x) => x.st === 'ok').length;
  S.st = n ? 'applied' : 'dropped'; S.n = n;
}
/** Duyệt (ok = true, ghi `text` nếu người dùng đã sửa) hoặc bỏ một nháp; thẻ lần lượt chuyển sang nháp kế. */
export function dfOne(id: string, k: number, ok: boolean, text?: string): void {
  mutate((d) => {
    const S = d.stages[id], x = S?.items[k]; if (!S || !x || x.st || S.st !== 'open') return;
    if (ok) { const t = text ?? x.to; if (!writeDraft(d, x, t)) return; x.to = t.trim(); x.st = 'ok'; walk(d, [x], 'aiflash', 1); log(d, 'Duyệt nháp AI', d.allRows[x.i].ma + ' · ' + fieldById(x.f)!.col, x.to); }
    else { x.st = 'no'; }
    if (S.draft) { const nx = S.items.findIndex((y, j) => j > k && !y.st); S.draft.cur = nx >= 0 ? nx : Math.max(0, S.items.findIndex((y) => !y.st)); }
    settle(S);
  });
}
/** Duyệt (hoặc bỏ) mọi nháp còn lại đang được chọn, trong MỘT bước hoàn tác. */
export function dfAll(id: string, ok: boolean): void {
  mutate((d) => {
    const S = d.stages[id]; if (!S || S.st !== 'open') return;
    let n = 0;
    S.items.forEach((x) => {
      if (x.st) return;
      if (!ok) { x.st = 'no'; return; }
      if (x.off) return;
      if (writeDraft(d, x, x.to)) { x.st = 'ok'; n++; }
    });
    if (ok) { toast(d, 'Đã duyệt ' + n + ' nháp'); log(d, 'Duyệt nháp AI', n + ' ô', S.q); walk(d, S.items.filter((x) => x.st === 'ok'), 'aiflash', 6); }
    settle(S);
  });
}
/** Đổi cách duyệt: danh sách ↔ thẻ lần lượt. */
export function dfMode(id: string, mode: 'list' | 'card'): void {
  mutate((d) => { const S = d.stages[id]; if (S?.draft) S.draft.mode = mode; }, { track: false });
}

/* ---------- khung "AI soạn nháp" ---------- */
const trTarget = (s: AppState): TraceTarget | null =>
  s.sel && (aiFieldsOf(s) as readonly string[]).includes(s.sel.f) && s.allRows[s.sel.i] ? { i: s.sel.i, f: s.sel.f } : s.trace;

/** Các ô nháp AI chờ duyệt (`i|f`) theo thứ tự nhóm → dòng → cột. */
export function pendingList(s: AppState): string[] {
  const out: string[] = [], rows = rowsOf(s);
  groupedRows(s.groups, rows).forEach(({ gr }) => gr.forEach((r) => {
    aiFieldsOf(s).forEach((fid) => { const a = r.ai[fid]; if (a && !a.ok) out.push(ck(r.i, fid)); });
  }));
  return out;
}

function trSet(d: Draft<AppState>, t: TraceTarget, text: string, ok: boolean): void {
  const r = d.allRows[t.i], k = t.f as AiFieldId, a = r.ai[k];
  r.ai[k] = { text, why: (a && a.why) || 'Progress Report', src: (a && a.src) || '', ok };
}
/** Sửa nháp trong khung trace (ô đang chọn nếu là ô AI, không thì ô đang mở). */
function withTarget(fn: (d: Draft<AppState>, t: TraceTarget, where: string) => void): void {
  const t = trTarget(getState()); if (!t) return;
  mutate((d) => fn(d, t, d.allRows[t.i].ma + ' · ' + fieldById(t.f)!.col));
}

export function trOpen(i: number, f: FieldId): void {
  mutate((d) => { d.trace = { i, f }; d.sel = { i, f }; d.panel = 'aitrace'; d.trEdit = null; d.view = 'grid'; d.scrollSel = true; });
}
export function trClose(): void { mutate((d) => { d.panel = null; d.trace = null; d.trEdit = null; }); }
export function trReqToggle(): void { mutate((d) => { d.trReq = !d.trReq; }); }

/** Ngắn hơn / Mặc định / Chi tiết hơn (và "Nhờ AI soạn"): nháp mới chờ duyệt, trên trình duyệt sau 750ms. */
export function trVar(v: TrVariant): void {
  const t = trTarget(getState()); if (!t) return;
  const key = ck(t.i, t.f);
  const run = (): void => mutate((d) => {
    d.trVar[key] = v;
    trSet(d, t, trText(trDraft(t.f as AiFieldId, v, trInputs(d.allRows[t.i], d))), false);
    d.trBusy = null;
    log(d, 'AI soạn lại nháp', d.allRows[t.i].ma + ' · ' + fieldById(t.f)!.col, v === 'short' ? 'Ngắn hơn' : v === 'detail' ? 'Chi tiết hơn' : 'Mặc định');
  });
  if (!inBrowser()) return run();
  mutate((d) => { d.trBusy = key; d.trEdit = null; });
  setTimeout(run, 750);
}
/** Chọn mức rủi ro (cột AC) = duyệt luôn. */
export function trLv(v: string): void {
  withTarget((d, t, where) => { trSet(d, t, v, true); d.touched[ck(t.i, t.f)] = 1; log(d, 'Duyệt nháp AI', where.split(' · ')[0] + ' · AC', v); });
}
export function trOk(): void {
  withTarget((d, t, where) => {
    const a = d.allRows[t.i].ai[t.f as AiFieldId]; if (!a) return;
    a.ok = true;
    log(d, 'Duyệt nháp AI', where, 'Duyệt trong khung AI soạn nháp');
    toast(d, 'Đã duyệt ' + where);
  });
}
export function trEdit(): void { const t = trTarget(getState()); if (t) mutate((d) => { d.trEdit = ck(t.i, t.f); }); }
export function trEditNo(): void { mutate((d) => { d.trEdit = null; }); }
/** Lưu chữ sửa tay trong khung trace = duyệt. */
export function trEditOk(text: string): void {
  withTarget((d, t, where) => {
    const v = text.trim();
    if (v) { trSet(d, t, v, true); d.touched[ck(t.i, t.f)] = 1; }
    d.trEdit = null;
    log(d, 'Sửa nháp AI', where, 'Sửa tay rồi duyệt');
  });
}
export function trDrop(): void {
  withTarget((d, t, where) => { delete d.allRows[t.i].ai[t.f as AiFieldId]; log(d, 'Bỏ nháp AI', where, 'Ô để trống'); });
}
/** "Ô nháp kế ›". */
export function trNext(): void {
  const L = pendingList(getState());
  if (!L.length) { mutate((d) => toast(d, 'Không còn ô nháp nào chờ duyệt')); return; }
  const [i, f] = L[0].split('|');
  trOpen(+i, f as FieldId);
}

/** "Duyệt từng ô" (thanh tick dòng, vùng đang chọn): bật chế độ duyệt các nháp AI, chỉ trong `keys` (`i|f`) nếu có.
    Task 8 vẽ thanh duyệt từ `state.review`. */
export function startReview(keys?: string[]): void {
  const s = getState(), all = pendingList(s), list = keys ? all.filter((k) => keys.includes(k)) : all;
  mutate((d) => {
    if (!list.length) return toast(d, all.length ? 'Không có nháp nào trong vùng chọn' : 'Chưa có nháp chờ duyệt — bấm “Nhờ AI soạn” trước');
    d.view = 'grid'; d.panel = null; d.modal = null; d.menu = null;
    d.onlyFix = false; d.search = ''; d.collapsed = {};
    aiFieldsOf(d).forEach((f) => { delete d.hidden[f]; });
    d.review = { list: list.map((k) => { const [i, f] = k.split('|'); return { i: +i, f: f as FieldId }; }), pos: 0, done: 0 };
  });
}

/* ---------- thẻ "Duyệt nháp AI · k/n" trên lớp Spotlight (prototype reviewMove/reviewApprove/reviewDrop L5830-5855) ---------- */
const pendingN = (d: Draft<AppState>): number => rowsOf(d).reduce((n, r) => n + aiFieldsOf(d).filter((k) => r.ai[k] && !r.ai[k]!.ok).length, 0);
function rvMove(d: Draft<AppState>, step: number): void {
  const rv = d.review; if (!rv) return;
  const np = rv.pos + step;
  if (np < 0) return;
  if (np >= rv.list.length) {
    d.review = null;
    log(d, 'Duyệt nội dung AI', rv.done + ' ô', 'Duyệt từng ô trong chế độ tập trung');
    const left = pendingN(d);
    return toast(d, left ? 'Đã đi hết danh sách · còn ' + left + ' ô chưa duyệt' : 'Đã duyệt hết nháp AI');
  }
  rv.pos = np; d.sel = null;
}
export function reviewMove(step: 1 | -1): void { mutate((d) => rvMove(d, step)); }
/** "Duyệt & tiếp →" / Enter: lưu chữ đã sửa (hoặc mức rủi ro đang chọn) rồi sang ô kế. */
export function reviewApprove(text?: string): void {
  mutate((d) => {
    const it = d.review && d.review.list[d.review.pos], a = it && d.allRows[it.i].ai[it.f as AiFieldId];
    if (a) {
      const v = (text ?? a.text).trim();
      if (v && v !== a.text) a.text = v;
      if (!a.ok) { a.ok = true; d.review!.done++; }
    }
    rvMove(d, 1);
  });
}
export function reviewDrop(): void {
  mutate((d) => {
    const it = d.review && d.review.list[d.review.pos]; if (!it) return;
    const f = fieldById(it.f)!;
    delete d.allRows[it.i].ai[it.f as AiFieldId];
    log(d, 'Bỏ nháp AI', d.allRows[it.i].ma + ' · ' + f.col + ' ' + f.name, 'Ô để trống, có thể tự gõ sau');
    rvMove(d, 1);
  });
}
export function reviewExit(): void { mutate((d) => { d.review = null; }); }
/** "AI soạn ra sao?": thoát duyệt, mở khung AI soạn nháp cho ô đang duyệt. */
export function reviewTrace(): void {
  const rv = getState().review, it = rv && rv.list[rv.pos];
  reviewExit();
  if (it) trOpen(it.i, it.f);
}

/* ---------- nút trong câu trả lời / modal "AI đã soạn xong" ---------- */
let goSeq = 0;
/** Mã DA trong câu trả lời (`data-act="exGo"`): tới dự án trên bảng (hoặc thẻ), cuộn vào giữa màn hình và nháy nổi bật.
 *  Dòng đang bị gập nhóm hay bị lọc che thì mở ra / bỏ lọc trước, để luôn thấy được dự án. */
export function exGo(i: number): void {
  mutate((d) => {
    d.view = 'grid'; d.sel = { i, f: 'ma' }; d.range = null;
    const r = d.allRows[i]; if (!r) return;
    let msg = '';
    if (d.collapsed[r.g]) d.collapsed[r.g] = false;
    if (!gridRows(d).some((x) => x.i === i)) { d.search = ''; d.onlyFix = false; d.colFilter = {}; d.find.filter = false; msg = 'Đã bỏ bộ lọc để hiện dự án ' + r.ma; }
    d.goHit = { i, n: ++goSeq };
    if (msg) toast(d, msg);
  });
}
/** "Duyệt theo dự án trên bảng". */
export function byProject(): void {
  mutate((d) => {
    d.modal = null; d.view = 'grid'; d.onlyFix = false; d.panel = null;
    aiFieldsOf(d).forEach((f) => { delete d.hidden[f]; });
    toast(d, 'Tick ô bên trái mỗi dự án (hoặc ô trên cùng để chọn tất cả), rồi bấm “Duyệt … ô của … dự án”');
  });
}
