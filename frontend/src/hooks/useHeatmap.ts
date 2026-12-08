import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AnalyzeRequest, AnalyzeResponse } from "../api/types";

export interface AnalysisResult {
  id: number; // changes on every analysis, so the heatmap is fetched exactly once per analysis
  request: AnalyzeRequest;
  data: AnalyzeResponse;
}

/** Fetched once per analysis. Dragging the slider afterwards never touches the network. */
export function useHeatmap(result: AnalysisResult | null) {
  return useQuery({
    queryKey: ["heatmap", result?.id],
    enabled: !!result,
    staleTime: Infinity,
    retry: 1,
    queryFn: () =>
      api.heatmap({
        points: result!.data.heatmap_points,
        departure_time: result!.request.departure_time,
        load_weight: result!.request.load_weight,
      }),
  });
}
