"use client";
import { useParams, usePathname } from "next/navigation";
import { useEffect } from "react";
import { ErrorBody, type ErrorPageProps } from "@/components/ErrorBody";
import { reportCrash } from "@/lib/crash";

/** Pages outside the app shell, and the shell itself. */
export default function RootError({ error, retry }: ErrorPageProps) {
  const pathname = usePathname();
  const params = useParams();
  useEffect(() => reportCrash(error, pathname ?? "/", params ?? {}), [error, pathname, params]);
  return <ErrorBody error={error} retry={retry} />;
}
