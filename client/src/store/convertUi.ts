/* Trạng thái giao diện của luồng "mẫu báo cáo khác". Kết quả AI nối cột, bản nháp đang rà soát và hội thoại với trợ lý nằm ở đây
   (không ở state cục bộ của màn nhập file) vì khi vào bước rà soát App đổi khung (thêm Rail bên trái) và màn nhập file được dựng lại,
   và vì bước 3 có thể quay lại bước rà soát mà không mất gì. Không chứa dữ liệu báo cáo, không đụng store của luồng Jira. */
import { create } from 'zustand';
import type { ChatMsg, ConvAnalysis, JournalEvent, MappingItem, ReviewItem, SavedConvert, Sheets } from '@/lib/convert';

export interface ConvertDraft { items: ReviewItem[]; msgs: ChatMsg[]; assisted: boolean; forwarded?: boolean; events?: JournalEvent[] }  // forwarded: đã tự chuyển sang bước 3 một lần, quay lại thì không tự chuyển nữa
export interface ConvertSession {
  res: ConvAnalysis; src: File; tpl: File; sheets: Sheets;
  saved: SavedConvert | null;           // cách chuyển đã lưu khớp bố cục hai file này (dùng lại thẳng)
  step: 'review' | 'run';
  draft: ConvertDraft | null;
  mapping: MappingItem[];               // cách nối chốt ở bước rà soát, bước 3 chạy trên đây
}

/** Hai file đang chọn ở bước 1: quay lại từ bước rà soát thì mở lại đúng màn xem trước hai file này. */
export interface ConvertFiles { src: File; tpl: File; sheets: Sheets }

export const useConvertUi = create<{ review: ConvertSession | null; files: ConvertFiles | null }>(() => ({ review: null, files: null }));
export const startConvert = (res: ConvAnalysis, src: File, tpl: File, saved: SavedConvert | null, sheets: Sheets): void =>
  useConvertUi.setState({ review: { res, src, tpl, sheets, saved, step: 'review', draft: null, mapping: [] }, files: null });
/** Quay về bước 1 nhưng giữ hai file và sheet đã chọn. */
export const backToFiles = (): void => useConvertUi.setState((s) => ({ review: null, files: s.review ? { src: s.review.src, tpl: s.review.tpl, sheets: s.review.sheets } : s.files }));
export const clearFiles = (): void => useConvertUi.setState({ files: null });
export const patchConvert = (p: Partial<ConvertSession>): void => useConvertUi.setState((s) => (s.review ? { review: { ...s.review, ...p } } : s));
export const endConvert = (): void => useConvertUi.setState({ review: null });
