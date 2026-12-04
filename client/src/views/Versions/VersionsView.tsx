/* Màn Phiên bản: chức năng của hệ thống (không phải AI). Mỗi lần chốt là một bản lưu trên máy chủ, sửa được tên, ghi chú, nhãn;
   sửa nội dung thì lưu thành bản sửa (Bản 2 → 2.1), bản gốc giữ nguyên. Mỗi tuần có một bản chính thức để vẽ xu hướng.
   Bố cục: dải tóm tắt các tuần ở đầu (A) · tab "Kho phiên bản" kiểu Finder: lọc / danh sách / bảng thông tin (B) · tab "Xu hướng" (C). */
import { useState, type KeyboardEvent } from 'react';
import { activeWkOf, weeksOf } from '@/lib/cell';
import { vCompare2, vhList, vKey, vNum, vOrder, vSide, vTiers, vTitle, type Compare, type CmpOverview } from '@/lib/versions';
import { rowsOf, useAppState } from '@/store';
import {
  reExport, vbSetA, vbSetB, vbToggleMore, verOpen, vFind, vmDelete, vmEditContent, vmFind, vmOfficial, vmRestore, vmSave, vmSelect, vmTab,
  vmTag, vmWeek, wkName
} from '@/store/actions/versions';
import type { AppState, VersionItem, WeekKey } from '@/types';
import { IcDoc } from '@/components/common/Icons';

const side = (s: AppState, k: string) => vSide(vFind(s, k) || vmFind(s, k) || null, rowsOf(s), s, s.allRows);
function compare(s: AppState, ka: string, kb: string): Compare | null {
  const A = side(s, ka), B = side(s, kb);
  return A && B ? vCompare2(A, B, s.allRows) : null;
}
/** Tổng quan một bản: so bản với chính nó cho ra đúng 5 chỉ số của bản đó. `cur` = bảng đang làm. */
function overview(s: AppState, k: string): CmpOverview | null {
  const S = k === 'cur' ? vSide(null, rowsOf(s), s, s.allRows) : side(s, k);
  return S ? vCompare2(S, S, s.allRows).A : null;
}
const vhFull = (s: AppState, k: string): string => {
  const v = vFind(s, k);
  return wkName(v ? v.wk : activeWkOf(s), true) + ' · ' + (v ? vTitle(v) : 'Bảng đang làm');
};
const monthOf = (s: AppState): string => { const [y, m] = s.cycleId.split('_'); return (m || '') + '/' + (y || ''); };

type MKey = 'ok' | 'risk' | 'late' | 'high';
const M: [k: MKey, label: string, upGood: boolean][] = [['ok', 'Đúng tiến độ', true], ['risk', 'Nguy cơ chậm', false], ['late', 'Chậm tiến độ', false], ['high', 'Rủi ro cao', false]];
const M_COLOR: Record<MKey, string> = { ok: '#12B76A', risk: '#F5A524', late: '#D92D20', high: '#C9276D' };

/** Bản chính thức của từng tuần đã tới (tuần đang làm chưa chốt thì lấy bảng đang làm, đánh dấu nháp). */
function officialByWeek(s: AppState): { wk: WeekKey; name: string; k: string | null; v?: VersionItem; draft: boolean; o: CmpOverview | null }[] {
  const cur = activeWkOf(s);
  return weeksOf(s).slice().reverse().map((w) => {
    const v = s.versions.find((x) => x.wk === w.k && x.official) ?? s.versions.filter((x) => x.wk === w.k).sort(vOrder)[0];
    const k = v ? vKey(v) : w.k === cur ? 'cur' : null;
    return { wk: w.k, name: w.name, k, v, draft: !v && w.k === cur, o: k ? overview(s, k) : null };
  });
}

/* ---------- A · dải tóm tắt ---------- */
function Spark({ pts, color }: { pts: (number | null)[]; color: string }): JSX.Element {
  const W = 84, H = 26, vals = pts.filter((x): x is number => x != null), mx = Math.max(1, ...vals), mn = Math.min(0, ...vals);
  const xy = pts.map((p, i) => (p == null ? null : [4 + (i * (W - 8)) / Math.max(1, pts.length - 1), H - 4 - ((p - mn) / (mx - mn || 1)) * (H - 8)] as const));
  const d = xy.filter(Boolean).map((p, i) => (i ? 'L' : 'M') + p![0].toFixed(1) + ' ' + p![1].toFixed(1)).join(' ');
  return (
    <svg className="vm-spark" viewBox={'0 0 ' + W + ' ' + H} width={W} height={H} aria-hidden="true">
      {d && <path d={d} fill="none" stroke={color} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />}
      {xy.map((p, i) => p && <circle key={i} cx={p[0]} cy={p[1]} r={i === xy.length - 1 ? 2.6 : 1.6} fill={color} />)}
    </svg>
  );
}

function Strip({ s }: { s: AppState }): JSX.Element {
  const W = officialByWeek(s), last = [...W].reverse().find((x) => x.o), prev = last ? [...W].slice(0, W.indexOf(last)).reverse().find((x) => x.o) : undefined;
  return (
    <section className="vm-strip" aria-label="Tóm tắt các tuần">
      <div className="vm-axis">
        {W.map((w) => {
          const L = s.versions.filter((x) => x.wk === w.wk).sort(vOrder);
          return (
            <div key={w.wk} className={'vm-wk' + (w.wk === activeWkOf(s) ? ' cur' : '')}>
              <span className="vm-wkn">{wkName(w.wk, true)}</span>
              <div className="vm-dots">
                {L.length ? L.slice(0, 6).reverse().map((v) => (
                  <button key={vKey(v)} className={'vm-dot' + (v.official ? ' off' : '') + (s.verSel === vKey(v) ? ' on' : '')} title={vTitle(v) + (v.official ? ' · bản chính thức' : '') + ' · ' + v.at}
                    aria-label={wkName(v.wk, true) + ' · ' + vTitle(v)} onClick={() => { vmTab('lib'); vmWeek(v.wk); vmSelect(vKey(v)); }} />
                )) : <i className="vm-none">{w.draft ? 'đang làm' : 'chưa chốt'}</i>}
              </div>
            </div>
          );
        })}
      </div>
      <div className="vm-tiles">
        {M.map(([k, label, up]) => {
          const n = last?.o?.[k], d = n != null && prev?.o ? n - prev.o[k] : 0, good = d === 0 ? '' : d > 0 === up ? 'up' : 'dn';
          return (
            <div key={k} className="vm-tile">
              <span>{label}</span>
              <div><b>{n ?? '–'}</b>{d !== 0 && <em className={good}>{(d > 0 ? '↑' : '↓') + Math.abs(d)}</em>}<Spark pts={W.map((w) => w.o?.[k] ?? null)} color={M_COLOR[k]} /></div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/* ---------- B · kho phiên bản ---------- */
function Nav({ s }: { s: AppState }): JSX.Element {
  const tags = [...new Set(s.versions.flatMap((v) => v.tags ?? []))].sort();
  const item = (w: AppState['vmWk'], label: string, n: number): JSX.Element => (
    <button className={'vm-nv' + (s.vmWk === w ? ' on' : '')} aria-pressed={s.vmWk === w} onClick={() => vmWeek(w)}><span>{label}</span><em>{n}</em></button>
  );
  return (
    <nav className="vm-nav" aria-label="Lọc phiên bản">
      <small>Tuần</small>
      {item('all', 'Tất cả', s.versions.length)}
      {weeksOf(s).map((w) => <span key={w.k}>{item(w.k, wkName(w.k, true), s.versions.filter((v) => v.wk === w.k).length)}</span>)}
      {tags.length > 0 && <><small>Nhãn</small><div className="vm-tagf">{tags.map((t) => <button key={t} className={'vm-tag' + (s.vmTag === t ? ' on' : '')} aria-pressed={s.vmTag === t} onClick={() => vmTag(t)}>{t}</button>)}</div></>}
      <small>Khác</small>
      {item('trash', 'Đã xoá', s.verTrash.length)}
    </nav>
  );
}

function listOf(s: AppState): VersionItem[] {
  if (s.vmWk === 'trash') return [...s.verTrash].sort((a, b) => (a.wk === b.wk ? vOrder(a, b) : a.wk < b.wk ? 1 : -1));
  return s.versions.filter((v) => (s.vmWk === 'all' || v.wk === s.vmWk) && (!s.vmTag || (v.tags ?? []).includes(s.vmTag)));
}

function Status({ v }: { v: VersionItem }): JSX.Element {
  if (v.deleted) return <span className="vlst del">Đã xoá</span>;
  return v.exported ? <span className="vlst ok">Đã xuất</span> : <span className="vlst">Đã chốt</span>;
}

function List({ s, L, sel }: { s: AppState; L: VersionItem[]; sel: VersionItem | undefined }): JSX.Element {
  const key = (k: string) => (e: KeyboardEvent): void => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); vmSelect(k); } };
  let wkSeen: WeekKey | null = null;
  return (
    <div className="vltb vm-list"><table className="vlt">
      <thead><tr><th>Bản</th><th>Trạng thái</th><th>Chốt lúc</th><th>Người</th><th className="vlnum">Dự án</th></tr></thead>
      <tbody>{L.length ? L.flatMap((v) => {
        const k = vKey(v), on = sel && vKey(sel) === k && !!sel.deleted === !!v.deleted, out: JSX.Element[] = [];
        if (s.vmWk === 'all' || s.vmWk === 'trash') {
          if (wkSeen !== v.wk) out.push(<tr key={'g' + v.wk} className="vlg"><td colSpan={5}>{wkName(v.wk, true)}<span>{(s.weeks.find((w) => w.k === v.wk)?.name.split(' · ')[1]) || ''}</span></td></tr>);
          wkSeen = v.wk;
        }
        out.push(
          <tr key={k + (v.deleted ? 'x' : '')} className={'vlrow' + (on ? ' on' : '')} onClick={() => vmSelect(k)} onKeyDown={key(k)} tabIndex={0} aria-selected={!!on}>
            <td>
              <span className={'vm-star' + (v.official ? ' on' : '')} title={v.official ? (v.pinned ? 'Bản chính thức (đã chọn)' : 'Bản chính thức (mới nhất của tuần)') : ''} aria-hidden="true">★</span>
              <b className="vlb">{vTitle(v)}</b>{v.title && <span className="vm-num">{'Bản ' + vNum(v)}</span>}{!!v.rev && <em className="vhtag">bản sửa</em>}
              {(v.tags ?? []).length > 0 && <div className="vm-tags">{v.tags!.map((t) => <span key={t} className="vm-tag sm">{t}</span>)}</div>}
            </td>
            <td><Status v={v} /></td><td className="vlnum">{v.at}</td><td>{v.by}</td><td className="vlnum">{v.stats?.rows ?? '–'}</td>
          </tr>
        );
        return out;
      }) : <tr><td colSpan={5} className="vhnone">{s.vmWk === 'trash' ? 'Không có bản nào đã xoá.' : s.versions.length ? 'Không có bản nào khớp bộ lọc.' : 'Chưa có bản nào được chốt.'}</td></tr>}</tbody>
    </table></div>
  );
}

function TagEdit({ tags, onChange }: { tags: string[]; onChange: (t: string[]) => void }): JSX.Element {
  const [q, setQ] = useState('');
  const add = (): void => { const t = q.trim(); if (t && !tags.some((x) => x.toLowerCase() === t.toLowerCase()) && tags.length < 8) onChange([...tags, t.slice(0, 24)]); setQ(''); };
  return (
    <div className="vm-tagedit">
      {tags.map((t) => <span key={t} className="vm-tag">{t}<button aria-label={'Bỏ nhãn ' + t} onClick={() => onChange(tags.filter((x) => x !== t))}>×</button></span>)}
      <input className="inp sm" aria-label="Thêm nhãn" placeholder={tags.length ? 'Thêm nhãn' : 'Thêm nhãn, vd: Gửi khối'} value={q} maxLength={24}
        onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(); } }} onBlur={add} />
    </div>
  );
}

function Inspector({ s, v }: { s: AppState; v: VersionItem }): JSX.Element {
  const [title, setTitle] = useState(v.title ?? ''), [note, setNote] = useState(v.note ?? ''), [tags, setTags] = useState<string[]>(v.tags ?? []);
  const [busy, setBusy] = useState(false), [ask, setAsk] = useState(false);
  const dirty = title.trim() !== (v.title ?? '') || note.trim() !== (v.note ?? '') || JSON.stringify(tags) !== JSON.stringify(v.tags ?? []);
  const run = async (fn: () => Promise<unknown>): Promise<void> => { setBusy(true); await fn(); setBusy(false); };
  const k = vKey(v), o = v.deleted ? null : overview(s, k), parent = v.parent_id ? vmFind(s, v.parent_id) : undefined;
  const same = s.versions.filter((x) => x.wk === v.wk).sort(vOrder), prevK = same[same.indexOf(v) + 1] ? vKey(same[same.indexOf(v) + 1]) : null;
  const toCompare = (): void => { if (prevK) { vbSetB(k); vbSetA(prevK); vmTab('trend'); } };
  return (
    <aside className="vm-insp" aria-label={'Thông tin ' + vTitle(v)}>
      <div className="vm-ih">
        <small>{wkName(v.wk, true) + ' · Bản ' + vNum(v)}</small>
        {v.official && !v.deleted && <span className="vm-offb">{v.pinned ? '★ Bản chính thức' : '★ Chính thức (mới nhất)'}</span>}
      </div>
      {v.deleted ? <h3 className="vm-dtitle">{vTitle(v)}</h3> : <>
        <label className="vm-f"><span>Tên bản</span><input className="inp" value={title} maxLength={120} placeholder={'Bản ' + vNum(v)} onChange={(e) => setTitle(e.target.value)} /></label>
        <label className="vm-f"><span>Ghi chú</span><textarea className="inp vm-note" value={note} maxLength={2000} rows={3} placeholder="Vd: bản gửi họp khối, đã cập nhật rủi ro…" onChange={(e) => setNote(e.target.value)} /></label>
        <div className="vm-f"><span>Nhãn</span><TagEdit tags={tags} onChange={setTags} /></div>
        {dirty && <div className="vm-save"><button className="btn sm" onClick={() => { setTitle(v.title ?? ''); setNote(v.note ?? ''); setTags(v.tags ?? []); }}>Huỷ</button>
          <button className="btn sm pri" disabled={busy} onClick={() => void run(() => vmSave(v, { title: title.trim(), note: note.trim(), tags }))}>Lưu thông tin</button></div>}
      </>}
      <dl className="vm-facts">
        <dt>Chốt</dt><dd>{v.at + ' · ' + v.by}</dd>
        <dt>Dự án</dt><dd>{v.stats ? v.stats.rows + ' dự án · ' + v.stats.hand + ' ô sửa tay · ' + v.stats.ai + ' ô AI đã duyệt' : '–'}</dd>
        <dt>File</dt><dd>{v.exported ? <span className="vm-file"><IcDoc />{v.exported}</span> : 'Chưa xuất'}</dd>
        {parent && <><dt>Sửa từ</dt><dd><button className="alink" onClick={() => vmSelect(vKey(parent))}>{vTitle(parent)}</button></dd></>}
      </dl>
      {o && <div className="vloks vm-oks">{([['Đang chạy', o.run], ['Đúng tiến độ', o.ok], ['Nguy cơ chậm', o.risk], ['Chậm tiến độ', o.late], ['Rủi ro cao', o.high]] as const).map(([lb, n]) => <div key={lb} className="vlok"><span>{lb}</span><b>{n}</b></div>)}</div>}
      <div className="vm-acts">
        {v.deleted ? <button className="btn sm pri" disabled={busy} onClick={() => void run(() => vmRestore(v))}>Khôi phục</button> : <>
          <button className="btn sm pri" onClick={() => void verOpen(k)}>Mở trên bảng</button>
          <button className="btn sm" onClick={() => void vmEditContent(v)} title="Mở trên bảng tính để sửa; lưu lại thành bản sửa, bản này giữ nguyên">Sửa nội dung</button>
          {!v.pinned && <button className="btn sm" disabled={busy} onClick={() => void run(() => vmOfficial(v))} title="Dùng bản này để vẽ xu hướng của tuần">Đặt làm bản chính thức</button>}
          {prevK && <button className="btn sm" onClick={toCompare}>So sánh với bản trước</button>}
          {v.exported && <button className="btn sm" onClick={() => void reExport(k)}>Tải file đã xuất</button>}
          {ask ? <span className="vm-ask">Xoá bản này? Khôi phục được trong 30 ngày.
            <button className="btn sm dng" disabled={busy} onClick={() => void run(() => vmDelete(v))}>Xoá</button><button className="btn sm" onClick={() => setAsk(false)}>Thôi</button></span>
            : <button className="btn sm ghost dng" onClick={() => setAsk(true)}>Xoá</button>}
        </>}
      </div>
      {!!v.changes?.length && <details className="vm-chg"><summary>{v.changes.length + ' ô đổi so với bản trước'}</summary>
        <ul>{v.changes.slice(0, 30).map((c, i) => <li key={i}><b>{c[0]}</b><span>{c[1]}</span><em>{(c[2] || '∅') + ' → ' + (c[3] || '∅')}</em></li>)}</ul>
        {v.changes.length > 30 && <small>{'và ' + (v.changes.length - 30) + ' ô khác'}</small>}
      </details>}
      <div className="vm-hist">
        <b>Lịch sử</b>
        <ol>
          {[...(v.history ?? [])].reverse().map((h, i) => <li key={i}><time>{h.at}</time><span>{h.by + ' · ' + h.a}</span>{h.d && <em>{h.d}</em>}</li>)}
          <li><time>{v.at}</time><span>{v.by + ' · ' + (v.rev ? 'Tạo bản sửa' : 'Chốt bản')}</span>{v.note && <em>{v.note}</em>}</li>
        </ol>
      </div>
    </aside>
  );
}

function Library({ s }: { s: AppState }): JSX.Element {
  const L = listOf(s), sel = vmFind(s, s.verSel) ?? L[0];
  const shown = sel && (s.vmWk === 'trash' ? sel.deleted : !sel.deleted) ? sel : L[0];
  return (
    <div className="vm-lib">
      <Nav s={s} />
      <List s={s} L={L} sel={shown} />
      {shown ? <Inspector key={vKey(shown) + (shown.deleted ? 'x' : '')} s={s} v={shown} /> : <aside className="vm-insp empty"><p>Chốt bản ở bước Chốt &amp; xuất; mỗi bản lưu trên hệ thống và hiện ở đây.</p></aside>}
    </div>
  );
}

/* ---------- C · so sánh & xu hướng: một chỉ số mỗi lần, so hai bản bên phải, trạng thái từng dự án bên dưới ---------- */
const TIER: [RegExp, string, string][] = [[/go-live/i, 'live', 'Go-Live'], [/^đúng/i, 'ok', 'Đúng'], [/nguy cơ|rủi ro/i, 'warn', 'Nguy cơ'], [/chậm/i, 'bad', 'Chậm'], [/hoàn thành/i, 'done', 'Xong'], [/tạm dừng|hủy|huỷ/i, 'no', 'Dừng']];
const tierOf = (t: string): [string, string] => { const x = TIER.find(([re]) => re.test(t)); return x ? [x[1], x[2]] : ['no', t ? t.split(' ')[0] : '–']; };

function TrendChart({ s, met }: { s: AppState; met: MKey }): JSX.Element {
  const W = officialByWeek(s).filter((w) => w.o), label = M.find((m) => m[0] === met)![1], color = M_COLOR[met];
  const CW = 560, CH = 240, X = (i: number): number => 50 + (i * 480) / Math.max(1, W.length - 1);
  const tot = W.map((w) => w.o!.run), vals = W.map((w) => w.o![met]), mx = Math.max(1, ...tot, ...vals), Y = (v: number): number => 200 - (v / mx) * 170;
  const step = mx <= 10 ? 2 : mx <= 25 ? 5 : mx <= 60 ? 10 : 20, ticks: number[] = [];
  for (let t = 0; t <= mx; t += step) ticks.push(t);
  const draftAt = W.findIndex((w) => w.draft), solidEnd = draftAt < 0 ? W.length : draftAt;
  const path = (arr: number[], from: number, to: number): string => arr.slice(from, to).map((v, j) => (j ? 'L' : 'M') + X(from + j) + ' ' + Y(v)).join(' ');
  const line = (arr: number[], c: string, w: number): JSX.Element => <g>
    {solidEnd > 1 && <path d={path(arr, 0, solidEnd)} fill="none" stroke={c} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" />}
    {draftAt > 0 && <path d={path(arr, draftAt - 1, draftAt + 1)} fill="none" stroke={c} strokeWidth={w} strokeDasharray="5 5" opacity=".85" />}
  </g>;
  return (
    <div className="vm-card">
      <h4>{label + ' qua các tuần'}</h4><p className="vm-s">Mỗi điểm là bản chính thức của tuần · bấm chỉ số ở trên để đổi</p>
      {W.length ? <svg className="vm-trend" viewBox={'0 0 ' + CW + ' ' + CH} role="img" aria-label={label + ' qua các tuần: ' + vals.join(', ')}>
        {ticks.map((t) => <g key={t}><line x1="40" x2="540" y1={Y(t)} y2={Y(t)} className="vm-gl" /><text x="32" y={Y(t) + 4} className="vm-ax" textAnchor="end">{t}</text></g>)}
        {W.map((w, i) => <text key={w.wk} x={X(i)} y="226" className="vm-ax" textAnchor="middle">{wkName(w.wk, true)}</text>)}
        {line(tot, '#B4AECB', 2)}
        {line(vals, color, 2.6)}
        {vals.map((v, i) => <g key={i}>
          <circle cx={X(i)} cy={Y(v)} r="5" fill={W[i].draft ? '#fff' : color} stroke={color} strokeWidth="2"><title>{wkName(W[i].wk, true) + ': ' + v + ' / ' + tot[i] + ' dự án'}</title></circle>
          <text x={X(i)} y={Y(v) - 11} textAnchor="middle" className="vm-lbl" fill={color}>{v}</text>
        </g>)}
      </svg> : <p className="vm-empty">Chưa có bản nào để vẽ.</p>}
      <div className="vm-leg">
        <span><i style={{ background: color }} />{label}</span><span><i style={{ background: '#B4AECB' }} />Tổng dự án có báo cáo</span>
        {draftAt >= 0 && <span><i style={{ background: 'repeating-linear-gradient(90deg,' + color + ' 0 4px,transparent 4px 7px)' }} />{wkName(W[draftAt].wk, true) + ' · bản nháp'}</span>}
      </div>
    </div>
  );
}

function VbBlock({ s }: { s: AppState }): JSX.Element {
  const K = vhList(s.versions, s).map((x) => x.k);
  const head = <><h4>So sánh hai bản</h4><p className="vm-s">Chọn bản bất kỳ, kể cả hai bản trong cùng một tuần</p></>;
  if (K.length < 2) return <div className="vm-card vb">{head}<p className="vm-empty">Cần ít nhất hai bản (hoặc một bản và bảng đang làm) để so.</p></div>;
  const b = s.vbB && K.includes(s.vbB) ? s.vbB : K[0];
  const a = s.vbA != null && K.includes(s.vbA) && s.vbA !== b ? s.vbA : K[K.indexOf(b) + 1] || '';
  const C = a ? compare(s, a, b) : null;
  const opt = (other: string): JSX.Element[] => K.filter((k) => k !== other).map((k) => <option key={k} value={k}>{vhFull(s, k)}</option>);
  const ch = C ? [...C.bad, ...C.good].filter((x) => x.k === 'tt') : [], show = s.vbMore ? ch : ch.slice(0, 6);
  return (
    <div className="vm-card vb">
      {head}
      <div className="vm-pair">
        <select className="sel sm" aria-label="Bản trước" value={a} onChange={(e) => vbSetA(e.target.value)}>{opt(b)}</select>
        <span aria-hidden="true">→</span>
        <select className="sel sm" aria-label="Bản sau" value={b} onChange={(e) => vbSetB(e.target.value)}>{opt(a)}</select>
      </div>
      {C && <div className="vm-diff">{M.map(([k, label, up]) => {
        const d = C.B[k] - C.A[k], tone = d === 0 ? 'eq' : d > 0 === up ? 'up' : 'dn';
        return <div key={k}><small>{label}</small><b>{C.B[k]}</b><em className={tone}>{d === 0 ? '±0' : (d > 0 ? '+' : '−') + Math.abs(d)}</em></div>;
      })}</div>}
      <p className="vm-s vm-chh">Dự án đổi tình trạng</p>
      {show.length ? <ul className="vm-chl">{show.map((x) => {
        const [from, to] = x.what.split(' → '), [tone] = tierOf(to || '');
        return <li key={x.ma}><b>{x.ma}</b><span>{from + ' →'}</span><span className={'vm-chip c-' + tone}>{to}</span></li>;
      })}</ul> : <p className="vm-empty">Không dự án nào đổi tình trạng.</p>}
      {ch.length > 6 && <button className="alink" onClick={vbToggleMore}>{s.vbMore ? 'Thu gọn' : 'Xem thêm ' + (ch.length - 6) + ' dự án'}</button>}
    </div>
  );
}

/** Ma trận trạng thái: mỗi hàng là một tuần, mỗi cột là một dự án (mã xoay nghiêng ở trên), ô màu theo tiến độ. Gọn, nhìn một lượt thấy cả kỳ. */
function Heat({ s }: { s: AppState }): JSX.Element {
  const W = officialByWeek(s).filter((w) => w.k).map((w) => {
    const S = w.k === 'cur' ? vSide(null, rowsOf(s), s, s.allRows) : side(s, w.k!);
    return { wk: w.wk, draft: w.draft, T: S ? vTiers(S, s.allRows) : new Map<string, { ma: string; viec: string; t: string }>() };
  });
  const ids = [...new Set(W.flatMap((w) => [...w.T.keys()]))];
  const info = (id: string): { ma: string; viec: string } => { for (const w of [...W].reverse()) { const x = w.T.get(id); if (x) return x; } return { ma: id, viec: '' }; };
  const cols = ids.map((id) => ({ id, ...info(id) })).sort((x, y) => x.ma.localeCompare(y.ma, 'vi', { numeric: true }));
  const last = W[W.length - 1], count = new Map<string, number>();
  if (last) cols.forEach((c) => { const x = last.T.get(c.id), [tone] = x ? tierOf(x.t) : ['none']; count.set(tone, (count.get(tone) ?? 0) + 1); });
  const LEG: [string, string][] = [['ok', 'Đúng tiến độ'], ['warn', 'Nguy cơ chậm'], ['bad', 'Chậm tiến độ'], ['live', 'Đã Go-Live'], ['done', 'Hoàn thành'], ['no', 'Tạm dừng / huỷ'], ['none', 'Chưa có']];
  return (
    <div className="vm-card vm-wide">
      <h4>Trạng thái từng dự án qua các tuần</h4><p className="vm-s">Mỗi cột là một dự án, mỗi hàng là bản chính thức của một tuần · di chuột vào ô để xem chi tiết</p>
      {cols.length ? <div className="vm-mxw">
        <div className="vm-mx" style={{ gridTemplateColumns: '64px repeat(' + cols.length + ', 22px)' }} role="table" aria-label="Trạng thái dự án theo tuần">
          <span className="vm-mxc" role="columnheader" />
          {cols.map((c) => <span key={c.id} className="vm-mxh" role="columnheader" title={c.ma + ' · ' + c.viec}><i>{c.ma}</i></span>)}
          {W.map((w) => [
            <span key={w.wk} className="vm-mxr" role="rowheader">{wkName(w.wk, true).replace('Tuần ', 'T')}{w.draft && <em>nháp</em>}</span>,
            ...cols.map((c) => {
              const x = w.T.get(c.id), [tone, lb] = x ? tierOf(x.t) : ['none', 'Chưa có'];
              return <span key={w.wk + c.id} role="cell" className={'vm-mxd c-' + tone} title={c.ma + ' · ' + c.viec + '\n' + wkName(w.wk, true) + ': ' + (x ? x.t || 'chưa ghi' : 'chưa có trong bản')} aria-label={c.ma + ' ' + lb} />;
            })
          ])}
        </div>
      </div> : <p className="vm-empty">Chưa có bản nào.</p>}
      <div className="vm-mxl">{LEG.filter(([t]) => count.get(t)).map(([t, l]) => <span key={t}><i className={'c-' + t} />{l}<b>{count.get(t)}</b></span>)}</div>
    </div>
  );
}

function Trend({ s }: { s: AppState }): JSX.Element {
  const [met, setMet] = useState<MKey>('late');
  return (
    <section className="vm-win" aria-label="So sánh và xu hướng">
      <div className="vm-bar"><b>Xu hướng theo tuần</b>
        <div className="vm-seg" role="group" aria-label="Chỉ số">{M.map(([k, label]) => <button key={k} className={k === met ? 'on' : ''} aria-pressed={k === met} onClick={() => setMet(k)}>{label}</button>)}</div>
      </div>
      <div className="vm-cmp"><TrendChart s={s} met={met} /><VbBlock s={s} /><Heat s={s} /></div>
    </section>
  );
}

export function VersionsView(): JSX.Element {
  const s = useAppState((x) => x);
  if (!s.loaded) return <div className="gridwrap gut vlwrap"><div className="v2msg">Nhập file Jira trước để có phiên bản.</div></div>;
  const tab = (t: AppState['vmTab'], label: string): JSX.Element => (
    <button role="tab" aria-selected={s.vmTab === t} className={'vm-tab' + (s.vmTab === t ? ' on' : '')} onClick={() => vmTab(t)}>{label}</button>
  );
  return (
    <div className="gridwrap gut vlwrap7"><div className="vlm vm">
      <div className="vlh vm-h">
        <div><h2>Phiên bản báo cáo</h2><span>{'Kỳ tháng ' + monthOf(s) + ' · mỗi lần chốt là một bản lưu trên hệ thống, sửa được tên, ghi chú, nhãn và nội dung'}</span></div>
        <div className="vm-tabs" role="tablist" aria-label="Phiên bản">{tab('lib', 'Kho phiên bản')}{tab('trend', 'Xu hướng')}</div>
      </div>
      <Strip s={s} />
      {s.vmTab === 'trend' ? <Trend s={s} /> : <Library s={s} />}
    </div></div>
  );
}
