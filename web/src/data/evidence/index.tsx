import '../styles/evidence.css';
import { Navigate, Route, Routes } from 'react-router-dom';
import { dataPaths } from '../paths';
import { PlaybooksPage } from './PlaybooksPage';
import { ReviewPage } from './ReviewPage';
import { TaskPage } from './task/TaskPage';
import { TrackedPage } from './TrackedPage';

/**
 * Evidence Intelligence (`/data/evidence/*`): the To review queue and a case (`/data/evidence`, `/data/evidence/:id`),
 * tracked tasks, playbooks, and a task's own page (`/data/evidence/tasks/:ref`: KPI tag, evidence gate, comments),
 * which its owner, raiser and watchers open even without Evidence review rights.
 */
export default function EvidenceModule() {
  return (
    <Routes>
      <Route index element={<ReviewPage />} />
      <Route path="tracked" element={<TrackedPage />} />
      <Route path="playbooks" element={<PlaybooksPage />} />
      <Route path="tasks/:ref" element={<TaskPage />} />
      <Route path=":id" element={<ReviewPage />} />
      <Route path="*" element={<Navigate to={dataPaths.evidence} replace />} />
    </Routes>
  );
}
