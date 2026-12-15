import "@testing-library/jest-dom/vitest";

const listeners = { addEventListener() {}, removeEventListener() {} };
Object.defineProperty(window, "matchMedia", {
  writable: true,
  // Tests read settled figures: motion is reduced, so animated numbers show their value at once.
  value: (query: string) => ({ matches: /prefers-reduced-motion/.test(query), media: query, ...listeners }),
});
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
