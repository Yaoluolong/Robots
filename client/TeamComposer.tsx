import { useLayoutEffect, useRef, useSyncExternalStore } from "react";
import { useComposer, type PluginComposer, type PluginHostProps } from "@getpaseo/plugin/client";

// The workspace field and the composer are separate plugin surfaces. Each Paseo
// window has its own plugin runtime and at most one New workspace screen.
type ReadComposer = () => PluginComposer;
const drafts = new Map<string, Set<ReadComposer>>();
const listeners = new Set<() => void>();
const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
};
function notify() { for (const listener of listeners) listener(); }

export function TeamComposer({host}: PluginHostProps) {
  const composer = useComposer();
  const latest = useRef(composer);
  useLayoutEffect(() => { latest.current = composer; }, [composer]);
  useLayoutEffect(() => {
    if (composer.context !== "new-workspace") return;
    const mounted = drafts.get(host.id) ?? new Set<ReadComposer>();
    drafts.set(host.id, mounted);
    const read = () => latest.current;
    mounted.add(read);
    notify();
    return () => {
      mounted.delete(read);
      if (!mounted.size) drafts.delete(host.id);
      notify();
    };
  }, [host.id, composer.context]);
  return null;
}

export function useTeamComposer(host: string) {
  return useSyncExternalStore(subscribe, () => drafts.get(host)?.values().next().value);
}
