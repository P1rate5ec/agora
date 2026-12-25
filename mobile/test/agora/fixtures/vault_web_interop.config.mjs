// Runs vault_web_interop.test.ts with the web client's own code. From web/:
//   npx vitest run --config ../mobile/test/agora/fixtures/vault_web_interop.config.mjs            (check vault_phone.json)
//   WRITE=1 npx vitest run --config ../mobile/test/agora/fixtures/vault_web_interop.config.mjs    (make vault_web.json anew)
// vault_phone.json is made by the phone's code, from mobile/:
//   VAULT_PHONE_OUT=1 flutter test test/agora/vault_interop_test.dart
import path from "node:path";

const here = import.meta.dirname;
const web = path.resolve(here, "../../../../web");
export default {
  root: web,
  resolve: { alias: { "@": path.join(web, "src") } },
  server: { fs: { allow: [web, here] } },
  test: { environment: "node", globals: true, dir: here, include: ["vault_web_interop.test.ts"] },
};
