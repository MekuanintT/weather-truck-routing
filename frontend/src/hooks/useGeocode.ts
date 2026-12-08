import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { useDebounce } from "./useDebounce";

export function useGeocode(text: string, enabled: boolean) {
  const q = useDebounce(text.trim(), 300);
  return useQuery({
    queryKey: ["geocode", q],
    queryFn: ({ signal }) => api.geocode(q, signal),
    enabled: enabled && q.length >= 3,
    staleTime: 5 * 60_000,
  });
}
