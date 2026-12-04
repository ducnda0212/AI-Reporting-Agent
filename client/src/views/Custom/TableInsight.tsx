/* Insight của bảng mẫu riêng: tính từ bảng đang mở, không gọi AI. */
import { FIELDS } from '@/data/constants';
import { shownRows } from '@/lib/customTables';
import { tableInsights } from '@/lib/tableInsight';
import { useAppState } from '@/store';
import '@/styles/custom-table.css';

const num = (n: number): string => n.toLocaleString('vi-VN', { maximumFractionDigits: 2 });

export function TableInsight({ onAsk }: { onAsk: (q: string) => void }): JSX.Element {
  const s = useAppState((x) => x), rows = shownRows(s), list = tableInsights(FIELDS.map((f) => f.name), rows);
  return (
    <div className="ct-ins">
      <p className="ct-sum"><b>{rows.length}</b> dòng · <b>{FIELDS.length}</b> cột</p>
      {!list.length && <p className="ct-muted">Chưa có cột phân loại, số hoặc ngày để tóm tắt.</p>}
      {list.map((x, k) => (
        <section key={k} className="ct-card">
          <button type="button" className="ct-h" onClick={() => onAsk('Phân tích cột “' + x.col + '”')} title="Hỏi Trợ lý về cột này">{x.col}</button>
          {x.kind === 'group' && <ul>{x.items.map(([value, n]) => <li key={value}><span title={value}>{value}</span><i style={{ width: Math.round((100 * n) / x.items[0][1]) + '%' }} /><b>{n}</b></li>)}</ul>}
          {x.kind === 'number' && <p>Tổng <b>{num(x.sum)}</b> · trung bình <b>{num(x.avg)}</b> · từ {num(x.min)} đến {num(x.max)}</p>}
          {x.kind === 'date' && <p>Sớm nhất <b>{x.first}</b> · muộn nhất <b>{x.last}</b></p>}
          {x.empty > 0 && <small className="ct-muted">{x.empty} ô trống</small>}
        </section>
      ))}
    </div>
  );
}
