import { afterEach, describe, expect, it } from "vitest";
import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { createMockDataRepositories } from "../features/data/mock";
import { DataContext } from "../data/context";
import { PersonaContext, type PersonaValue } from "../data/persona/usePersona";
import { Sidebar } from "../data/layout/Sidebar";
import { mountNode, settle, unmountAll } from "../data/test/renderData";
import { isFinanceAdminPath, sectionOfPath } from "../data/paths";
import { RequireControls } from "./Refusal";
import { FinancePage } from "./pages/FinancePage";
import { WorkspaceProvider } from "./lib/workspace";
import { JobsProvider } from "./lib/jobs";
import { stubFetch } from "./test/fetch";
import { themeOf } from "./components/FinanceChart";
import { mayOpenSources } from "./lib/access";

afterEach(() => {
  unmountAll();
});

type Role = { name: string; sources: boolean; certify: boolean; parts: { admin: boolean } };
const role = (over: Partial<Role> & { admin?: boolean } = {}): Role => ({
  name: "Test role",
  sources: !!over.sources,
  certify: !!over.certify,
  parts: { admin: !!over.admin },
});

/** A persona value built by hand: only what the sidebar and the finance guards read. */
function personaOf(r: Role | null, canPreview = false): PersonaValue {
  return {
    persona: "cfo",
    setPersona() {},
    personas: [],
    canPreview,
    access: r ? ({ role: r, person: { name: "Test Person" } } as unknown as PersonaValue["access"]) : null,
    me: r ? ({ name: "Test Person", initials: "TP" } as PersonaValue["me"]) : null,
    sees: () => true,
    canExport: () => true,
    can: () => true,
    mayUse: () => true,
    isAdmin: !!r?.parts.admin,
  };
}

function withPersona(value: PersonaValue, node: ReactNode, path: string) {
  const repos = createMockDataRepositories({ fresh: true, latency: 0, persona: "cfo" });
  return mountNode(
    <DataContext.Provider value={{ repos, root: null }}>
      <PersonaContext.Provider value={value}>
        <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>
      </PersonaContext.Provider>
    </DataContext.Provider>,
  );
}

const current = (host: HTMLElement) => [...host.querySelectorAll('.di-sb a[aria-current="page"] .di-lbl')].map((e) => e.textContent);
const labels = (host: HTMLElement) => [...host.querySelectorAll(".di-sb .di-nv .di-lbl")].map((e) => e.textContent);

describe("the sidebar's highlight", () => {
  it("lights only Data and meaning on the sources page, not Admin", async () => {
    const host = withPersona(personaOf(role({ admin: true, sources: true })), <Sidebar side="full" onToggle={() => {}} />, "/data/admin/sources");
    await settle();
    expect(current(host)).toEqual(["Data and meaning"]);
  });
  it("lights only Integrations on a connection's page, and Admin only on the Admin module", async () => {
    const a = withPersona(personaOf(role({ admin: true, sources: true })), <Sidebar side="full" onToggle={() => {}} />, "/data/admin/integrations/abc");
    await settle();
    expect(current(a)).toEqual(["Integrations"]);
    unmountAll();
    const b = withPersona(personaOf(role({ admin: true, sources: true })), <Sidebar side="full" onToggle={() => {}} />, "/data/admin/people");
    await settle();
    expect(current(b)).toEqual(["Admin"]);
  });
  it("shows the Settings entries a role holds: sources and certify see Data and meaning, only sources sees Integrations", async () => {
    const certifier = withPersona(personaOf(role({ certify: true })), <Sidebar side="full" onToggle={() => {}} />, "/data");
    await settle();
    expect(labels(certifier)).toContain("Data and meaning");
    expect(labels(certifier)).not.toContain("Integrations");
    expect(labels(certifier)).toContain("Admin"); // opens on KPIs and sign-off, and nothing else
    unmountAll();
    const plain = withPersona(personaOf(role()), <Sidebar side="full" onToggle={() => {}} />, "/data");
    await settle();
    expect(labels(plain)).not.toContain("Data and meaning");
    expect(labels(plain)).not.toContain("Admin");
  });
});

describe("the profile button", () => {
  it("says Preview as only to someone who can preview", async () => {
    const may = withPersona(personaOf(role({ admin: true }), true), <Sidebar side="full" onToggle={() => {}} />, "/data");
    await settle();
    expect(may.querySelector(".di-me small")?.textContent).toBe("Test role · Preview as");
    unmountAll();
    const may_not = withPersona(personaOf(role()), <Sidebar side="full" onToggle={() => {}} />, "/data");
    await settle();
    expect(may_not.querySelector(".di-me small")?.textContent).toBe("Test role");
    expect(may_not.querySelector(".di-me")?.getAttribute("aria-label")).toBe("Account: Test Person");
  });
});

describe("the crumb names each finance page", () => {
  it.each([
    ["/data/finance", "Finance"],
    ["/data/finance/receivables", "Finance"],
    ["/data/finance/studio/new", "Finance"],
    ["/data/ask", "Ask"],
    ["/data/ask/c1", "Ask"],
    ["/data/reports/new", "Reports"],
    ["/data/brief", "Brief"],
    ["/data/admin/sources", "Admin"],
    ["/data/boards", "Databoards"],
    ["/data", "Today"],
  ])("%s is under %s", (path, name) => {
    expect(sectionOfPath(path)).toBe(name);
  });
  it("knows which admin addresses are the finance Settings pages", () => {
    expect(isFinanceAdminPath("/data/admin/sources")).toBe(true);
    expect(isFinanceAdminPath("/data/admin/integrations/x")).toBe(true);
    expect(isFinanceAdminPath("/data/admin/people")).toBe(false);
    expect(isFinanceAdminPath("/data/admin/sourcesx")).toBe(false);
  });
});

describe("Data and meaning, opened by address", () => {
  const page = (r: Role | null) =>
    withPersona(
      personaOf(r),
      <Routes>
        <Route path="/data/admin/sources" element={<RequireControls><p id="the-page">the page</p></RequireControls>} />
      </Routes>,
      "/data/admin/sources",
    );
  it("is refused, in the same words as the other pages, for a role with no sources, certify or admin", async () => {
    const host = page(role());
    await settle();
    expect(host.querySelector("#the-page")).toBeNull();
    expect(host.textContent).toContain("Your role does not include Data and meaning.");
  });
  it.each([["sources"], ["certify"], ["admin"]])("is open to a role that holds %s", async (what) => {
    const host = page(role({ [what]: true } as Partial<Role>));
    await settle();
    expect(host.querySelector("#the-page")).not.toBeNull();
  });
  it("waits while the access is still loading, and decides the rule in one place", async () => {
    const host = page(null);
    await settle();
    expect(host.querySelector("#the-page")).toBeNull();
    expect(host.textContent).not.toContain("does not include");
    expect(mayOpenSources({ sources: false, certify: false, admin: false })).toBe(false);
  });
});

describe("a finance view that does not exist", () => {
  it("says so and links to the overview, and does not ask the engine for it", async () => {
    const calls = stubFetch((url) =>
      url.endsWith("/dashboards/templates")
        ? new Response(JSON.stringify({ templates: [{ id: "overview", title: "Group overview", description: "d", order: 1 }] }), { status: 200 })
        : new Response("{}", { status: 404 }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const host = withPersona(
      personaOf(role({ admin: true })),
      <QueryClientProvider client={client}>
        <WorkspaceProvider>
          <JobsProvider>
            <Routes>
              <Route path="/data/finance/:view" element={<FinancePage />} />
            </Routes>
          </JobsProvider>
        </WorkspaceProvider>
      </QueryClientProvider>,
      "/data/finance/nope",
    );
    await settle(10);
    expect(host.textContent).toContain("There is no finance view with that name");
    expect(host.querySelector('a[href="/data/finance"]')?.textContent).toBe("Open the Group overview");
    expect(calls.some((c) => c.url.includes("/dashboards/standard/nope"))).toBe(false);
  });
});

describe("the chart theme", () => {
  it("is read from the app root, which is where data-theme is set", () => {
    document.body.innerHTML = '<div class="di-app" data-theme="dark"><div class="fin"><div id="c"></div></div></div>';
    expect(themeOf(document.getElementById("c"))).toBe("dark");
    document.body.innerHTML = '<div id="c"></div>';
    expect(themeOf(document.getElementById("c"))).toBe("light");
  });
});
