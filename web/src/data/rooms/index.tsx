import { Navigate, Route, Routes } from 'react-router-dom';
import { dataPaths } from '../paths';
import { OpenRoomHost } from './OpenRoomHost';
import { RoomPage } from './RoomPage';
import { RoomsListPage } from './RoomsListPage';
import '../styles/rooms.css';

/**
 * Datarooms: `/data/rooms` (mine, my department's, closed and filed) and `/data/rooms/:id` (a room).
 * Any page here opens "Open a Dataroom" from its address: `?open=figure|signal|blank` (see `openRoomPath`).
 */
export default function RoomsModule() {
  return (
    <>
      <Routes>
        <Route index element={<RoomsListPage />} />
        <Route path=":id" element={<RoomPage />} />
        <Route path="*" element={<Navigate to={dataPaths.rooms} replace />} />
      </Routes>
      <OpenRoomHost />
    </>
  );
}
