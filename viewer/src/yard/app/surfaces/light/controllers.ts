// The controller the scene layer makes, found again by the panel through the store it was made for.
import type { Store } from "../../store.ts";
import type { LightController } from "./controller.ts";

const byStore = new WeakMap<Store, LightController>();
export const setController = (store: Store, controller: LightController | null): void => {
  if (controller) byStore.set(store, controller);
  else byStore.delete(store);
};
export const controllerFor = (store: Store): LightController | undefined => byStore.get(store);
