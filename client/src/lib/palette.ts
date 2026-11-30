/* Bảng màu pastel cho biểu đồ (phương án E đã chốt 30/11): mỗi màu là một dải từ tông sáng (a) tới tông pastel đậm (b).
   b: màu đặc cho chấm chú thích, viền, thanh mảnh. grad(): dải màu cho cột, thanh, vòng donut.
   soft: nền thẻ số / chip; ink: chữ trên nền soft (đủ tương phản để đọc). Nút bấm và màu magenta thương hiệu không dùng bảng này. */

export interface Hue { a: string; b: string; soft: string; ink: string }

export const PAL = {
  mag: { a: '#F5BCD5', b: '#C2457F', soft: '#FAE1EC', ink: '#9C2A60' },
  amb: { a: '#F9DA9C', b: '#DE9520', soft: '#FCEBCB', ink: '#7E5100' },
  grn: { a: '#B4E6C9', b: '#2FA06C', soft: '#DCF2E5', ink: '#1A6B42' },
  red: { a: '#F6BDB5', b: '#D5503F', soft: '#FBDFDB', ink: '#9E2A22' },
  blue: { a: '#CBD1F7', b: '#5F6FD9', soft: '#E6E9FC', ink: '#3341A8' },
  violet: { a: '#DDCCF6', b: '#9A6BDB', soft: '#EFE7FB', ink: '#5B34C8' },
  sky: { a: '#C3E3F4', b: '#3F9FCF', soft: '#E3F2FA', ink: '#1F6A8F' },
  teal: { a: '#BBE6DF', b: '#26A193', soft: '#DFF4F0', ink: '#15695F' },
  grey: { a: '#E6E2EE', b: '#B4AECB', soft: '#EEEBF5', ink: '#5A5468' },
} satisfies Record<string, Hue>;

const BY_B = new Map<string, Hue>(Object.values(PAL).map((h) => [h.b.toUpperCase(), h]));

/** Dải màu cho cột / thanh: màu đặc của bảng (PAL.x.b) thành dải a → b; màu khác giữ nguyên. dir: '180deg' cột đứng (sáng ở trên), '90deg' thanh ngang. */
export function grad(color: string, dir = '180deg'): string {
  const h = BY_B.get(color.toUpperCase());
  return h ? 'linear-gradient(' + dir + ',' + h.a + ',' + h.b + ')' : color;
}

/** Một đoạn của vòng donut (conic-gradient) từ from% tới to%: dải a → b trong đoạn. */
export function arc(color: string, from: number, to: number): string {
  const h = BY_B.get(color.toUpperCase());
  return h ? h.a + ' ' + from.toFixed(2) + '%,' + h.b + ' ' + to.toFixed(2) + '%' : color + ' ' + from.toFixed(2) + '% ' + to.toFixed(2) + '%';
}
