import '../styles/boards.css';
import { Navigate, Route, Routes } from 'react-router-dom';
import { dataPaths } from '../paths';
import { BoardPage } from './BoardPage';
import { BoardsLayout } from './BoardsLayout';
import { TemplatesPage } from './TemplatesPage';
import { WorkspacePage } from './WorkspacePage';

/**
 * Databoards: `/data/boards` (the workspace: Following, My boards, Department, Group, Recently deleted),
 * `/data/boards/templates` (the gallery), `/data/boards/:id` (a board's report view; `?page=` and the slicers in the
 * address, names only). The boards panel and the "New board" sheet are shared by all three (`BoardsLayout`).
 */
export default function BoardsModule() {
  return (
    <Routes>
      <Route element={<BoardsLayout />}>
        <Route index element={<WorkspacePage />} />
        <Route path="templates" element={<TemplatesPage />} />
        <Route path=":id" element={<BoardPage />} />
        <Route path="*" element={<Navigate to={dataPaths.boards} replace />} />
      </Route>
    </Routes>
  );
}
