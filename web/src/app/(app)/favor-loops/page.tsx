import { Suspense } from "react";
import { FavorLoops } from "@/components/collab/favor-loops/FavorLoops";
import { RouteSkeleton } from "@/components/kit";

export default function FavorLoopsPage() {
  return (
    <Suspense fallback={<RouteSkeleton />}>
      <FavorLoops />
    </Suspense>
  );
}
