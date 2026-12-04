/* Phiên bản của mẫu riêng: dãy bản riêng theo bộ cột; so với bảng đang mở, đưa bản cũ trở lại bảng, tải .xlsx, xoá. */
import { useEffect, useState } from 'react';
import { castDraft } from 'immer';
import { FIELDS } from '@/data/constants';
import { exportTable } from '@/lib/convert';
import { buildCustomRows } from '@/lib/convertToGrid';
import { deleteTableVersion, listTableVersions, shownRows, type TableVersion } from '@/lib/customTables';
import { diffTables } from '@/lib/tableDiff';
import { log, mutate, toast, useAppState } from '@/store';
import { setModal } from '@/store/actions/flow';
import '@/styles/custom-table.css';

async function downloadXlsx(columns: string[], rows: string[][], name: string): Promise<void> {
  try {
    const out = await exportTable(columns, rows, 'xlsx', name);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(out.blob); a.download = out.name || 'bao-cao.xlsx';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  } catch (e) { mutate((d) => toast(d, 'Chưa tải được: ' + (e as Error).message)); }
}

/** Đưa nội dung một bản trở lại bảng đang làm (hoàn tác được bằng Ctrl+Z; bản đã chốt giữ nguyên). */
export function restoreVersionToGrid(v: TableVersion): void {
  mutate((d) => {
    d.allRows = castDraft(buildCustomRows(v.columns, v.rows));
    d.fmt = {}; d.wrap = {}; d.touched = {}; d.sel = null; d.range = null; d.colFilter = {}; d.search = ''; d.stages = {}; d.view = 'grid';
    log(d, 'Mở lại bản đã chốt', 'v' + v.v, v.rows.length + ' dòng');
    toast(d, 'Đã đưa bản v' + v.v + ' lên bảng. Ctrl+Z để quay lại.');
  });
}

export function TableVersions(): JSX.Element {
  const s = useAppState((x) => x);
  const [list, setList] = useState<TableVersion[] | null>(null), [err, setErr] = useState(''), [sel, setSel] = useState(''), [ask, setAsk] = useState('');
  useEffect(() => {
    if (s.tableId) listTableVersions(s.tableId).then(setList, (e: Error) => setErr(e.message));
  }, [s.tableId, s.modal]);   // đóng hộp "Chốt & xuất" thì lấy lại danh sách
  const v = list?.find((x) => x.id === sel) ?? list?.[0];
  const diff = v ? diffTables(FIELDS.map((f) => f.name), v.rows, shownRows(s)) : null;
  const remove = (id: string): void => { void deleteTableVersion(s.tableId!, id).then((L) => { setList(L); setAsk(''); }, (e: Error) => setErr(e.message)); };
  return (
    <section className="ct-ver" aria-label="Phiên bản">
      <div className="ct-top"><h2>Phiên bản · {s.fileName}</h2><button className="btn sm pri" onClick={() => setModal('export')}>Chốt bản mới</button></div>
      {err && <p className="ct-err" role="alert">{err}</p>}
      {!s.tableId ? <p className="ct-muted">Bảng chưa được lưu lên máy chủ. Kiểm tra máy chủ rồi sửa một ô để lưu lại.</p>
        : !list ? <p className="ct-muted">Đang tải…</p>
        : !list.length ? <p className="ct-muted">Chưa có bản nào cho mẫu này. Bấm “Chốt bản mới” để lưu bản đầu tiên.</p>
        : <div className="ct-cols">
          <ul className="ct-list">{list.map((x) => (
            <li key={x.id}><button type="button" className={x.id === v?.id ? 'on' : ''} onClick={() => setSel(x.id)}><b>{'Bản v' + x.v}</b><small>{x.at + ' · ' + x.by + ' · ' + x.rows.length + ' dòng'}</small>{x.note && <small>{x.note}</small>}<small>{x.file_name}</small></button></li>
          ))}</ul>
          {v && diff && <div className="ct-detail">
            <div className="ct-acts">
              <button className="btn sm" onClick={() => restoreVersionToGrid(v)}>Mở trên bảng</button>
              <button className="btn sm" onClick={() => void downloadXlsx(v.columns, v.rows, v.file_name.replace(/\.[^.]+$/, '') + '-v' + v.v)}>Tải .xlsx</button>
              {ask === v.id ? <><span>Xoá bản v{v.v}?</span><button className="btn sm dng" onClick={() => remove(v.id)}>Xoá</button><button className="btn sm" onClick={() => setAsk('')}>Huỷ</button></>
                : <button className="btn sm" onClick={() => setAsk(v.id)}>Xoá</button>}
            </div>
            <p><b>Bảng đang làm so với v{v.v}:</b> {diff.changed.length} ô đổi · {diff.added.length} dòng thêm · {diff.removed.length} dòng bớt</p>
            {diff.added.length > 0 && <p className="ct-muted">Thêm: {diff.added.slice(0, 20).join(', ')}</p>}
            {diff.removed.length > 0 && <p className="ct-muted">Bớt: {diff.removed.slice(0, 20).join(', ')}</p>}
            {diff.changed.length > 0 && <table className="stgt"><thead><tr><th>Dòng</th><th>Cột</th><th>Trong v{v.v}</th><th>Đang làm</th></tr></thead>
              <tbody>{diff.changed.slice(0, 200).map((c, k) => <tr key={k}><td>{c.row}</td><td>{c.col}</td><td className="stgf">{c.from || <i>trống</i>}</td><td className="stgn">{c.to || <i>trống</i>}</td></tr>)}</tbody></table>}
            {diff.changed.length > 200 && <p className="ct-muted">Chỉ hiện 200 ô đầu.</p>}
          </div>}
        </div>}
    </section>
  );
}
