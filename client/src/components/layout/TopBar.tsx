/* Thanh trên (prototype topBar L3702 + navBtns L10695 + weekPicker L7857 + testMenu L6943 + themeBtn L7797), bản gọn 3 bước. */
import { useMemo, useRef, useState } from 'react';
import { activeWkOf } from '@/lib/cell';
import { diffSnap, snapshot } from '@/lib/versions';
import { currentTheme } from '@/lib/theme';
import { navTarget, rowsOf, useAppState } from '@/store';
import { curStep, fillCount, goStep, navGo, setModal, themeToggle, type Step } from '@/store/actions/flow';
import { setMenu } from '@/store/actions/grid';
import { helpOpenPanel } from '@/store/actions/help';
import { wkHist, wkOpen } from '@/store/actions/versions';
import type { AppState, NavSnap, WeekKey } from '@/types';
import { IcCal, IcChevDown, IcHelp, IcNav, IcTheme, IcWkChev } from '@/components/common/Icons';
import { SlidingNumber, useHighlight } from '@/components/common/Fx';

const NAV_NAME: Record<string, string> = { import: 'Nhập file', grid: 'Bảng', ai: 'Trợ lý AI', log: 'Nhật ký' };
function navName(sn: NavSnap): string {
  if (sn.view === 'ver') return sn.vlView === 'cmp' ? 'So sánh 2 bản' : sn.vlView === 'one' ? 'Xem một phiên bản' : 'Phiên bản';
  return NAV_NAME[sn.view] || 'màn trước';
}

/** ‹ › chỉ hiện khi có màn mở được thật (navTarget); chưa có thì ẩn cả cụm thay vì để hai nút mờ. */
function NavBtns({ s }: { s: AppState }): JSX.Element | null {
  const b = s.nav.st[navTarget(s, -1)], f = s.nav.st[navTarget(s, 1)];
  if (!b && !f) return null;
  return (
    <div className="tnav">
      <button onClick={() => navGo(-1)} disabled={!b} title={b ? 'Quay lại: ' + navName(b) + ' (Alt+←)' : 'Chưa có màn trước'} aria-label="Quay lại"><IcNav d={-1} /></button>
      <button onClick={() => navGo(1)} disabled={!f} title={f ? 'Tiến tới: ' + navName(f) + ' (Alt+→)' : 'Chưa có màn kế'} aria-label="Tiến tới"><IcNav d={1} /></button>
    </div>
  );
}

/* tuần báo cáo lấy từ máy chủ (GET /cycles/active) và trạng thái chốt của từng tuần */
type Wk = { k: WeekKey; t: string; r: string; cur?: boolean; future?: boolean };
const wkList = (s: AppState): Wk[] => s.weeks.map((w) => ({ k: w.k as WeekKey, t: 'Tuần ' + w.k.slice(1), r: w.range, cur: w.cur, future: w.future }));
function wkSt(s: AppState, w: Wk): [string, string] {
  const vs = s.versions.filter((v) => v.wk === w.k);
  return w.future ? ['fut', 'Chưa mở'] : w.cur ? (vs.length ? ['ok', 'Đã chốt Bản ' + vs[0].v] : ['cur', 'Đang làm']) : vs.length ? ['ok', 'Đã chốt Bản ' + vs[0].v] : ['fut', 'Chưa chốt'];
}
function WeekPicker({ s }: { s: AppState }): JSX.Element | null {
  const L = wkList(s), cur = L.find((w) => w.cur);
  if (!cur) return null;
  const open = s.menu === 'week', st = wkSt(s, cur), prev = L[L.indexOf(cur) - 1], next = L[L.indexOf(cur) + 1];
  const [yy, mm] = s.cycleId.split('_'); // theo kỳ: ngày 31 có thể thuộc Tuần 1 tháng sau
  return (
    <div className="wkp">
      <button className="wkn" onClick={() => prev && wkOpen(prev.k)} disabled={!prev} title={prev ? 'Tuần trước (' + prev.t + (s.versions.some((v) => v.wk === prev.k) ? ', đã chốt)' : ', chưa chốt)') : 'Chưa có tuần trước'} aria-label="Tuần trước"><IcWkChev d={-1} /></button>
      <span className="mwrap">
        <button className="wkb" onClick={() => setMenu('week')} aria-haspopup="true" aria-expanded={open} aria-label={'Kỳ báo cáo: ' + cur.t + ' tháng ' + +mm + ', ' + cur.r}>
          <IcCal /><span className="wkt"><b>{cur.t + ' · Th' + +mm}</b><small>{cur.r}</small></span><span className={'wkst ' + st[0]}>{st[1]}</span><IcChevDown />
        </button>
        {open && (
          <div className="menu wkm" data-stop="1" role="dialog" aria-label="Chọn kỳ báo cáo">
            <div className="wkh"><b>{'Tháng ' + +mm + ' · ' + yy}</b><span>Báo cáo tuần, chốt mỗi thứ Sáu</span></div>
            <div className="wkl">
              {L.map((w) => {
                const I = wkSt(s, w), on = !!w.cur;
                return (
                  <button key={w.k} className={'wkr' + (on ? ' on' : '')} onClick={() => !w.future && wkOpen(w.k)} disabled={w.future} aria-current={on ? 'true' : undefined}>
                    <span className="wkno">{w.t.replace('Tuần ', 'T')}</span>
                    <span className="wkrt"><b>{w.t}</b><small>{w.r}</small></span>
                    <span className={'wks ' + I[0]}>{I[1]}</span>
                    <span className="wkck" aria-hidden="true">{on ? '✓' : ''}</span>
                  </button>
                );
              })}
            </div>
            <div className="wkf"><span>Bấm một tuần đã chốt để xem lại hoặc sửa tiếp</span><button className="alink" onClick={wkHist}>Lịch sử phiên bản</button></div>
          </div>
        )}
      </span>
      <button className="wkn" disabled={!next || next.future} title={next ? next.t + ' chưa mở' : 'Chưa có tuần sau'} aria-label="Tuần sau"><IcWkChev d={1} /></button>
    </div>
  );
}

function ThemeBtn(): JSX.Element {
  const [dark, setDark] = useState(() => currentTheme() === 'dark');
  const t = dark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối';
  return <button className="ticon" onClick={() => setDark(themeToggle() === 'dark')} title={t} aria-label={t}><IcTheme dark={dark} /></button>;
}

export function TopBar(): JSX.Element {
  const s = useAppState((x) => x);
  const L = s.loaded, lc = s.versions.find((v) => v.wk === activeWkOf(s));
  /* quét toàn bảng: chỉ tính lại khi dữ liệu đổi, không phải mỗi lần chọn ô / ghi nhật ký */
  const { allRows, newCodes, dupMerged, realOnly, phaseBucket, versions } = s;
  const [c3, chg] = useMemo(() => [fillCount(s), lc && lc.snap ? diffSnap(lc.snap, snapshot(rowsOf(s), s, s.allRows)) : null] as const,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [L, allRows, newCodes, dupMerged, realOnly, phaseBucket, versions]);
  const d1 = L, d3 = L && c3 === 0, d4 = !!(lc && lc.exported && chg && !chg.length);
  const now: Step = !d1 ? 1 : !d3 ? 3 : 4, cs = curStep(s);
  const stepsRef = useRef<HTMLElement>(null);
  useHighlight(stepsRef, '.stp.cur', [cs, L, c3]);
  const onImp = !L || s.view === 'import' || !!s.importing;
  const stp = (n: Step, label: string, done: boolean, cnt: number): JSX.Element => {
    const off = n > 1 && !L && !s.impHist.length; // chưa có file nào để mở: bước 2, 3 khoá nhưng vẫn bấm được để được báo lý do (goStep hiện thông báo)
    return (
    <button className={'stp' + (done ? ' done' : now === n ? ' now' : '') + (cs === n ? ' cur' : '') + (off ? ' lock' : '')} onClick={() => goStep(n)} aria-current={cs === n ? 'step' : undefined}
      aria-disabled={off || undefined} title={off ? label + ': nhập file ở Bước 1 trước' : label + (n === 3 && L && c3 ? ': còn ' + c3 + ' ô cần điền hoặc duyệt' : '')}>
      <i>{done ? '✓' : n > 2 ? n - 1 : n}</i><span className="lb">{label}</span>{cnt ? <b><SlidingNumber value={cnt} /></b> : null}
    </button>
    );
  };
  const lnk = (done: boolean): JSX.Element => <span className={'ln' + (done ? ' done' : '')} aria-hidden="true"><i /></span>;
  return (
    <header className="top gut">
      <div className="tbrand"><img src="/logo.png" alt="" width="28" height="28" /><span>PMO Reporting</span></div>
      <NavBtns s={s} /><span className="tdiv" />
      {!onImp && <WeekPicker s={s} />}
      <nav className="tsteps fxhl" aria-label="Các bước" ref={stepsRef}>
        {stp(1, 'Nhập file', d1, 0)}{lnk(d1)}
        {stp(3, 'Bảng điền & duyệt', d3, 0)}{lnk(d3)}   {/* bỏ số đếm trên nút; số ô còn phải điền / duyệt chỉ hiện khi rê chuột */}
        {stp(4, 'Chốt & xuất', d4, 0)}
      </nav>
      <div className="tact">
        <ThemeBtn />
        <button className="ticon" onClick={helpOpenPanel} title="Hướng dẫn sử dụng" aria-label="Hướng dẫn sử dụng"><IcHelp /></button>
        {L && <button className={'btn' + (cs >= 3 ? ' pri' : '')} data-act="modal" data-m="export" onClick={() => setModal('export')}>Xuất báo cáo</button>}
      </div>
    </header>
  );
}
