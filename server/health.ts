import { execFile } from "node:child_process";
import { join } from "node:path";

type RoleHealth = {provider: string; ok: boolean; issue: string | null};

export function readRoleHealth(home: string): Promise<Map<string, RoleHealth>> {
  const directory = join(home, "role-allowlist");
  return new Promise((resolve, reject) => {
    execFile(join(directory, "editor-python"), ["-I", join(directory, "bundle/tools/health.py"), home, "--roles-only", "--refresh-paseo-skills"],
      {timeout:12000, maxBuffer:1024*1024}, (_error, stdout) => {
        try {
          const report = JSON.parse(stdout);
          if (!Array.isArray(report.roles) || !report.roles.length || !report.roles.every((role: RoleHealth) =>
            typeof role.provider === "string" && typeof role.ok === "boolean" &&
            (role.issue === null || typeof role.issue === "string"))) throw new Error("Invalid health report");
          resolve(new Map(report.roles.map((role: RoleHealth) => [role.provider, role])));
        } catch {
          reject(new Error("无法核对角色配置，请打开 Robots 检查主机安装。"));
        }
      });
  });
}
