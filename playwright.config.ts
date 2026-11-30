import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  use: { baseURL: "http://localhost:5174" },
  webServer: [
    {
      command: "uv run e2e/agent.py",
      url: "http://127.0.0.1:8003/health",
      reuseExistingServer: false,
    },
    {
      command: "uv run e2e/backend.py",
      url: "http://127.0.0.1:8100/api/health",
      reuseExistingServer: false,
    },
    {
      command: "npx vite dashboard --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: { BACKEND_URL: "http://127.0.0.1:8100" },
      reuseExistingServer: false,
    },
  ],
});
