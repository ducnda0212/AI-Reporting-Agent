/* Chế độ xem ở Bước 2: 'bang' (bảng 49 cột, mặc định) hoặc 'the' (thẻ). Chỉ là cách xem,
   không đổi dữ liệu hay cột của mẫu. Chế độ Thẻ có thêm cách chia cột và cách sắp xếp.
   Nhớ lựa chọn trong localStorage của máy này. */
import { create } from 'zustand';
import { lsGet, lsJson, lsSet } from '@/store';

export type GridMode = 'bang' | 'the';
export type CardGroup = 'td' | 'tt' | 'rui' | 'g' | 'pic';
export type CardSort = 'han' | 'han_xa' | 'ma' | 'ten' | 'pic';

const KEY = 'pmo-grid-mode-v1', KEY_CARD = 'pmo-card-view-v1';
const GROUPS: CardGroup[] = ['td', 'tt', 'rui', 'g', 'pic'], SORTS: CardSort[] = ['han', 'han_xa', 'ma', 'ten', 'pic'];
const saved = lsJson<{ group: CardGroup; sort: CardSort }>(KEY_CARD);

export const useGridMode = create<{ m: GridMode; group: CardGroup; sort: CardSort }>(() => ({
  m: lsGet(KEY) === 'the' ? 'the' : 'bang',
  group: saved.group && GROUPS.includes(saved.group) ? saved.group : 'td',
  sort: saved.sort && SORTS.includes(saved.sort) ? saved.sort : 'han'
}));

export function setGridMode(m: GridMode): void {
  useGridMode.setState({ m });
  lsSet(KEY, m);
}
export function setCardView(p: Partial<{ group: CardGroup; sort: CardSort }>): void {
  useGridMode.setState(p);
  const { group, sort } = useGridMode.getState();
  lsSet(KEY_CARD, JSON.stringify({ group, sort }));
}
