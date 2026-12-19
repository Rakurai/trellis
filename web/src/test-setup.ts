import "@testing-library/jest-dom/vitest";

// jsdom has no layout, so it has no ResizeObserver; the stub never reports a resize.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
