import { execFile } from "node:child_process";
import { access, readFile, realpath } from "node:fs/promises";
import { isAbsolute, join } from "node:path";
import { promisify } from "node:util";
import type { PluginHandlerContext } from "@getpaseo/plugin/server";

const run = promisify(execFile);
const pluginId = "codex-role-allowlist";

async function bootstrap(home:string, context:PluginHandlerContext) {
  const [hosts,serverId,raw] = await Promise.all([
    context.paseo.hosts.list(), readFile(join(home,"server-id"),"utf8"), readFile(join(home,"config.json"),"utf8"),
  ]);
  if (hosts.self.serverId !== serverId.trim())
    throw new Error("Robots 无法确认当前主机目录，请核对 daemon 的 PASEO_HOME。");
  const registered = JSON.parse(raw).plugins?.[pluginId];
  if (registered?.source !== "directory" || typeof registered.path !== "string" || !isAbsolute(registered.path))
    throw new Error("Robots 无法确认已安装插件的来源目录。");
  const root = await realpath(registered.path);
  const manifest = JSON.parse(await readFile(join(root,"paseo-plugin.json"),"utf8"));
  if (manifest.id !== pluginId) throw new Error("Robots 安装目录的插件标识不匹配。");
  const pinned = join(home,"role-allowlist/editor-python");
  let python:string;
  try {
    await access(pinned);
    python = pinned;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
    python = "python3";
  }
  try {
    await run(python,["-I","-c","import tomllib"],{timeout:5000});
  } catch {
    throw new Error("请在 Paseo 主机安装 Python 3.11 或更高版本，并让 daemon 可以运行 python3。");
  }
  try {
    await run(python,["-I",join(root,"tools/configure.py"),"bootstrap","--home",home],{timeout:15000});
  } catch (error) {
    const detail=String((error as {stderr?:string}).stderr ?? "").trim().slice(-360);
    throw new Error("Robots 主机初始化失败。" + detail);
  }
}

// Once per plugin activation. Keep the permission to retry when dependencies are repaired.
export function runtimeInstaller(home:string) {
  let pending:Promise<void>|undefined;
  return (context:PluginHandlerContext) => pending ??= bootstrap(home,context).catch(error=>{
    pending=undefined;
    throw error;
  });
}
