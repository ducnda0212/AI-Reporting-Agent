/* Bước 1: các bảng mẫu riêng đã lưu trên máy chủ, bấm để mở lại. */
import { useEffect, useState } from 'react';
import { listTables, openSavedTable, type SavedTable } from '@/lib/customTables';

export function SavedTables(): JSX.Element | null {
  const [list, setList] = useState<SavedTable[]>([]);
  useEffect(() => { let dead = false; listTables().then((L) => { if (!dead && Array.isArray(L)) setList(L); }).catch(() => undefined); return () => { dead = true; }; }, []);
  if (!list.length) return null;
  return (
    <section className="iv-card" aria-labelledby="ct-saved-h">
      <h2 id="ct-saved-h" className="iv-h2">Bảng mẫu riêng đã lưu</h2>
      <ul className="iv-old">{list.map((t) => (
        <li key={t.id}><button onClick={() => void openSavedTable(t.id)}><span title={t.file_name}>{t.file_name}</span><small>{t.rows + ' dòng · ' + t.cols + ' cột · ' + t.at}</small></button></li>
      ))}</ul>
    </section>
  );
}
