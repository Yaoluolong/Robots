import { messages } from "./client/messages";
import type { PluginClientContext } from "@getpaseo/plugin/client";
import { SidebarRow } from "@getpaseo/plugin/client/ui";
import { NewTeam } from "./client/NewTeam";
import { TeamComposer } from "./client/TeamComposer";
import { Permissions } from "./client/Permissions";

import { registerRobotModelFilter } from "./client/model-picker";

export default function contribute(client: PluginClientContext) {
  const removeTeam = client.addNewWorkspaceItem({id:"robots-team",Component:NewTeam});
  const removeComposer = client.addComposerItem({id:"robots-team-draft",Component:TeamComposer});
  const removeSettings = client.addSettingsScreen({
    id: "permissions", title: "Robots", icon: "Bot", Component: Permissions,
  });
  const removeSidebar = client.addSidebarHeaderItem({
    id: "robots", title: "Robots",
    Component: () => <SidebarRow icon="Bot" onPress={() => client.openSettings("permissions")} />,
  });
  const removeCommand = client.addCommandCenterItem({
    id: "edit-role-permissions", title: messages.message("command"), icon: "Bot", context: "global",
    onSelect: ({ openSettings }) => openSettings("permissions"),
  });
  const removeFilter = registerRobotModelFilter(client);
  return () => { void removeFilter(); removeCommand(); removeSidebar(); removeSettings(); removeComposer(); removeTeam(); };
}
