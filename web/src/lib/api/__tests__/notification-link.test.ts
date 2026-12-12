// Review C-low: a protocol-relative `data.link` ("//host") must not become a notification link off Agora.
import { expect, it } from "vitest";
import { notificationLink, type Notification } from "@/lib/api/notifications";

const n = (link: string): Notification => ({ id: "n1", kind: "unknown_kind", source: "agora", title: "t", body: "", data: { link }, read: false, created_at: "2026-01-01T00:00:00Z" });

it("keeps same-site links and drops other sites", () => {
  expect(notificationLink(n("/requests"))).toBe("/requests");
  expect(notificationLink(n("//evil.example/x"))).toBeNull();
  expect(notificationLink(n("/\\evil.example"))).toBeNull();
  expect(notificationLink(n("https://evil.example"))).toBeNull();
});
