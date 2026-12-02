/* Đưa bảng đã chuyển (luồng "mẫu báo cáo khác") vào Bảng tính 49 cột như bình thường. Cột của mẫu được ghép với cột của bảng theo tên
   (không phân biệt hoa thường/dấu); cột mẫu không có trong bảng 49 cột thì bỏ qua và được đếm lại để báo cho người dùng.
   Chỉ nạp vào bộ nhớ của trình duyệt: không tạo phiên trên máy chủ, nên chưa lưu bản nháp và tải lại trang sẽ mất. */
import { castDraft } from 'immer';
import { FIELDS } from '@/data/constants';
import { fold } from '@/lib/draftCols';
import { mutate, toast, withSuppressedDraftSync } from '@/store';
import type { FieldId, Row, StageState } from '@/types';

type Text = Record<string, string>;

/** Cột của bảng đã chuyển → mã cột của Bảng tính (null = không có cột tương ứng). */
export function gridColumns(targets: readonly string[]): (FieldId | null)[] {
  const byName = new Map<string, FieldId>();
  FIELDS.forEach((f) => { const k = fold(f.name); if (!byName.has(k)) byName.set(k, f.id); });
  const used = new Set<FieldId>();
  return targets.map((t) => { const id = byName.get(fold(t)) ?? null; if (!id || used.has(id)) return null; used.add(id); return id; });
}

export function buildRows(targets: readonly string[], rows: readonly string[][]): { rows: Row[]; matched: number; skipped: string[] } {
  const ids = gridColumns(targets);
  const skipped = targets.filter((_t, c) => !ids[c]);
  const out = rows.map((cells, i): Row => {
    const t: Text = {};
    ids.forEach((id, c) => { if (id) t[id] = cells[c] ?? ''; });
    const ma = t.ma ?? '', top = ma.split('.').slice(0, 2).join('.');
    const r = {
      i, ma, viec: t.viec ?? '', key: ma || 'R' + (i + 1), g: top || 'Khác', real: true, dup: false, isNew: false, tplRow: i + 3,
      rawStatus: '', rawProgress: '', rawPhase: '', labels: t.mang ?? '', jira: { pic: '', po: '', gdk: '' },
      pic: t.pic ?? '', po: t.po ?? '', tl: '', poField: '', idOnly: false, pr: [], prw: {}, comment: '', updated: '', tags: [],
      done: 0, total: 12, reasons: {}, ai: {}, ovr: {}, stages: Array.from({ length: 12 }, (): StageState => 'todo')
    } as Row;
    Object.assign(r, t, { ma, viec: t.viec ?? '' });
    return r;
  });
  return { rows: out, matched: ids.filter(Boolean).length, skipped };
}

/** Nạp bảng vào Bảng tính và chuyển sang màn Bảng. */
export function openInGrid(targets: readonly string[], rows: readonly string[][], fileName: string): { matched: number; skipped: string[] } {
  const b = buildRows(targets, rows);
  withSuppressedDraftSync(() => mutate((d) => {
    d.allRows = castDraft(b.rows);
    d.realOnly = true; d.newCodes = 'added'; d.dupMerged = true; d.unsorted = [];
    d.sessionId = null; d.fileName = fileName; d.fileCols = [...targets]; d.groups = []; d.orphans = []; d.blockers = []; d.warnings = [];
    d.sel = null; d.range = null; d.colFilter = {}; d.sort = null; d.search = ''; d.onlyFix = false; d.collapsed = {};
    d.fmt = {}; d.wrap = {}; d.touched = {}; d.log = []; d.logSeq = 0; d.editWk = null; d.openedVer = null; d.exported = null;
    d.loaded = true; d.modal = null; d.importing = null; d.replaceFile = false; d.busy = false; d.view = 'grid';
    toast(d, `Đã mở ${b.rows.length} dòng ở Bảng tính` + (b.skipped.length ? `. ${b.skipped.length} cột của mẫu không có trong bảng 49 cột nên không hiện: ${b.skipped.slice(0, 3).join(', ')}` : ''));
  }, { resetUndo: true }));
  return { matched: b.matched, skipped: b.skipped };
}
