import { Suspense } from "react";
import { PracticeScreen } from "@/components/payments/CheckoutScreens";
import { RouteSkeleton } from "@/components/kit";

export default function Page() {
  return <Suspense fallback={<RouteSkeleton />}><PracticeScreen /></Suspense>;
}
