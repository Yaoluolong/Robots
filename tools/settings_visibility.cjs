// Presentation-only projections of per-host Robots bindings.
function isManagedProfile(profile, bindings) {
  return bindings.some(b => b.profile === profile.id && b.provider === profile.provider);
}
function visibleProfiles(profiles, bindings) {
  return profiles?.filter(p => !isManagedProfile(p, bindings)) ?? profiles;
}
function visibleProviders(entries, bindings) {
  const ids = new Set(bindings.map(b => b.provider));
  return entries?.filter(p => !ids.has(p.provider)) ?? entries;
}
function mergeVisibleProfiles(current, next, bindings) {
  // Preserve hidden profiles and their slots when a native page saves/reorders.
  const remaining = [...next];
  const merged = [];
  for (const profile of current) {
    if (isManagedProfile(profile, bindings)) merged.push(profile);
    else if (remaining.length) merged.push(remaining.shift());
  }
  return merged.concat(remaining);
}
exports.visibleProfiles = visibleProfiles;
exports.visibleProviders = visibleProviders;
exports.mergeVisibleProfiles = mergeVisibleProfiles;

// A selected Robot keeps its real model rows and callbacks. Expose its models under
// a neutral label, so selecting a different model cannot silently leave the role.
function composerCatalog(providers, profiles, selected, bindings, activeLabel) {
  if (!bindings.length) return {providers, profiles};
  const managed = new Set(bindings.map(b => b.provider));
  const visible = providers.flatMap(provider => {
    if (!managed.has(provider.id)) return [provider];
    if (provider.id !== selected) return [];
    const selection = provider.modelSelection;
    const modelSelection = selection.kind === "models" ? {
      ...selection, rows: selection.rows.map(row => ({...row, providerLabel: activeLabel})),
    } : selection;
    return [{...provider, label: activeLabel, modelSelection}];
  });
  return {providers:visible, profiles:profiles && {...profiles, rows:visibleProfiles(profiles.rows, bindings)}};
}
exports.composerCatalog = composerCatalog;

exports.createHooks = function ({ React, Query, Host, Snapshots, Profiles, Config }) {
  const empty = [];
  function useBindings(serverId) {
    const client = Host.useHostRuntimeClient(serverId ?? "");
    const connected = Host.useHostRuntimeIsConnected(serverId ?? "");
    const { config } = Config.useDaemonConfig(serverId);
    const query = Query.useQuery({
      queryKey: ["robots-native-settings-visibility", serverId],
      enabled: Boolean(client && connected && serverId),
      queryFn: async () => {
        const result = await client.invokePluginRpc("codex-role-allowlist", "role.settings.visibility", {});
        if (!Array.isArray(result?.bindings) || !result.bindings.every(b =>
          typeof b.profile === "string" && typeof b.provider === "string")) throw new Error("Invalid Robots bindings");
        return result.bindings;
      },
      retry: false,
      refetchInterval: 5000,
      refetchOnWindowFocus: true,
    });
    const refetch = query.refetch;
    React.useEffect(() => { if (client && connected) void refetch(); }, [config, client, connected, refetch]);
    // Missing/disabled plugin or invalid policy leaves the native repair UI visible.
    return { bindings: query.isError ? empty : query.data ?? empty,
      loading: query.isPending && query.isFetching };
  }
  function useSettingsProviders(serverId) {
    const snapshot = Snapshots.useProvidersSnapshot(serverId);
    const { bindings, loading } = useBindings(serverId);
    const entries = React.useMemo(() => visibleProviders(snapshot.entries, bindings), [snapshot.entries, bindings]);
    return { ...snapshot, entries, isLoading: snapshot.isLoading || loading };
  }
  function useSettingsProfiles(serverId) {
    const snapshot = Profiles.useAgentProfiles(serverId);
    const { bindings, loading } = useBindings(serverId);
    const profiles = React.useMemo(() => loading ? null : visibleProfiles(snapshot.profiles, bindings),
      [snapshot.profiles, bindings, loading]);
    const mutateProfiles = React.useCallback(updater => snapshot.mutateProfiles(current => {
      const next = updater(visibleProfiles(current, bindings));
      return next == null ? next : mergeVisibleProfiles(current, next, bindings);
    }), [snapshot.mutateProfiles, bindings]);
    return { ...snapshot, profiles, mutateProfiles };
  }
  function useComposerCatalog(serverId, providers, profiles, selected, activeLabel) {
    const {bindings, loading} = useBindings(serverId);
    return React.useMemo(() => loading ? {providers:empty, profiles:null} :
      composerCatalog(providers, profiles, selected, bindings, activeLabel),
      [providers, profiles, selected, activeLabel, bindings, loading]);
  }
  return { useSettingsProviders, useSettingsProfiles, useComposerCatalog };
};
