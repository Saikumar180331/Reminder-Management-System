import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

test("recipient updates send company email associations without legacy recipient email", async () => {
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
        company_email_ids: ["51", "52"],
        company_email_addresses: [
          {
            id: "51",
            email_address: "manager@example.com",
            is_active: 1
          },
          {
            id: "52",
            email_address: "hr@example.com",
            is_active: 1
          }
        ],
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
    assert.deepEqual(loadedRecipient.companyEmailIds, ["51", "52"]);
    assert.deepEqual(
      loadedRecipient.companyEmailAddresses.map(address => address.emailAddress),
      ["manager@example.com", "hr@example.com"]
    );

    await updateRecipient("5", {
      companyId: "2",
      itemRecordId: "9",
      employeeId: "",
      email: " new@example.com ",
      companyEmailIds: ["51", "52"],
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
    assert.equal(
      Object.prototype.hasOwnProperty.call(updateRequest.body, "email"),
      false
    );
    assert.deepEqual(updateRequest.body.company_email_ids, ["51", "52"]);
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
    assert.equal(
      Object.prototype.hasOwnProperty.call(requests.at(-1).body, "email"),
      false
    );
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

test("recipient API reports authentication and network failures clearly", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;

  globalThis.window = {
    location: {
      protocol: "http:",
      hostname: "localhost"
    },
    dispatchEvent() {}
  };

  const server = await createServer({
    appType: "custom",
    configFile: false,
    logLevel: "silent",
    server: { middlewareMode: true }
  });

  try {
    globalThis.fetch = async () =>
      Response.json(
        { message: "Authentication required." },
        { status: 401 }
      );

    const { getCompanies } = await server.ssrLoadModule(
      "/src/services/recipientApiService.js"
    );
    await assert.rejects(
      getCompanies(),
      /session is missing or has expired/
    );

    globalThis.fetch = async () => {
      throw new TypeError("offline");
    };
    await assert.rejects(
      getCompanies(),
      /Network interruption/
    );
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

test("company email API loads, adds, edits, and changes active status", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const requests = [];
  let failAddressReads = false;
  const addresses = [
    {
      id: "51",
      company_id: 2,
      email_address: "manager@example.com",
      is_active: true
    }
  ];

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
    if (request.url.includes("/api/company-emails")) {
      if (request.method === "GET") {
        if (failAddressReads) {
          return Response.json(
            { success: false, message: "Company email service unavailable." },
            { status: 503 }
          );
        }
        if (request.url.includes("company_id=9")) {
          return Response.json({ success: true, email_addresses: [] });
        }
        return Response.json({
          success: true,
          email_addresses: addresses
        });
      }

      const emailAddress = request.body?.email_address || addresses[0].email_address;
      return Response.json({
        success: true,
        email_address: {
          ...addresses[0],
          email_address: emailAddress
        }
      });
    }
    throw new Error(`Unexpected request: ${request.method} ${request.url}`);
  };

  const server = await createServer({
    appType: "custom",
    configFile: false,
    logLevel: "silent",
    server: { middlewareMode: true }
  });

  try {
    const {
      addCompanyEmailAddress,
      getCompanyEmailAddresses,
      setCompanyEmailAddressActive,
      updateCompanyEmailAddress
    } = await server.ssrLoadModule("/src/services/recipientApiService.js");

    assert.deepEqual(await getCompanyEmailAddresses("9"), []);
    const activeAddresses = await getCompanyEmailAddresses("2");
    assert.equal(activeAddresses[0].companyId, "2");
    assert.equal(activeAddresses[0].emailAddress, "manager@example.com");
    assert.ok(requests[1].url.includes("company_id=2"));

    await getCompanyEmailAddresses("2", { includeInactive: true });
    assert.ok(requests[2].url.includes("include_inactive=true"));

    await addCompanyEmailAddress("2", "new@example.com");
    const addRequest = requests.find(request => request.method === "POST");
    assert.equal(addRequest.body.company_id, 2);

    await updateCompanyEmailAddress("51", "updated@example.com");
    const updateRequest = requests.find(request => request.method === "PUT");
    assert.ok(updateRequest.url.endsWith("/api/company-emails/51"));

    await setCompanyEmailAddressActive("51", false);
    const deactivateRequest = requests.find(request => request.method === "PATCH");
    assert.ok(deactivateRequest.url.endsWith("/api/company-emails/51/deactivate"));

    failAddressReads = true;
    await assert.rejects(
      getCompanyEmailAddresses("2"),
      /Company email service unavailable/
    );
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
