"use client";
import { createContext, useContext } from "react";

/** Tools whose module is on but whose own server switch is off (the shell asks once per sign-in): their addresses, or
 * null while that is not known yet. Nothing may be announced or listed as usable before it is known. */
export const HiddenTools = createContext<string[] | null>([]);
export const useHiddenTools = () => useContext(HiddenTools);
