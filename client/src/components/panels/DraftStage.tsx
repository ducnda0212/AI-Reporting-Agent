/* Bản xem trước của "Nhờ AI soạn" (phương án B → A / C đã chốt 30/11):
   - list: cột ngắn (Mức độ rủi ro, Action, Domain…): mỗi dự án một dòng, ✓ duyệt / ✕ bỏ từng dòng, hoặc chọn rồi "Duyệt N đã chọn".
   - card: cột chữ dài (Kế hoạch tuần sau, Vấn đề & rủi ro, Note…): một dự án mỗi lần, sửa được nháp trước khi duyệt, kèm AI dựa vào đâu.
   Duyệt mới ghi vào bảng (cột AI vào ô AI đã duyệt, cột khác qua cùng đường sửa tay). Không có gì tự ghi. */
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { fieldById } from '@/lib/cell';
import { dfAll, dfMode, dfOne, stgGo, stgShow, stgToggle } from '@/store/actions/ai';
import type { AgStage, AppState } from '@/types';
import '@/styles/draft-stage.css';

const short = (name: string): string => name.split(' (')[0];
const tone = (v: string): string => (/^cao$/i.test(v) ? ' h' : /^trung/i.test(v) ? ' m' : /^th[aấ]p$/i.test(v) ? ' l' : '');

export function DraftStage({ id, S, s }: { id: string; S: AgStage; s: AppState }): JSX.Element {
  const items = S.items, left = items.filter((x) => !x.st), okN = items.filter((x) => x.st === 'ok').length;
  const fields = items.map((x) => x.f).filter((v, i, A) => A.indexOf(v) === i), many = fields.length > 1;
  const label = fields.map((f) => short(fieldById(f)!.name)).join(', ');
  const [txt, setTxt] = useState<Record<number, string>>({});
  const box = useRef<HTMLTextAreaElement>(null);
  const mode = S.draft?.mode ?? 'list';
  const k = (() => { const c = S.draft?.cur ?? 0; return items[c] && !items[c].st ? c : items.findIndex((x) => !x.st); })();
  useEffect(() => { if (mode === 'card' && k >= 0) box.current?.focus({ preventScroll: true }); }, [mode, k]);

  if (S.st !== 'open' || !left.length) {
    return (
      <div className="dfs done" role="status">
        <b>{okN ? '✓ Đã duyệt ' + okN + ' nháp' + (items.length - okN ? ', bỏ ' + (items.length - okN) : '') : 'Đã bỏ các nháp'}</b>
        {okN > 0 && <button type="button" className="alink" onClick={() => stgShow(id)}>Xem trên bảng</button>}
      </div>
    );
  }
  const head = (
    <div className="dfs-h">
      <span><span aria-hidden="true">✦</span> Nháp · {label}</span>
      <span>{left.length} chờ duyệt{okN ? ' · ' + okN + ' đã duyệt' : ''}</span>
      <button type="button" className="dfs-sw" onClick={() => dfMode(id, mode === 'card' ? 'list' : 'card')}>{mode === 'card' ? 'Xem dạng danh sách' : 'Duyệt từng thẻ'}</button>
    </div>
  );

  if (mode === 'card' && k >= 0) {
    const x = items[k], r = s.allRows[x.i], f = fieldById(x.f)!, val = txt[k] ?? x.to, pos = items.filter((_y, j) => j < k).length + 1;
    const keys = (e: KeyboardEvent<HTMLElement>): void => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); dfOne(id, k, true, val); }
      else if (e.key === 'Escape') { e.preventDefault(); dfOne(id, k, false); }
    };
    return (
      <div className="dfs card" onKeyDown={keys}>
        {head}
        <div className="dfs-c">
          <div className="dfs-ct"><span>Dự án {pos}/{items.length}</span>{items.length <= 12 && <span className="dfs-dots" aria-hidden="true">{items.map((y, j) => <i key={j} className={y.st === 'ok' ? 'ok' : y.st === 'no' ? 'no' : j === k ? 'cur' : ''} />)}</span>}</div>
          <div className="dfs-p"><button type="button" className="cd" onClick={() => stgGo(x.i, x.f)} title="Xem ô này trên bảng">{r.ma}</button><b>{r.viec}</b></div>
          {many && <small className="dfs-f">{f.col + ' · ' + short(f.name)}</small>}
          <textarea ref={box} className="dfs-ta" value={val} rows={Math.min(8, Math.max(3, Math.ceil(val.length / 60)))} aria-label={'Nháp ' + short(f.name) + ' của ' + r.ma}
            onChange={(e) => setTxt((m) => ({ ...m, [k]: e.target.value }))} />
          {x.why && <p className="dfs-src">Dựa trên: {x.why}</p>}
          <div className="dfs-a">
            <button type="button" className="btn sm pri" disabled={!val.trim()} title="Ctrl+Enter" onClick={() => dfOne(id, k, true, val)}>Duyệt</button>
            <button type="button" className="btn sm" title="Esc" onClick={() => dfOne(id, k, false)}>Bỏ qua</button>
            {left.length > 1 && <button type="button" className="btn sm ghost" onClick={() => dfAll(id, true)}>Duyệt hết {left.length} còn lại</button>}
          </div>
          <small className="dfs-kb">Ctrl+Enter để duyệt · Esc để bỏ qua · sửa chữ trong ô trước khi duyệt nếu cần</small>
        </div>
      </div>
    );
  }

  const chosen = left.filter((x) => !x.off).length;
  return (
    <div className="dfs list">
      {head}
      <ul className="dfs-l">
        {items.map((x, j) => {
          const r = s.allRows[x.i], f = fieldById(x.f)!;
          return (
            <li key={j} className={'dfs-r' + (x.st ? ' ' + x.st : x.off ? ' off' : '')}>
              {x.st ? <span className="dfs-ck" aria-hidden="true">{x.st === 'ok' ? '✓' : '–'}</span>
                : <input type="checkbox" checked={!x.off} onChange={() => stgToggle(id, j)} aria-label={'Chọn nháp ' + r.ma} />}
              <div className="dfs-t">
                <div><button type="button" className="cd" onClick={() => stgGo(x.i, x.f)} title="Xem ô này trên bảng">{r.ma}</button><b>{r.viec}</b>{many && <small>{' · ' + short(f.name)}</small>}</div>
                {x.why && <small>{x.why}</small>}
              </div>
              <div className="dfs-v">
                <span className={'dfs-val' + tone(x.to)} title={x.to}>{x.to}</span>
                {x.st ? <em>{x.st === 'ok' ? 'Đã duyệt' : 'Đã bỏ'}</em> : <>
                  <button type="button" className="dfs-ok" aria-label={'Duyệt nháp ' + r.ma} title="Duyệt (ghi vào bảng)" onClick={() => dfOne(id, j, true)}>✓</button>
                  <button type="button" className="dfs-no" aria-label={'Bỏ nháp ' + r.ma} title="Bỏ" onClick={() => dfOne(id, j, false)}>✕</button></>}
              </div>
            </li>
          );
        })}
      </ul>
      <div className="dfs-a">
        <button type="button" className="btn sm pri" disabled={!chosen} onClick={() => dfAll(id, true)}>{'Duyệt ' + chosen + ' nháp đã chọn'}</button>
        <button type="button" className="btn sm" onClick={() => dfAll(id, false)}>Bỏ hết</button>
      </div>
    </div>
  );
}
