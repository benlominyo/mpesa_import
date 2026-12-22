import type { components } from "../api/types";

export type WorkbookStatus = components["schemas"]["WorkbookStatus"];

/**
 * App-wide state. In memory only: finance data never goes to localStorage,
 * sessionStorage or IndexedDB.
 */
export interface AppState {
  status: WorkbookStatus | null;
  statusError: string | null;
}

type Listener = (state: AppState) => void;

export function createStore(initial: AppState) {
  let state = initial;
  const listeners = new Set<Listener>();
  return {
    get: () => state,
    set(patch: Partial<AppState>) {
      state = { ...state, ...patch };
      for (const listener of listeners) listener(state);
    },
    subscribe(listener: Listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

export type Store = ReturnType<typeof createStore>;

export const appStore = createStore({ status: null, statusError: null });
