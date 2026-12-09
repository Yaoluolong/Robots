import type { PluginClientContext } from "@getpaseo/plugin/client";
import { settingsVisibilityRpc } from "../shared/settings-visibility";

type Removal = () => void | Promise<void>;
type PickerClient = PluginClientContext & {
  addModelPickerFilter?: (filter: {
    hiddenProviderIds: string[]; hiddenProfileIds: string[]; selectedProviderLabel: string;
  }) => Removal;
};

/** Older Paseo clients keep the standard picker. Each installation reads only its host. */
export function registerRobotModelFilter(client: PickerClient): Removal {
  if (!client.addModelPickerFilter) return () => {};
  let stopped = false;
  let next: ReturnType<typeof setTimeout>;
  let remove: Removal | undefined;
  let signature = "";
  async function refresh() {
    try {
      const {bindings} = await client.rpc(settingsVisibilityRpc, {});
      if (stopped) return;
      const providers = bindings.map(b => b.provider).sort();
      const profiles = bindings.map(b => b.profile).sort();
      const key = JSON.stringify([providers, profiles]);
      if (key !== signature) {
        const previous = remove;
        remove = providers.length ? client.addModelPickerFilter!({
          hiddenProviderIds: providers, hiddenProfileIds: profiles, selectedProviderLabel: "Codex · Robot",
        }) : undefined;
        signature = key;
        await previous?.();
      }
    } catch {
      const previous = remove;
      signature = "";
      remove = undefined;
      await previous?.();
    } finally {
      if (!stopped) next = setTimeout(refresh, 5000);
    }
  }
  void refresh();
  return () => {
    stopped = true;
    clearTimeout(next);
    const previous = remove;
    remove = undefined;
    return previous?.();
  };
}
