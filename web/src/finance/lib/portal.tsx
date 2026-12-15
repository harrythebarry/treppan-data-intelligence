import { createContext, useContext } from "react";

/**
 * Where the finance screens' menus, dialogs and drawers are drawn. They sit inside the `.fin` root, not on `body`,
 * so the scoped styles and tokens reach them (see `FinanceRoot`). Null outside a root: Radix then uses `body`.
 */
export const PortalContext = createContext<HTMLElement | null>(null);

export const usePortalContainer = (): HTMLElement | undefined => useContext(PortalContext) ?? undefined;
