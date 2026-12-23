// The version recorded when a member accepts (services/agora/modules/account/terms.py CURRENT) names the texts shown on
// /terms and /privacy. Changing either page's "updated" date without the server's version would record a wrong one.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { PRIVACY } from "@/content/legal/privacy";
import { TERMS } from "@/content/legal/terms";

it("the server's terms version matches the pages", () => {
  const py = readFileSync(join(process.cwd(), "../services/agora/modules/account/terms.py"), "utf8");
  expect(/^CURRENT = "([^"]+)"/m.exec(py)?.[1]).toBe(`terms-${TERMS.updated}_privacy-${PRIVACY.updated}`);
});
