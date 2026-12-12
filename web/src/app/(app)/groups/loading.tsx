import { RouteSkeleton } from "@/components/kit/RouteSkeleton";

/** Shown by Next.js while this route segment loads: the route-shaped skeleton the shell also shows on first paint. */
export default function Loading() {
  return <div className="route-loading"><RouteSkeleton /></div>;
}
