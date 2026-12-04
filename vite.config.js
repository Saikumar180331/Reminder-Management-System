

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ command }) => ({
  plugins: [react()],
  server: {
    host: "127.0.0.1"
  },
  base:
    command === "build"
      ? "/Reminder-Management-System/"
      : "/"
}));
