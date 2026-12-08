import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

/** The risk rules come from the backend, generated from the same constants the code uses. */
export const useRules = (enabled: boolean) =>
  useQuery({ queryKey: ["rules"], queryFn: api.rules, enabled, staleTime: Infinity });
