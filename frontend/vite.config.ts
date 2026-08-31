import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [svelte(), tailwindcss()],
  resolve: {
    alias: {
      // 跨目录引用统一走 @/（shadcn-svelte 的 components.json aliases 也指向它）
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  // 端口与 tauri.conf.json 的 devUrl 对应，strictPort 下占用直接退出
  clearScreen: false,
  server: { port: 1420, strictPort: true },
});
