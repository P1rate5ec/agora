import { Skeleton } from "@/components/kit/Skeleton";

/** Shown by Next.js while this route segment loads (instead of a blank page). */
export default function Loading() {
  return <div className="route-loading"><Skeleton variant="card" count={2} label="Loading suggestions" /></div>;
}
