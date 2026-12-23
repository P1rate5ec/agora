"use client";
import { useEffect } from "react";
import "./globals.css";
import { ErrorBody, type ErrorPageProps } from "@/components/ErrorBody";
import { reportCrash } from "@/lib/crash";

/** The root layout itself failed. This replaces the whole document, so it brings its own styles (ErrorBody
 * sets the stored theme and language again); it uses no provider and no router. */
export default function GlobalError({ error, retry }: ErrorPageProps) {
  useEffect(() => reportCrash(error, window.location.pathname, null), [error]);
  return (
    <html lang="en" suppressHydrationWarning>
      <body><ErrorBody error={error} retry={retry} /></body>
    </html>
  );
}
