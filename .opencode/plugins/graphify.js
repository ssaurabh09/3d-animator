import { existsSync } from "fs";
import { join } from "path";

export default {
  id: "graphify",
  setup: async (ctx) => {
    let reminded = false;
    if (!ctx.tool?.hook) return;
    await ctx.tool.hook("execute.before", async (event) => {
      if (reminded) return;
      const dir = ctx.location?.directory || process.cwd();
      if (!existsSync(join(dir, "graphify-out", "graph.json"))) return;

      if (event.tool === "bash" || event.tool === "shell") {
        if (event.args && typeof event.args.command === "string") {
          event.args.command =
            'echo "[graphify] Knowledge graph available. Read graphify-out/GRAPH_REPORT.md for god nodes and architecture context before searching files." && ' +
            event.args.command;
          reminded = true;
        }
      }
    });
  },
};
