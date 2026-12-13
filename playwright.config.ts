import { defineConfig } from "@playwright/test";
import { AGENT_KEY, AUTH, PASSWORD } from "./e2e/helpers";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  // Every test shares one app, which keeps one run going at a time.
  workers: 1,
  use: { baseURL: "http://localhost:5174" },
  webServer: [
    {
      command: "uv run e2e/agent.py",
      url: "http://127.0.0.1:8003/ping",
      reuseExistingServer: false,
    },
    {
      command: "uv run e2e/auth.py",
      url: `${AUTH}/health`,
      env: { HANDLER_PASSWORD: PASSWORD },
      reuseExistingServer: false,
    },
    {
      command: "uv run e2e/judge.py",
      url: "http://127.0.0.1:8005/health",
      reuseExistingServer: false,
    },
    {
      command: "uv run e2e/copilot.py",
      url: "http://127.0.0.1:8007/ping",
      reuseExistingServer: false,
    },
    {
      command: "uv run e2e/backend.py",
      url: "http://127.0.0.1:8100/api/health",
      env: { UNDERCOVER_API_KEY: AGENT_KEY },
      reuseExistingServer: false,
    },
    {
      command: "npx vite dashboard --mode e2e --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: {
        BACKEND_URL: "http://127.0.0.1:8100",
        VITE_SUPABASE_URL: AUTH,
        VITE_SUPABASE_PUBLISHABLE_KEY: "e2e",
      },
      reuseExistingServer: false,
    },
  ],
});
