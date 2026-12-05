import { createContext, useContext } from "react";
import type { Handler } from "./api";

export const HandlerContext = createContext<Handler | null>(null);

export function useHandler(): Handler | null {
  return useContext(HandlerContext);
}
