import { Skeleton } from "@/components/kit/Skeleton";

/** Shown by Next.js while this route segment loads (instead of a blank page). */
export default function Loading() {
  return <div className="route-loading"><Skeleton variant="row" count={6} label="Loading notifications" /></div>;
}
