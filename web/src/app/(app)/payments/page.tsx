import { Suspense } from "react";
import { PaymentsScreen } from "@/components/payments/PaymentsScreen";
import { RouteSkeleton } from "@/components/kit";

export default function Page() {
  return <Suspense fallback={<RouteSkeleton />}><PaymentsScreen /></Suspense>;
}
