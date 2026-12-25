import { Suspense } from "react";
import { ReturnScreen } from "@/components/payments/CheckoutScreens";
import { RouteSkeleton } from "@/components/kit";

export default function Page() {
  return <Suspense fallback={<RouteSkeleton />}><ReturnScreen /></Suspense>;
}
