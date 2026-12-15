import { Link } from "react-router-dom";
import { AccessLock } from "../data/common/AccessLock";
import { PageLoading } from "../data/layout/DataLayout";
import { financePaths } from "./paths";
import { mayOpenSources, useFinanceControls } from "./lib/access";
import type { ReactNode } from "react";

/** Data and meaning is for people whose role holds `sources`, `certify` or `admin`; anyone else, opening it by address, is refused as the other pages refuse. */
export function RequireControls({ children }: { children: ReactNode }) {
  const controls = useFinanceControls();
  if (!controls.known) return <PageLoading />;
  if (mayOpenSources(controls)) return <>{children}</>;
  return (
    <div className="page">
      <h1>Data and meaning</h1>
      <div className="di-card pad">
        <AccessLock title="Your role does not include Data and meaning.">Ask your data administrator if you need it.</AccessLock>
        <Link to={financePaths.home}>Back to the finance views</Link>
      </div>
    </div>
  );
}
