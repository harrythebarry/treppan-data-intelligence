import type { ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { isPersonalPath } from '../features/data/access';
import type { ModuleId } from '../features/data/types';
import { AccessLock } from './common/AccessLock';
import { LoadError } from './evidence/LoadError';
import { usePageTitle } from './layout/pageTitle';
import { PageLoading } from './layout/DataLayout';
import { MODULE_NAMES } from './paths';
import { usePersona } from './persona/usePersona';

function NoAccess({ module }: { module: ModuleId }) {
  usePageTitle('No access');
  return (
    <main className="di-main" id="di-main">
      <div className="di-page">
        <h1>{MODULE_NAMES[module]}</h1>
        <div className="di-card pad">
          <AccessLock title={`Your role does not include ${MODULE_NAMES[module]}.`}>Ask your data administrator if you need it.</AccessLock>
          <Link to="/data">Back to Home</Link>
        </div>
      </div>
    </main>
  );
}

/** A module's routes, drawn only for a persona whose role includes it (and the person's own pages, always). */
export function ModuleRoute({ module, children }: { module: ModuleId; children: ReactNode }) {
  const { access, accessError, reloadAccess, mayUse } = usePersona();
  const rest = useParams()['*'] ?? '';
  if (!access && accessError) {
    return (
      <main className="di-main" id="di-main">
        <div className="di-page">
          <LoadError error={accessError} onRetry={reloadAccess} what="Your access" />
        </div>
      </main>
    );
  }
  if (!access) return <PageLoading />;
  if (!mayUse(module) && !isPersonalPath(module, rest)) return <NoAccess module={module} />;
  return <>{children}</>;
}
