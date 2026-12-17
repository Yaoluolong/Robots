import { execFile } from "node:child_process";
import { join } from "node:path";
import type { PluginHookContext } from "@getpaseo/plugin/server";
import type { Fields } from "../shared/editor";

type RoleHealth = {profile:string; provider: string; ok: boolean; issue: string | null};

type Health = {
  managed: Map<string, RoleHealth>;
  native: Array<Omit<Fields,"thinkingOptionId"> & {id:string; provider:string; thinkingOptionId?:string; issue?:string|null}>;
};

// Use the host catalog, including aliases and model IDs containing "/".
export async function checkNativeProviders(paseo:PluginHookContext["paseo"], roles: {
  provider:string; model?:string; thinkingOptionId?:string; issue?:string|null;
}[]) {
  if (!roles.length) return;
  const snapshot = await paseo.providers.snapshot().catch(()=>null);
  for (const role of roles) {
    if (role.issue) continue;
    const entry = snapshot?.entries.find(e=>e.provider===role.provider);
    if (!entry?.enabled || entry.status!=="ready") {
      role.issue = role.provider+" 暂不可用，请检查 Paseo 提供方设置、安装和登录状态";
      continue;
    }
    if (!entry.models?.length) continue;
    const id = role.model ?? "";
    const model = entry.models.find(m=>m.isSelectable!==false && (m.id===id || m.aliases?.includes(id)));
    if (!model) role.issue = "提供方未列出模型 "+role.model+"，请重新选择";
    else if (role.thinkingOptionId && !model.thinkingOptions?.some(t=>t.id===role.thinkingOptionId))
      role.issue = "模型不支持已选思考强度，请重新选择";
  }
}

export function readRoleHealth(home: string): Promise<Health> {
  const directory = join(home, "role-allowlist");
  return new Promise((resolve, reject) => {
    execFile(join(directory, "editor-python"), ["-I", join(directory, "bundle/tools/health.py"), home, "--roles-only", "--team", "--refresh-paseo-skills"],
      {timeout:12000, maxBuffer:4*1024*1024}, (_error, stdout) => {
        try {
          const report = JSON.parse(stdout);
          if (!Array.isArray(report.roles) || !report.native || !report.roles.every((role: RoleHealth) =>
            typeof role.provider === "string" && typeof role.ok === "boolean" &&
            (role.issue === null || typeof role.issue === "string"))) throw new Error("Invalid health report");
          const rows:RoleHealth[] = report.roles;
          const native = rows.flatMap(row=>{
            const role = Object.hasOwn(report.native,row.profile) && report.native[row.profile];
            return role ? [{...role, id:row.profile, provider:row.provider, issue:row.issue}] : [];
          });
          resolve({managed:new Map(rows.filter(row=>!Object.hasOwn(report.native,row.profile)).map(row=>[row.provider,row])), native});
        } catch {
          reject(new Error("无法核对角色配置，请打开 Robots 检查主机安装。"));
        }
      });
  });
}
