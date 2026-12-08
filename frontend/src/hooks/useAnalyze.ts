import { useMutation } from "@tanstack/react-query";
import { api } from "../api/client";

export const useAnalyze = () => useMutation({ mutationFn: api.analyze });
