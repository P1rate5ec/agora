import type { Metadata } from "next";
import { PublicCheck } from "@/components/humanhand/PublicCheck";

export const metadata: Metadata = { title: "Agora" }; // the page may not exist yet: its name is not given away

export default function CheckRecordPage() {
  return <PublicCheck />;
}
