import { useMemo, useState, type ReactNode } from "react";
import { ActionsContext, type Actions, type ExplainTarget, type SourceTarget } from "./actionsContext";
import { SourcePanel } from "./SourcePanel";
import { ExplainDrawer } from "./Insights";

export function ActionsProvider({ children }: { children: ReactNode }) {
  const [source, setSource] = useState<SourceTarget | null>(null);
  const [explain, setExplain] = useState<ExplainTarget | null>(null);
  const actions = useMemo<Actions>(() => ({ source: setSource, explain: setExplain }), []);
  return (
    <ActionsContext.Provider value={actions}>
      {children}
      <SourcePanel target={source} onClose={() => setSource(null)} />
      <ExplainDrawer target={explain} onClose={() => setExplain(null)} />
    </ActionsContext.Provider>
  );
}
