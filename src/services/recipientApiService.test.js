import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

test("recipient updates send the recipient email independently of employee email", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const requests = [];

  globalThis.window = {
    location: {
      protocol: "http:",
      hostname: "localhost"
    },
    dispatchEvent() {}
  };
  globalThis.fetch = async (url, options = {}) => {
    const request = {
      url: String(url),
      method: options.method || "GET",
      body: options.body ? JSON.parse(options.body) : null
    };
    requests.push(request);

    if (request.url.endsWith("/api/csrf-token")) {
      return Response.json({ csrf_token: "test-csrf-token" });
    }

    if (request.method === "GET") {
      return Response.json({
        id: "5",
        employee_id: null,
        employee_email: "employee@example.com",
        email: "recipient@example.com",
        email_enabled: 1,
        sms_enabled: 0,
        slack_enabled: 1
      });
    }

    return Response.json({
      success: true,
      recipient: {
        id: "5",
        employee_id: request.body.employee_id,
        employee_email: "employee@example.com",
        email: request.body.email,
        email_enabled: request.body.email_enabled,
        sms_enabled: request.body.sms_enabled,
        slack_enabled: request.body.slack_enabled
      }
    });
  };

  const server = await createServer({
    appType: "custom",
    configFile: false,
    logLevel: "silent",
    server: { middlewareMode: true }
  });

  try {
    const {
      getRecipientById,
      updateRecipient
    } = await server.ssrLoadModule("/src/services/recipientApiService.js");

    const loadedRecipient = await getRecipientById("5");
    assert.equal(loadedRecipient.email, "recipient@example.com");
    assert.equal(loadedRecipient.employeeEmail, "employee@example.com");
    assert.equal(loadedRecipient.employeeId, "");

    await updateRecipient("5", {
      companyId: "2",
      itemRecordId: "9",
      employeeId: "",
      email: " new@example.com ",
      employeeEmail: "employee@example.com",
      channels: { email: true, sms: false, slack: true },
      slackUserId: "",
      slackChannel: "#alerts",
      status: "Active"
    });

    const updateRequest = requests.find(
      request => request.method === "PUT"
    );
    assert.ok(updateRequest.url.endsWith("/api/recipients/5"));
    assert.equal(updateRequest.body.email, "new@example.com");
    assert.equal(updateRequest.body.email_enabled, true);
    assert.equal(updateRequest.body.employee_id, null);
    assert.equal(updateRequest.body.slack_enabled, true);

    await updateRecipient("5", {
      companyId: "2",
      itemRecordId: "9",
      employeeId: "",
      email: "",
      channels: { email: false, sms: false, slack: true },
      slackUserId: "",
      slackChannel: "#alerts",
      status: "Active"
    });
    assert.equal(requests.at(-1).body.email, null);
    assert.equal(requests.at(-1).body.email_enabled, false);

    await updateRecipient("5", {
      companyId: "2",
      itemRecordId: "9",
      employeeId: "",
      channels: { email: true, sms: false, slack: true },
      slackUserId: "",
      slackChannel: "#alerts",
      status: "Active"
    });
    assert.equal(
      Object.prototype.hasOwnProperty.call(requests.at(-1).body, "email"),
      false
    );
    assert.equal(requests.at(-1).body.email_enabled, true);
  } finally {
    await server.close();
    globalThis.fetch = originalFetch;
    if (originalWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = originalWindow;
    }
  }
});
