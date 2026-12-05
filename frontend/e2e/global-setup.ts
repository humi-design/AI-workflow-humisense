import { execFileSync } from "node:child_process";

export default function globalSetup() {
  // The E2E suite creates a fresh tenant per run; clear only the local
  // registration bucket so repeated runs do not trip abuse protection.
  execFileSync(
    "../backend/.venv/bin/python",
    ["-m", "app.tasks.cli", "rate-limits", "clear", "--scope", "register-ip"],
    { cwd: "../backend", stdio: "inherit" },
  );
}
