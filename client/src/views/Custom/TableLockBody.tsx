/* "Xuất báo cáo" của mẫu riêng: chốt thành phiên bản và / hoặc tải .xlsx đúng bảng đang làm. */
import { useEffect, useState } from 'react';
import { FIELDS } from '@/data/constants';
import { listTableVersions, lockTable } from '@/lib/customTables';
import { log, mutate, toast, useAppState } from '@/store';
import { exportCustomGrid, setModal, setView } from '@/store/actions/flow';

export function TableLockBody(): JSX.Element {
  const s = useAppState((x) => x);
  const [by, setBy] = useState(s.lockBy), [note, setNote] = useState(''), [busy, setBusy] = useState(false), [msg, setMsg] = useState(''), [next, setNext] = useState<number | null>(null);
  useEffect(() => { if (s.tableId) listTableVersions(s.tableId).then((L) => setNext((L[0]?.v ?? 0) + 1), () => undefined); }, [s.tableId]);
  const lock = async (): Promise<void> => {
    if (!by.trim()) { setMsg('Gõ tên người chốt trước.'); return; }
    if (!s.tableId) { setMsg('Bảng chưa được lưu lên máy chủ nên chưa chốt được.'); return; }
    setBusy(true); setMsg('');
    try {
      const list = await lockTable(s.tableId, by.trim(), note.trim());
      setNext(list[0].v + 1); setNote('');
      mutate((d) => { d.lockBy = by.trim(); log(d, 'Chốt bản', 'v' + list[0].v, by.trim() + ' · ' + d.allRows.length + ' dòng'); toast(d, 'Đã chốt Bản ' + list[0].v); });
    } catch (e) { setMsg((e as Error).message); }
    setBusy(false);
  };
  return (
    <div className="modal" style={{ width: 'min(520px,100%)' }} data-stop="1" role="dialog" aria-modal="true" aria-label="Chốt và xuất">
      <div className="xhd"><div style={{ flex: '1 1 auto', minWidth: 0 }}><h2>Chốt &amp; xuất</h2><p>{s.fileName + ' · ' + s.allRows.length + ' dòng, ' + FIELDS.length + ' cột'}</p></div>
        <button className="pclose" data-act="closeModal" aria-label="Đóng" onClick={() => setModal(null)}>✕</button></div>
      <div className="xbody"><div className="xs2"><div className="xt">{next ? 'Chốt thành phiên bản v' + next : 'Chốt phiên bản'}</div>
        <div className="xform"><label><span>Người chốt</span><input className="inp" value={by} onChange={(e) => setBy(e.target.value)} placeholder="Gõ tên" /></label>
          <label><span>Ghi chú (không bắt buộc)</span><input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label></div>
        {msg && <div style={{ fontSize: 11.5, color: 'var(--err)', marginTop: 6 }}>{msg}</div>}
      </div></div>
      <div className="xfoot">
        <button className="btn" onClick={() => { setModal(null); setView('ver'); }}>Xem phiên bản</button><div style={{ flex: '1 1 10px' }} />
        <button className="btn" onClick={() => void exportCustomGrid()}>Tải .xlsx</button>
        <button className="btn pri" disabled={busy} onClick={() => void lock()}>{next ? 'Chốt bản v' + next : 'Chốt bản'}</button>
      </div>
    </div>
  );
}
