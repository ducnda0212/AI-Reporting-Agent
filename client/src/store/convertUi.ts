/* Trạng thái giao diện của luồng "mẫu báo cáo khác". Kết quả AI nối cột, bản nháp đang rà soát và hội thoại với trợ lý nằm ở đây
   (không ở state cục bộ của màn nhập file) vì khi vào bước rà soát App đổi khung (thêm Rail bên trái) và màn nhập file được dựng lại,
   và vì bước 3 có thể quay lại bước rà soát mà không mất gì. Không chứa dữ liệu báo cáo, không đụng store của luồng Jira. */
import { create } from 'zustand';
import type { ChatMsg, ConvAnalysis, MappingItem, ReviewItem, SavedConvert, Sheets } from '@/lib/convert';

export interface ConvertDraft { items: ReviewItem[]; msgs: ChatMsg[]; assisted: boolean }
export interface ConvertSession {
  res: ConvAnalysis; src: File; tpl: File; sheets: Sheets;
  saved: SavedConvert | null;           // cách chuyển đã lưu khớp bố cục hai file này (dùng lại thẳng)
  step: 'review' | 'run';
  draft: ConvertDraft | null;
  mapping: MappingItem[];               // cách nối chốt ở bước rà soát, bước 3 chạy trên đây
}

export const useConvertUi = create<{ review: ConvertSession | null }>(() => ({ review: null }));
export const startConvert = (res: ConvAnalysis, src: File, tpl: File, saved: SavedConvert | null, sheets: Sheets): void =>
  useConvertUi.setState({ review: { res, src, tpl, sheets, saved, step: 'review', draft: null, mapping: [] } });
export const patchConvert = (p: Partial<ConvertSession>): void => useConvertUi.setState((s) => (s.review ? { review: { ...s.review, ...p } } : s));
export const endConvert = (): void => useConvertUi.setState({ review: null });
