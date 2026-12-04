/* Thanh trái bản gọn (prototype tabs L3748 + html.lite): 4 mục Bảng, Trợ lý (AI toàn trang), Phiên bản, Nhật ký. */
import { type MouseEvent, useRef } from 'react';
import { useAppState } from '@/store';
import { setView } from '@/store/actions/flow';
import type { ViewType } from '@/types';
import { RAIL_ICONS } from '@/components/common/Icons';
import { useHighlight } from '@/components/common/Fx';

/** Kiểu dock macOS (nhẹ): mục gần con trỏ to lên một chút, xa dần thì nhỏ lại. */
function magnify(e: MouseEvent<HTMLElement>): void {
  const box = e.currentTarget;
  if (getComputedStyle(box).flexDirection !== 'column' || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  box.querySelectorAll<HTMLElement>('.ri').forEach((b) => {
    const r = b.getBoundingClientRect(), d = Math.abs(e.clientY - (r.top + r.height / 2));
    b.style.transform = 'scale(' + (1 + 0.08 * Math.max(0, 1 - d / 80)).toFixed(3) + ')';
  });
}
const unmagnify = (e: MouseEvent<HTMLElement>): void => e.currentTarget.querySelectorAll<HTMLElement>('.ri').forEach((b) => { b.style.transform = ''; });

const ITEMS: [v: 'grid' | 'ai' | 'ver' | 'log', label: string][] = [['grid', 'Bảng'], ['ai', 'Trợ lý'], ['ver', 'Phiên bản'], ['log', 'Nhật ký']];

/** `onImport`: chỉ truyền ở bước rà soát của luồng "mẫu báo cáo khác" (Rail không có mục Nhập file ở các màn khác). Khi có, mục "Nhập file" hiện đầu thanh,
    đang sáng, bấm vào để quay lại màn thả file; các mục còn lại không sáng vì chưa có báo cáo nào được nạp. */
export function Rail({ onImport }: { onImport?: () => void }): JSX.Element {
  const view = useAppState((s) => s.view);
  const on = (v: ViewType): boolean => !onImport && view === v;
  const ref = useRef<HTMLElement>(null);
  useHighlight(ref, '.ri.on', [view, !!onImport]);
  return (
    <nav className="rail fxhl" aria-label="Điều hướng" ref={ref} onMouseMove={magnify} onMouseLeave={unmagnify}>
      {onImport && <button className="ri on" data-act="view" data-v="import" onClick={onImport} title="Nhập file" aria-current="page">{RAIL_ICONS.import}Nhập file</button>}
      {ITEMS.map(([v, label]) => (
        <button key={v} className={'ri' + (v === 'ai' ? ' riasv' : '') + (on(v) ? ' on' : '')} data-act="view" data-v={v} onClick={() => setView(v)} title={label} aria-current={on(v) ? 'page' : undefined}>
          {RAIL_ICONS[v]}{label}
        </button>
      ))}
    </nav>
  );
}
