/* Banner "Đang sửa tiếp" khi mở bản cũ trên bảng (prototype editBanner L10891).
   Mở bằng "Sửa nội dung" ở màn Phiên bản: lưu thành bản sửa (Bản 2 → 2.1), bản gốc giữ nguyên. */
import { useState } from 'react';
import { vNum } from '@/lib/versions';
import { useAppState } from '@/store';
import { doRevise, vFind, vlExitEdit, wkName } from '@/store/actions/versions';

export function EditBanner(): JSX.Element | null {
  const s = useAppState((x) => x), [by, setBy] = useState(s.lockBy), [busy, setBusy] = useState(false);
  if (!s.editWk || s.view !== 'grid') return null;
  const v = vFind(s, s.openedVer), revise = !!s.reviseOf && !!v;
  const save = async (): Promise<void> => { setBusy(true); await doRevise(by); setBusy(false); };
  return (
    <div className="vleb">
      <b>{(revise ? 'Đang sửa nội dung ' : 'Đang sửa tiếp ') + (v ? 'Bản ' + vNum(v) + ' · ' : '') + wkName(s.editWk)}</b>
      <span>{revise ? 'Lưu lại sẽ thành Bản ' + (v ? v.v + '.' + ((v.rev ?? 0) + 1) : '') + '; bản gốc giữ nguyên để đối chiếu.' : 'Chốt lại sẽ tạo bản mới của tuần đó; bản cũ giữ nguyên.'}</span><span className="v2sp" />
      {revise && <>
        <input className="inp sm vleb-by" aria-label="Người sửa" placeholder="Tên người sửa" value={by} onChange={(e) => setBy(e.target.value)} />
        <button className="btn sm pri" disabled={busy || !by.trim()} onClick={() => void save()}>Lưu thành bản sửa</button>
      </>}
      <button className="btn sm" onClick={vlExitEdit}>{revise ? 'Huỷ' : 'Về tuần này'}</button>
    </div>
  );
}
