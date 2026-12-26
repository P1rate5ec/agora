"use client";
// Counts errors that no error page catches (lib/crash.ts): where in the code, never what was on the screen.
import { useEffect } from "react";
import { listenForErrors } from "@/lib/crash";

export function ErrorReporting() {
  useEffect(() => listenForErrors(), []);
  return null;
}
