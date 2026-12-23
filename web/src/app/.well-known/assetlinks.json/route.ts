import { appLinkFile, assetLinks } from "@/lib/appLinks";

export const dynamic = "force-dynamic"; // the setting is read per request, not at build time

export function GET(): Response {
  return appLinkFile(assetLinks());
}
