import { defineConfig } from "vite"
import { viteSingleFile } from "vite-plugin-singlefile"

// Demo is a separate offline artifact. It never loads Telegram or calls production.
export default defineConfig(({ mode }) => {
  const demo = mode === "demo"
  return {
    plugins: [
      {
        name: "telegram",
        transformIndexHtml(html) {
          return html.replace(
            "<!--telegram-->",
            demo ? "" : '<script src="https://telegram.org/js/telegram-web-app.js?59"></script>',
          )
        },
      },
      ...(demo ? [viteSingleFile()] : []),
    ],
    define: { __DEMO__: JSON.stringify(demo) },
    build: { outDir: demo ? "demo" : "dist", target: "es2020" },
  }
})
