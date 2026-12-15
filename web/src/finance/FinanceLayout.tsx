/**
 * The frame the finance screens sit in, drawn once for every finance route (a pathless layout route in `DataApp`):
 * the `.fin` root that scopes their styles, the query cache, the workspace (status, filters, load), job tracking,
 * toasts and the figure actions. Menus and drawers are drawn inside `.fin` (`PortalContext`).
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Component, useState, type ReactNode } from "react";
import { Link, Outlet } from "react-router-dom";
import { useLocation } from "react-router-dom";
import { ActionsProvider } from "./components/Actions";
import { ToastProvider } from "./components/Toast";
import { Button } from "./components/ui/button";
import { TooltipProvider } from "./components/ui/tooltip";
import { formatDate } from "./lib/format";
import { JobsProvider } from "./lib/jobs";
import { PortalContext } from "./lib/portal";
import { useWorkspace, WorkspaceProvider } from "./lib/workspace";
import { financePaths } from "./paths";
import "./styles/reset.css";
import "./styles/finance.css";
import "./styles/tailwind.css";

const newClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { staleTime: 30000, refetchOnWindowFocus: false, retry: 1 },
      mutations: { retry: false },
    },
  });

/** A screen that throws is replaced by a message; saved work is kept on the server. */
export class ScreenBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <div className="screen-error">
        <h1>This page could not be drawn.</h1>
        <p>Saved work is safe. Reload to try again.</p>
        <Button onClick={() => location.reload()}>Reload</Button>
      </div>
    ) : (
      this.props.children
    );
  }
}

/** The generated sample ledger is labelled wherever it is shown. */
function SampleLabel() {
  const { sample, asOf, status } = useWorkspace();
  if (!sample) return null;
  return (
    <div className="fin-sample">
      <Link to={financePaths.sources} className="sample-label" title="The figures come from a generated sample ledger. Open Data and meaning.">
        <span className="sample-dot" aria-hidden="true" />
        Sample data · As of {formatDate(asOf ?? status?.as_of)}
      </Link>
    </div>
  );
}

export function FinanceLayout() {
  const [client] = useState(newClient);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const { pathname } = useLocation();
  return (
    <main className="di-main" id="di-main">
      <div className="fin" ref={setRoot}>
        <PortalContext.Provider value={root}>
          <QueryClientProvider client={client}>
            <TooltipProvider delayDuration={300}>
              <WorkspaceProvider>
                <JobsProvider>
                  <ToastProvider>
                    <ActionsProvider>
                      <SampleLabel />
                      <ScreenBoundary key={pathname}>
                        <Outlet />
                      </ScreenBoundary>
                    </ActionsProvider>
                  </ToastProvider>
                </JobsProvider>
              </WorkspaceProvider>
            </TooltipProvider>
          </QueryClientProvider>
        </PortalContext.Provider>
      </div>
    </main>
  );
}
