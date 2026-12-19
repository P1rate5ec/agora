// Workspaces: the page of one workspace (status, keys, billing, storage, devices, sponsors, own-server enrolment)
// and the group's own-server request. Routes: services/agora/modules/workspaces/*routes*.py and router.py.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, json, list, num, person, req, tags, text, view } from "./dsl";

const W = "/workspaces/{pid}";

export const WORKSPACES: Record<string, Extension> = {
  workspaces: {
    patch: {
      "This group's workspaces": {
        hint: "Open the workspace to manage keys, billing, storage, devices and its audit trail.",
        actions: [
          button("Retry setup", "/workspaces/{id}/retry", { body: {}, showIf: { key: "state", values: ["failed"] } }),
        ],
        detail: [
          view("Status", W),
          view("Audit trail", `${W}/events`, "Every lifecycle step and who asked for it."),
          act("My admin key", "Register my public key", `${W}/keys/me`, [req(text("public_key", "Your X25519 (age) public key", { example: "age1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq" }))],
            { method: "PUT", hint: "Agora stores public keys only." }),
          { ...view("Recovery shares", `${W}/shares`), create: { label: "Set recovery policy", method: "PUT", path: `${W}/shamir`, fields: [
            req(num("k", "Shares needed to recover", { initial: "2" })), req(num("n", "Shares handed out", { initial: "3" })),
          ] }, hint: "The recovery secret is split on your server; Agora stores only the policy." },
          { ...view("Upload rules", `${W}/upload-rules/config`), create: { label: "Change upload rules", method: "PUT", path: `${W}/upload-rules`, fields: [
            { name: "rules", label: "Rules", type: "multi", options: ["malware_scan", "strip_metadata", "redact_personal_data"], example: ["malware_scan"], required: true },
          ] }, hint: "A change goes to a group vote; an admin then applies it on the server." },
          { ...view("Usage and cost", `${W}/usage`), create: { label: "Change who pays", method: "PUT", path: `${W}/billing-split`, fields: [
            choice("mode", "Split", ["equal", "single", "custom"], { required: true }),
            person("payer_id", "Payer (for a single payer)", { includeMe: true }),
            json("shares", "Shares (for a custom split)", { hint: "Member id to share, for example {\"<member id>\": 60, \"<member id>\": 40}.", example: {} }),
          ] } },
          view("Storage", `${W}/storage`),
          list("Stored files", `${W}/storage/objects`, { titleKeys: ["key"], metaKeys: ["size", "last_modified"], itemKey: "key", actions: [
            button("Get download link", `${W}/storage/download-url`, { body: { key: "{id}" }, show: true }),
            button("Delete", `${W}/storage/objects?key={id}`, { method: "DELETE", danger: true }),
          ] }),
          act("Upload link", "Get upload link", `${W}/storage/upload-url`, [
            req(text("key", "File name in storage", { example: "data/run-1.csv" })), req(num("size", "Size in bytes", { initial: "1024" })),
            num("expires", "Link lifetime in seconds", { initial: "900" }),
          ], { show: true, hint: "The link uploads straight to the workspace's storage; the file does not pass through Agora's app." }),
          act("Download link", "Get download link", `${W}/storage/download-url`, [req(text("key", "File name in storage", { example: "data/run-1.csv" })), num("expires", "Link lifetime in seconds", { initial: "900" })], { show: true }),
          { ...list("My devices on the private network", `${W}/mesh/devices`, { titleKeys: ["label", "id"], metaKeys: ["status", "created_at"], actions: [
            button("Remove", `${W}/mesh/devices/{id}`, { method: "DELETE", danger: true }),
          ] }), create: { label: "Add a device", path: `${W}/mesh/devices`, fields: [text("label", "Device name", { initial: "laptop" })], show: true } },
          act("Sponsor a member", "Add sponsorship", `${W}/sponsors`, [req(person("beneficiary_user_id", "Member you pay for")), req(num("max_monthly_minor", "Monthly limit (cents)", { initial: "1000" }))], { show: true }),
          act("Stop a sponsorship", "Revoke sponsorship", `${W}/sponsors/{sponsorship_id}`, [idInPath("sponsorship_id", "Sponsorship id", "Shown when the sponsorship was added.")], { method: "DELETE" }),
          act("Settle sponsorships", "Settle this period", `${W}/sponsors/settle`, [], { show: true }),
          act("Own server: new enrolment code", "Issue a new code", `${W}/own-server/token`, [], { show: true, hint: "For a server the group already owns. The code is shown once." }),
          act("Own server: detach", "Detach this server", `${W}/own-server/detach`, [], { hint: "Agora forgets the server. Nothing on the server is touched." }),
          act("Confirm ending", "Wipe and end this workspace", `${W}/end/confirm`, [req(text("confirm", "Type the group's exact name to confirm"))],
            { hint: "Only after \"End\" was requested. This erases the server and cannot be undone: export first." }),
        ],
      },
    },
    sections: [
      act("Use a server the group already owns", "Request enrolment", "/workspaces/groups/{group_id}/own-server", [
        { name: "admin_keys", label: "Your admin public key (X25519)", type: "admin-key", required: true, hint: "Agora stores public keys only." },
        { name: "declaration", label: "Who administers the machine", type: "text", required: true, wrapKey: "administrator", hint: "A person, a team or an IT office.", example: "Lab IT office" },
        choice("template", "Template", ["mix", "notebooks", "files", "code"]),
        check("encrypted_volume", "The data volume is encrypted", { initial: "off" }),
      ], { show: true, hint: "You get a one-time enrolment code to run on the server. Agora never gets a login to it." }),
      act("Shared compute pool", "Donate to the pool", "/workspaces/pool/donate", [req(num("amount_minor", "Amount (cents)", { initial: "500" }))],
        { show: true, hint: "Donations help groups that cannot pay for a workspace. No money moves until payments are switched on for this server." }),
    ],
  },
};
