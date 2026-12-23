"use client";
import { useParams, usePathname } from "next/navigation";
import { useEffect } from "react";
import { ErrorBody, type ErrorPageProps } from "@/components/ErrorBody";
import { reportCrash } from "@/lib/crash";

/** A page inside the app shell: the navigation stays, so the rest of Agora is one press away. */
export default function AppError({ error, retry }: ErrorPageProps) {
  const pathname = usePathname();
  const params = useParams();
  useEffect(() => reportCrash(error, pathname ?? "/", params ?? {}), [error, pathname, params]);
  return <ErrorBody as="div" error={error} retry={retry} />;
}
