import { createElement, memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';

/* Cuộn và hiện câu trả lời kiểu ChatGPT (phương án F2 đã chốt), dùng chung cho khung Trợ lý AI và màn Trợ lý toàn trang.
   - Gửi câu hỏi: câu hỏi trượt lên đầu khung MỘT lần; phía dưới chừa khoảng trống (spacer) để câu trả lời hiện vào.
     Trả lời và hiện chữ xong thì khoảng trống thu lại (trượt mềm), không để một vùng trống dài dưới câu trả lời ngắn.
   - Mở khung: màn chào đứng ở đầu; đã có hội thoại thì câu hỏi mới nhất ở đầu khung (không nhảy xuống cuối).
   - Câu trả lời về: KHÔNG tự cuộn. Chữ hiện ra từng cụm 2–4 chữ, mờ nhòe rồi rõ; xong chữ thì insight, dòng nguồn, gợi ý mới vào.
   - Còn nội dung phía dưới thì hiện nút ↓. Đang hiện chữ thì nút gửi thành ■ "Hiện hết".
   Chỉ bọc chữ trong các khối HTML của câu trả lời (class .rvh, do dangerouslySetInnerHTML tạo), không đụng phần React vẽ.
   Người dùng bật "giảm chuyển động" thì hiện ngay, không animation. */

const reduced = (): boolean => typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** Bọc từng chữ trong các khối .rvh bằng span có độ trễ tăng dần theo cụm 2–4 chữ; trả về thời gian (ms) tới khi hiện hết chữ. */
export function revealWords(root: HTMLElement, rnd: () => number = Math.random): number {
  const nodes: Text[] = [];
  root.querySelectorAll<HTMLElement>('.rvh').forEach((h) => {
    const w = h.ownerDocument.createTreeWalker(h, 4 /* NodeFilter.SHOW_TEXT */);
    for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue && n.nodeValue.trim() && !n.parentElement?.closest('button')) nodes.push(n as Text);   // nút gợi ý / chọn có hiệu ứng riêng: không bọc từng chữ (bọc sẽ làm chữ trong nút bị tách và đổi kiểu)
  });
  const words = nodes.reduce((c, n) => c + (n.nodeValue!.match(/\S+/g) || []).length, 0);
  const gap = Math.max(18, Math.min(70, 3200 / Math.max(1, Math.ceil(words / 3))));   // câu dài thì nhanh hơn, tối đa khoảng 3 giây
  const nextSize = (): number => 2 + Math.floor(rnd() * 3);
  let t = 0, inChunk = 0, size = nextSize();
  nodes.forEach((n) => {
    const doc = n.ownerDocument, frag = doc.createDocumentFragment();
    (n.nodeValue!.match(/\s+|\S+\s*/g) || []).forEach((p) => {
      if (!p.trim()) { frag.appendChild(doc.createTextNode(p)); return; }
      const sp = doc.createElement('span');
      sp.className = 'rvw'; sp.style.animationDelay = Math.round(t) + 'ms'; sp.textContent = p;
      frag.appendChild(sp);
      if (++inChunk >= size) { inChunk = 0; size = nextSize(); t += gap; }
    });
    n.parentNode?.replaceChild(frag, n);
  });
  return Math.round(t) + 450;
}

/** HTML câu trả lời (class .rvh để hiện dần). memo: vẽ lại khung không ghi đè HTML, nên các chữ đã bọc để hiện dần không bị mất. */
export const RawHtml = memo(function RawHtml({ html }: { html: string }) {
  return createElement('div', { className: 'rvh', style: { display: 'contents' }, dangerouslySetInnerHTML: { __html: html } });
});

export interface ChatFlow {
  /** gắn vào div trống cuối danh sách tin nhắn */
  spacerRef: RefObject<HTMLDivElement>;
  spacer: number;
  /** còn nội dung bên dưới: hiện nút ↓ */
  down: boolean;
  /** đang hiện dần câu trả lời mới */
  revealing: boolean;
  onScroll: () => void;
  toBottom: () => void;
  /** hiện hết ngay */
  skip: () => void;
}

/** `n`: số lượt hỏi–đáp; `busy`: lượt cuối đang chờ trả lời. Câu trả lời lượt k phải có data-ans={k}. */
export function useChatFlow(scroll: RefObject<HTMLDivElement>, n: number, busy: boolean): ChatFlow {
  const spacerRef = useRef<HTMLDivElement>(null);
  const [spacer, setSpacer] = useState(0), [down, setDown] = useState(false), [revealing, setRevealing] = useState(false), [, setTick] = useState(0);
  const prev = useRef<{ n: number; busy: boolean; el: HTMLDivElement | null } | null>(null), timer = useRef<number | undefined>(undefined), node = useRef<HTMLElement | null>(null);

  const onScroll = useCallback((): void => {
    const el = scroll.current, sp = spacerRef.current; if (!el) return;
    const end = sp ? sp.getBoundingClientRect().top : el.getBoundingClientRect().top + el.scrollHeight - el.scrollTop;
    setDown(end - el.getBoundingClientRect().bottom > 40);
  }, [scroll]);

  /* khoảng trống cuối: đủ để câu hỏi mới nhất nằm ở đầu khung; câu trả lời dài ra thì khoảng trống co lại */
  useLayoutEffect(() => {
    const el = scroll.current, sp = spacerRef.current; if (!el || !sp) return;
    const qs = el.querySelectorAll('.askme'), q = qs[qs.length - 1] as HTMLElement | undefined;
    const need = q ? Math.max(0, Math.round(el.clientHeight - (sp.getBoundingClientRect().top - q.getBoundingClientRect().top) - 28)) : 0;
    if (Math.abs(need - spacer) > 2) setSpacer(need);
  });
  useEffect(() => {
    const f = (): void => setTick((x) => x + 1);
    window.addEventListener('resize', f);
    return () => { window.removeEventListener('resize', f); window.clearTimeout(timer.current); };
  }, []);

  useLayoutEffect(() => {
    const el = scroll.current, p = prev.current; prev.current = { n, busy, el };
    if (!el) return;
    if (!p || p.el !== el || (n !== p.n && !(busy && n === p.n + 1))) {   // mở khung / đổi cuộc trò chuyện / chat mới
      /* màn chào: đứng ở đầu. Có hội thoại: đưa câu hỏi mới nhất lên đầu khung để đọc câu trả lời từ dòng đầu (không nhảy xuống cuối) */
      const qs = n ? el.querySelectorAll('.askme') : null, q = qs ? (qs[qs.length - 1] as HTMLElement | undefined) : undefined;
      el.scrollTop = q ? Math.max(0, el.scrollTop + q.getBoundingClientRect().top - el.getBoundingClientRect().top - 12) : 0;
      onScroll(); return;
    }
    if (busy && n === p.n + 1) {   // vừa gửi: đưa câu hỏi lên đầu khung, một lần
      requestAnimationFrame(() => {
        const qs = el.querySelectorAll('.askme'), q = qs[qs.length - 1] as HTMLElement | undefined; if (!q) return;
        el.scrollTo({ top: el.scrollTop + q.getBoundingClientRect().top - el.getBoundingClientRect().top - 12, behavior: reduced() ? 'auto' : 'smooth' });
      });
      return;
    }
    if (p.busy && !busy && n > 0) {   // câu trả lời vừa về: hiện dần, không cuộn
      const a = el.querySelector<HTMLElement>('[data-ans="' + (n - 1) + '"]');
      if (!a || reduced()) { onScroll(); return; }
      const t = revealWords(a);
      a.style.setProperty('--rv-end', t + 'ms'); a.classList.add('rv'); node.current = a; setRevealing(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => { setRevealing(false); onScroll(); }, t + 1100);
      requestAnimationFrame(onScroll);
    }
  });   // chạy sau mỗi lần vẽ: so với lần trước để biết vừa gửi, vừa có trả lời, hay vừa mở khung

  const toBottom = useCallback((): void => {
    const el = scroll.current, sp = spacerRef.current; if (!el) return;
    const top = sp ? el.scrollTop + sp.getBoundingClientRect().top - el.getBoundingClientRect().bottom + 16 : el.scrollHeight;
    el.scrollTo({ top, behavior: reduced() ? 'auto' : 'smooth' });
  }, [scroll]);
  const skip = useCallback((): void => {
    node.current?.classList.add('rv-skip'); window.clearTimeout(timer.current); setRevealing(false); requestAnimationFrame(onScroll);
  }, [onScroll]);

  return { spacerRef, spacer: busy || revealing ? spacer : 0, down, revealing, onScroll, toBottom, skip };
}
