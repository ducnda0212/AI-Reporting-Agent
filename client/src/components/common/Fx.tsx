/* Hiệu ứng dùng chung (v2), dựng lại theo cách Animate UI chuyển động (Sliding Number, Highlight) bằng React + CSS của dự án, không thêm thư viện.
   Render ở máy chủ / test (không có trình duyệt) hoặc máy bật "giảm chuyển động": hiện thẳng kết quả cuối, chữ giữ nguyên để test so chuỗi. */
import { type DependencyList, type RefObject, useEffect, useLayoutEffect, useState } from 'react';
import { inBrowser } from '@/store';

const reduced = (): boolean => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
const useIsoLayout = typeof window === 'undefined' ? useEffect : useLayoutEffect;

/** Số trượt từng chữ số khi đổi giá trị. Cột 0–9 vẽ bằng CSS (::before) nên khi chép chữ hay đọc màn hình chỉ có số thật. `from0`: lần đầu hiện thì trượt từ 0 lên (số vừa tìm thấy). Chuỗi không phải số thì hiện nguyên. */
export function SlidingNumber({ value, from0 = false }: { value: number | string; from0?: boolean }): JSX.Element {
  const text = String(value);
  const num = /^\d+$/.test(text);
  const anim = inBrowser() && num && !reduced();
  const [shown, setShown] = useState(anim && from0 ? text.replace(/\d/g, '0') : text);
  useEffect(() => {
    if (!anim) return;
    const id = requestAnimationFrame(() => setShown(text));   // khung sau mới đổi để chữ số kịp trượt
    return () => cancelAnimationFrame(id);
  }, [anim, text]);
  if (!anim) return <>{text}</>;
  return (
    <span className="fxn">
      <span className="fxn-sr">{text}</span>
      {shown.split('').map((d, k) => (
        <span key={shown.length - k} className="fxn-d" data-d={d} aria-hidden="true"><span className="fxn-col" style={{ transform: 'translateY(' + -Number(d) * 10 + '%)' }} /></span>
      ))}
    </span>
  );
}

/** Nền trượt theo mục đang chọn (Animate UI Highlight / Tabs): đo phần tử khớp `selector` trong `ref`
    rồi đặt --hl-x, --hl-rx (khoảng cách tới mép phải), --hl-y, --hl-w, --hl-h cho khung, và data-hl-dir (r/l)
    theo hướng vừa trượt; CSS vẽ nền bằng ::before, cạnh phía trước đi trước nên nền co giãn khi trượt. */
export function useHighlight(ref: RefObject<HTMLElement>, selector: string, deps: DependencyList): void {
  useIsoLayout(() => {
    const box = ref.current;
    if (!box) return;
    const place = (): void => {
      const on = box.querySelector<HTMLElement>(selector);
      if (!on) { box.classList.remove('hl-on'); return; }
      const was = parseFloat(box.style.getPropertyValue('--hl-x'));
      if (!Number.isNaN(was) && was !== on.offsetLeft) box.dataset.hlDir = on.offsetLeft > was ? 'r' : 'l';
      box.style.setProperty('--hl-x', on.offsetLeft + 'px');
      box.style.setProperty('--hl-rx', box.clientWidth - on.offsetLeft - on.offsetWidth + 'px');
      box.style.setProperty('--hl-y', on.offsetTop + 'px');
      box.style.setProperty('--hl-w', on.offsetWidth + 'px');
      box.style.setProperty('--hl-h', on.offsetHeight + 'px');
      if (!box.classList.contains('hl-on')) requestAnimationFrame(() => box.classList.add('hl-on', 'hl-ready'));
    };
    place();
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(place) : null;
    ro?.observe(box);
    return () => ro?.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

/** Chữ có vệt sáng chạy qua khi đang xử lý (Animate UI Shimmering Text). */
export const Shimmer = ({ children }: { children: string }): JSX.Element => <span className="shimmer">{children}</span>;
