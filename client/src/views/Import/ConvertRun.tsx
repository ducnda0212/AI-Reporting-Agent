/* Bước 3 của luồng "mẫu báo cáo khác": bảng tính của dữ liệu đã chuyển. Hiện đủ các cột của mẫu và đủ dòng (tải thêm 100 dòng mỗi lần),
   bấm đúp một ô để sửa tay, rồi lưu cách chuyển (để lần sau thả cặp file giống thế này là dùng lại) và tải về đúng bảng đang hiện.
   Ô sửa tay chỉ nằm trong bảng và bản tải về, không đổi file gốc và không đổi cách nối. Chưa lưu gì cho tới khi bấm "Lưu cách chuyển". */
import { useEffect, useMemo, useState } from 'react';
import { endConvert } from '@/store/convertUi';
import { fitsStandardGrid, openInGrid } from '@/lib/convertToGrid';
import { type ConvAnalysis, type ConvRunResult, exportTable, type MappingItem, runConvert, saveConvert, type SavedConvert, type Sheets } from '@/lib/convert';

const stem = (n: string): string => n.replace(/\.[^.]+$/, '');
const PAGE = 100;

export function ConvertRun({ res, src, tpl, sheets, mapping, saved, onBack }: {
  res: ConvAnalysis; src: File; tpl: File; sheets: Sheets; mapping: MappingItem[]; saved: SavedConvert | null; onBack: () => void;
}): JSX.Element {
  const [out, setOut] = useState<ConvRunResult | null>(null);
  const [err, setErr] = useState('');
  const [name, setName] = useState(saved?.name ?? `${stem(src.name)} → ${stem(tpl.name)}`);
  const [sv, setSv] = useState<'idle' | 'busy' | 'done'>('idle');
  const [dl, setDl] = useState<'' | 'xlsx' | 'csv'>('');
  const [note, setNote] = useState('');
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [cell, setCell] = useState<string | null>(null);
  const [shown, setShown] = useState(PAGE);

  useEffect(() => {
    let dead = false;
    runConvert(src, mapping, sheets.src).then((r) => { if (!dead) setOut(r); }).catch((e: Error) => { if (!dead) setErr(e.message); });
    return () => { dead = true; };
  }, [src, mapping, sheets.src]);

  const value = (r: number, c: number): string => edits[r + ':' + c] ?? out?.rows[r]?.[c] ?? '';
  const nEdits = Object.keys(edits).length;
  const finalRows = useMemo(() => (out ? out.rows.map((row, r) => row.map((v, c) => edits[r + ':' + c] ?? v)) : []), [out, edits]);
  const commit = (r: number, c: number, v: string): void => {
    setCell(null);
    setEdits((E) => { const k = r + ':' + c, N = { ...E }; if (v === (out?.rows[r]?.[c] ?? '')) delete N[k]; else N[k] = v; return N; });
  };

  const save = (): void => {
    if (sv === 'busy' || !name.trim()) return;
    setSv('busy'); setNote('');
    saveConvert({ name: name.trim(), fingerprint: res.fingerprint, source_columns: res.source_columns, template_columns: res.template_columns, mapping })
      .then(() => setSv('done')).catch((e: Error) => { setSv('idle'); setNote(e.message); });
  };
  const download = (fmt: 'xlsx' | 'csv'): void => {
    if (dl || !out) return;
    setDl(fmt); setNote('');
    exportTable(out.targets, finalRows, fmt, stem(tpl.name) || 'bao-cao').then(({ blob, name: fn }) => {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = fn || `${stem(tpl.name) || 'bao-cao'}.${fmt}`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    }).catch((e: Error) => setNote(e.message)).finally(() => setDl(''));
  };

  const openGrid = (): void => {
    if (!out) return;
    openInGrid(out.targets, finalRows, stem(tpl.name) || 'bao-cao');
    endConvert();
  };
  const warn = (out?.columns ?? []).filter((c) => c.warn_count > 0);
  const empty = (out?.columns ?? []).filter((c) => c.filled === 0).length;
  return (
    <div className="gridwrap gut iv cr-iv"><div className="cr-wrap">
      <header className="cr-head">
        <p className="cr-step"><button type="button" className="cr-back" onClick={onBack}>← Quay lại rà soát</button><span>Bước 3 · Bảng tính &amp; lưu</span></p>
        <div className="rn-top">
          <div className="rn-ttlw">
            <h1 className="cr-h1">{out ? `Đã chuyển ${out.rows_out} trên ${out.rows_in} dòng` : err ? 'Chưa chạy được' : 'Đang chạy toàn bộ dòng…'}</h1>
            <p className="cr-sub">Bấm đúp một ô để sửa. Chỉ sửa trong bảng này và bản tải về, file gốc không đổi.</p>
          </div>
          {out && <div className="rn-chips">
            <span className="cv-lv ok">{`${out.rows_out} dòng · ${out.targets.length} cột`}</span>
            <span className={'cv-lv ' + (out.warnings_total ? 'wn' : 'ok')}>{`${out.warnings_total} cảnh báo`}</span>
            {empty > 0 && <span className="cv-lv bd">{`${empty} cột để trống`}</span>}
            <span className={'cv-lv nt' + (nEdits ? ' on' : '')}>{`${nEdits} ô đã sửa`}</span>
          </div>}
        </div>
      </header>
      {err && <p className="iv-err" role="alert">{err}</p>}
      <section className="cr-card rn-card" aria-label="Bảng tính đã chuyển">
        {note && <p className="iv-err rn-note" role="alert">{note}</p>}
        <div className="rn-tbl">
          {out ? (
            <table>
              <thead><tr><th className="rn-n">#</th>{out.targets.map((t) => <th key={t} title={t}>{t}</th>)}</tr></thead>
              <tbody>
                {out.rows.slice(0, shown).map((row, r) => (
                  <tr key={r}>
                    <td className="rn-n">{r + 1}</td>
                    {row.map((_v, c) => {
                      const k = r + ':' + c, v = value(r, c), ed = k in edits;
                      return cell === k
                        ? <td key={c} className="rn-ed"><input autoFocus defaultValue={v} aria-label={`Sửa ô dòng ${r + 1}, cột ${out.targets[c]}`} onBlur={(e) => commit(r, c, e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); else if (e.key === 'Escape') setCell(null); }} /></td>
                        : <td key={c} className={ed ? 'rn-e' : ''} title={v} onDoubleClick={() => setCell(k)}>{v || <i>trống</i>}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          ) : !err && <p className="iv-empty cr-none">Đang tính…</p>}
        </div>
        <div className="rn-foot">
          {out && out.rows.length > shown && <button type="button" className="cr-qa" onClick={() => setShown((n) => n + PAGE)}>{`Hiện thêm ${Math.min(PAGE, out.rows.length - shown)} dòng (đang xem ${shown}/${out.rows.length})`}</button>}
          {out?.truncated && <span className="cr-warn">Bảng quá dài, màn này chỉ hiện 5000 dòng đầu. Bản tải .xlsx / .csv cũng chỉ gồm các dòng đang hiện.</span>}
          {warn.length > 0 && <span className="cr-warn"><b>Cần để ý:</b>{warn.slice(0, 3).map((c) => ` ${c.target} (${c.warn_count} dòng: ${c.warn_examples[0] ?? ''});`)}{warn.length > 3 ? ` …và ${warn.length - 3} cột khác` : ''}</span>}
          <span className="rn-hint">{nEdits > 0 && <button type="button" className="cr-qa" onClick={() => setEdits({})}>Bỏ hết chỗ đã sửa</button>}Bấm đúp một ô để sửa</span>
        </div>
      </section>
      <div className="cr-bar rn-act" role="region" aria-label="Lưu và tải">
        <label className="rn-nm"><span>Tên cách chuyển</span>
          <input className="rn-in" value={name} maxLength={120} aria-label="Tên cách chuyển" onChange={(e) => { setName(e.target.value); setSv('idle'); }} /></label>
        <button type="button" className="btn" disabled={!name.trim() || sv === 'busy'} onClick={save}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6" /></svg>{sv === 'busy' ? 'Đang lưu…' : sv === 'done' ? '✓ Đã lưu' : saved ? 'Cập nhật cách chuyển' : 'Lưu cách chuyển'}</button>
        <span className="cr-sp" />
        <button type="button" className="btn" disabled={!out || !!dl} onClick={() => download('csv')}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7 11l5 5 5-5M5 20h14" /></svg>{dl === 'csv' ? 'Đang tạo…' : 'Tải .csv'}</button>
        <button type="button" className="btn" disabled={!out || !!dl} onClick={() => download('xlsx')}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7 11l5 5 5-5M5 20h14" /></svg>{dl === 'xlsx' ? 'Đang tạo…' : 'Tải .xlsx'}</button>
        <button type="button" className="btn pri" disabled={!out}
          title={out && fitsStandardGrid(out.targets) ? 'Mở bảng báo cáo 49 cột ở màn Bảng' : 'Mở ở màn Bảng, đúng các cột của mẫu bạn đã chọn'} onClick={openGrid}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5h18v14H3zM3 10h18M9 10v9" /></svg>Mở bảng báo cáo</button>
      </div>
    </div></div>
  );
}
