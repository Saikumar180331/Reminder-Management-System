import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("TemplatePreview shows monthly, DAILY, and expiry-day intervals", async () => {
  const server = await createServer({
    appType: "custom",
    configFile: false,
    logLevel: "silent",
    server: { middlewareMode: true }
  });

  try {
    const { default: TemplatePreview } = await server.ssrLoadModule(
      "/src/pages/settings/components/TemplatePreview.jsx"
    );

    for (const channel of ["email", "slack"]) {
      const markup = renderToStaticMarkup(createElement(TemplatePreview, {
        channel,
        template: {
          subject: "Reminder",
          body: "Reminder: {reminder_interval}"
        },
        companyName: "Example Company",
        timeZone: "America/New_York"
      }));

      assert.match(markup, /1 Month Before/);
      assert.match(markup, /Before 20 Days/);
      assert.match(markup, /On Expiry Date/);
    }
  } finally {
    await server.close();
  }
});
