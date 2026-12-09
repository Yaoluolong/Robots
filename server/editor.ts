import { execFile } from "node:child_process";
import { join } from "node:path";
import type { EditorAction, EditorState } from "../shared/editor";

export function editPermissions(home: string, request: EditorAction): Promise<EditorState> {
  const directory = join(home, "role-allowlist");
  return new Promise((resolve, reject) => {
    const child = execFile(join(directory, "editor-python"), ["-I", join(directory, "bundle", "tools", "editor.py"), home],
      { timeout: 20000, maxBuffer: 4 * 1024 * 1024 }, (error, stdout) => {
        if (error) {
          reject(new Error("无法运行角色编辑器，请检查该主机的插件安装。"));
          return;
        }
        try {
          const reply = JSON.parse(stdout);
          if (reply.error) reject(new Error(reply.error));
          else resolve(reply.state);
        } catch {
          reject(new Error("角色编辑器返回了无效结果。"));
        }
      });
    child.stdin?.on("error", () => { /* execFile reports startup and exit failures. */ });
    child.stdin?.end(JSON.stringify(request));
  });
}
