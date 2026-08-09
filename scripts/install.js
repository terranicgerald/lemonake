#!/usr/bin/env node
/**
 * Installs lemonake: creates a private venv, installs the Python package into
 * it, drops the plugin bundle into ~/.claude/plugins/lemonake, and links a
 * `lemonake` command into ~/.local/bin. Runs standalone via
 * `npx github:terranicgerald/lemonake`, with no npm registry publish
 * required, no shell rc file edits, and nothing written outside
 * ~/.claude/plugins/lemonake, ~/.local/share/lemonake and ~/.local/bin.
 *
 * A venv, not a bare `pip install --user`: most distros ship Python marked
 * externally-managed (PEP 668) and refuse the latter outright. hooks.json
 * still invokes the plain `python3` on PATH, so hooks/post_tool_use.py
 * appends this venv's site-packages to sys.path itself when it finds one.
 */
"use strict";

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const REPO_ROOT = path.resolve(__dirname, "..");
const VENV_DIR = path.join(os.homedir(), ".local", "share", "lemonake", "venv");
const LOCAL_BIN = path.join(os.homedir(), ".local", "bin");
const isWindows = process.platform === "win32";

function run(cmd, args, opts = {}) {
  return spawnSync(cmd, args, { stdio: "inherit", ...opts });
}

function capture(cmd, args) {
  const result = spawnSync(cmd, args, { encoding: "utf8" });
  return result.status === 0 ? result.stdout.trim() : null;
}

function findPython() {
  for (const candidate of ["python3", "python"]) {
    const version = capture(candidate, ["--version"]);
    if (version === null) continue;
    const match = version.match(/(\d+)\.(\d+)/);
    if (match) {
      const [major, minor] = [Number(match[1]), Number(match[2])];
      if (major > 3 || (major === 3 && minor >= 11)) {
        return candidate;
      }
      console.error(`lemonake: found ${candidate} ${version}, but 3.11+ is required.`);
    }
  }
  return null;
}

function venvBin(name) {
  return isWindows
    ? path.join(VENV_DIR, "Scripts", name + ".exe")
    : path.join(VENV_DIR, "bin", name);
}

function copyPluginTree(dest) {
  fs.mkdirSync(dest, { recursive: true });
  for (const entry of [".claude-plugin", "hooks", "skills"]) {
    const src = path.join(REPO_ROOT, entry);
    if (!fs.existsSync(src)) continue;
    fs.cpSync(src, path.join(dest, entry), { recursive: true });
  }
}

function linkLemonakeCommand() {
  const target = venvBin("lemonake");
  if (!fs.existsSync(target)) return false;
  fs.mkdirSync(LOCAL_BIN, { recursive: true });
  const link = path.join(LOCAL_BIN, "lemonake");
  if (isWindows) {
    fs.copyFileSync(target, link + ".exe");
  } else {
    fs.rmSync(link, { force: true });
    fs.symlinkSync(target, link);
  }
  return true;
}

function main() {
  console.log("lemonake: installing\n");

  const python = findPython();
  if (!python) {
    console.error(
      "No Python 3.11+ found on PATH. Install Python 3.11 or newer, then re-run " +
        "`npx github:terranicgerald/lemonake`."
    );
    process.exitCode = 1;
    return;
  }

  console.log(`-> creating a private virtualenv at ${VENV_DIR}`);
  const venv = run(python, ["-m", "venv", VENV_DIR]);
  if (venv.status !== 0) {
    console.error("\nlemonake: could not create the virtualenv. See the output above.");
    process.exitCode = 1;
    return;
  }

  console.log("\n-> installing lemonake into it");
  const pip = run(venvBin("pip"), ["install", "--upgrade", "--quiet", REPO_ROOT]);
  if (pip.status !== 0) {
    console.error("\nlemonake: pip install failed. See the output above.");
    process.exitCode = 1;
    return;
  }

  const pluginDir = path.join(os.homedir(), ".claude", "plugins", "lemonake");
  console.log(`-> writing the plugin bundle to ${pluginDir}`);
  copyPluginTree(pluginDir);

  console.log(`-> linking the \`lemonake\` command into ${LOCAL_BIN}`);
  const linked = linkLemonakeCommand();

  console.log("\nlemonake: installed.");
  console.log("Restart Claude Code to pick up the plugin.");

  const onPath = capture(isWindows ? "where" : "which", ["lemonake"]) !== null;
  if (linked && !onPath) {
    console.log(
      `\n${LOCAL_BIN} does not look like it is on your PATH. The plugin works from inside\n` +
        `Claude Code either way, but if you also want the \`lemonake\` command in your own\n` +
        `shell, add this to your shell profile:\n\n` +
        `    export PATH="${LOCAL_BIN}:$PATH"\n`
    );
  }
}

main();
