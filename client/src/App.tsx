/* Khung ứng dụng (prototype render L5617): thanh trên, `.shell` = Rail + `.scol`, các lớp nổi.
   Màn nhập file không có Rail. Các lớp nổi của bảng nằm ngoài `.gridwrap` (CSS zoom/transform làm hỏng position:fixed). */
import { useEffect } from 'react';
import { getState, useAppState } from '@/store';
import { initStage1Bootstrap } from '@/store/actions/flow';
import { setMenu } from '@/store/actions/grid';
import { useKeyboard } from '@/hooks/useKeyboard';
import { useGridResize } from '@/hooks/useGridResize';
import { TopBar } from '@/components/layout/TopBar';
import { Rail } from '@/components/layout/Rail';
import { StatusBar } from '@/components/layout/StatusBar';
import { Toast } from '@/components/layout/Toast';
import { AiFab } from '@/components/layout/AiFab';
import { EditBanner } from '@/components/layout/EditBanner';
import { FormatBar } from '@/components/grid/FormatBar';
import { SelBar } from '@/components/grid/SelBar';
import { Grid } from '@/components/grid/Grid';
import { CardBoard } from '@/components/grid/CardBoard';
import { useGridMode } from '@/store/gridMode';
import { backToFiles, useConvertUi } from '@/store/convertUi';
import { PickerPop } from '@/components/grid/PickerPop';
import { FillHandle } from '@/components/grid/FillHandle';
import { AgentCursor } from '@/components/grid/AgentCursor';
import { FindCard } from '@/components/layers/FindCard';
import { PECard } from '@/components/layers/PECard';
import { FilterPopup } from '@/components/layers/FilterPopup';
import { ContextMenu } from '@/components/layers/ContextMenu';
import { Spotlight } from '@/components/layers/Spotlight';
import { ExportModal } from '@/components/modals/ExportModal';
import { AiDoneModal } from '@/components/modals/AiDoneModal';
import { ProjectPopout } from '@/components/modals/ProjectPopout';
import { HelpDrawer } from '@/components/modals/HelpDrawer';
import { AiAssistantPanel } from '@/components/panels/AiAssistantPanel';
import { AiTracePanel } from '@/components/panels/AiTracePanel';
import { TplConfigPanel } from '@/components/panels/TplConfigPanel';
import { Shimmer } from '@/components/common/Fx';
import { ImportView } from '@/views/Import/ImportView';
import { VersionsView } from '@/views/Versions/VersionsView';
import { TableVersions } from '@/views/Custom/TableVersions';
import { isCustomTemplate } from '@/data/constants';
import { LogView } from '@/views/Log/LogView';
import { AssistantView } from '@/views/Assistant/AssistantView';

/** Bấm ra ngoài menu thì đóng menu (prototype L5966); nút mở menu tự bật/tắt nên bỏ qua. */
export function onOutsideClick(ev: MouseEvent): void {
  const t = ev.target as HTMLElement | null;
  if (getState().menu && t && !t.closest('.menu, [aria-haspopup], [data-act="menu"]')) setMenu(null);
}

export function App(): JSX.Element {
  const s = useAppState((x) => x), mode = useGridMode((x) => x.m), cvReview = useConvertUi((x) => !!x.review);
  const onImp = !s.restoringSession && (!s.loaded || s.view === 'import' || !!s.importing);
  useKeyboard();
  useGridResize();

  /* kỳ báo cáo, lịch sử nhập file, cấu hình mapping: lấy từ máy chủ một lần khi mở trang */
  useEffect(() => { void initStage1Bootstrap(); }, []);
  useEffect(() => { document.addEventListener('click', onOutsideClick, true); return () => document.removeEventListener('click', onOutsideClick, true); }, []);
  useEffect(() => { document.body.classList.toggle('onimp', onImp); }, [onImp]);
  useEffect(() => { if (getState().menu) setMenu(null); }, [s.view]);
  /* không còn hiệu ứng đổi màn: chuyển Mapping → Bảng bằng hiệu ứng làm bảng lớn bị giật */

  const grid = s.view === 'grid' && s.loaded, cards = grid && mode === 'the';
  /* màn Trợ lý đã là AI toàn trang: không mở thêm khung AI bên phải */
  const panel = s.view === 'ai' && s.panel === 'ai' ? null : s.panel === 'ai' ? <AiAssistantPanel /> : s.panel === 'aitrace' ? <AiTracePanel /> : s.panel === 'tvcfg' ? <TplConfigPanel /> : null;
  const main = (
    <main>
      {s.restoringSession ? <div className="restoring" role="status" aria-live="polite"><Shimmer>Đang khôi phục phiên làm việc…</Shimmer></div> : onImp ? <ImportView /> : s.view === 'ver' ? (isCustomTemplate() ? <TableVersions /> : <VersionsView />) : s.view === 'log' ? <LogView /> : s.view === 'ai' ? <AssistantView /> : cards ? <CardBoard /> : <Grid />}
      {panel}
    </main>
  );
  return (
    <>
      <TopBar />
      {onImp && !cvReview ? main : onImp ? (
        /* bước rà soát của luồng "mẫu báo cáo khác": có Rail bên trái, khung Trợ lý bên phải nằm trong ConvertReview */
        <div className="shell"><Rail onImport={backToFiles} /><div className="scol">{main}</div></div>
      ) : (
        <div className="shell">
          <Rail />
          <div className="scol">
            <EditBanner />
            {grid && <><FormatBar />{!cards && <SelBar />}</>}
            {main}
            <StatusBar />
          </div>
        </div>
      )}
      <ExportModal /><AiDoneModal /><ProjectPopout /><HelpDrawer />
      <PickerPop /><FilterPopup /><ContextMenu /><FindCard /><PECard /><FillHandle /><AgentCursor />
      <Toast /><Spotlight />
      {!onImp && <AiFab />}
    </>
  );
}
