import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  fetchOverview,
  fetchKeywords,
  fetchSentiment,
  fetchSentimentCompare,
  fetchPipelineStatus,
  fetchKafkaTopics,
  fetchModels,
  fetchDrift,
  fetchFlinkJobs,
  fetchAlerts,
  setKeywords,
} from "@/lib/api";

export function useOverview() {
  return useQuery({
    queryKey: ["overview"],
    queryFn: fetchOverview,
    refetchInterval: 30_000,
  });
}

export function useKeywords() {
  return useQuery({
    queryKey: ["keywords"],
    queryFn: fetchKeywords,
    refetchInterval: 30_000,
  });
}

export function useSentiment(keyword: string, range?: string) {
  return useQuery({
    queryKey: ["sentiment", keyword, range],
    queryFn: () => fetchSentiment(keyword, 720, range),
    enabled: !!keyword,
    refetchInterval: 30_000,
  });
}

export function useSentimentCompare(keywords: string[], range?: string) {
  return useQuery({
    queryKey: ["compare", keywords, range],
    queryFn: () => fetchSentimentCompare(keywords, range),
    enabled: keywords.length > 0,
    refetchInterval: 30_000,
  });
}

export function usePipelineStatus() {
  return useQuery({
    queryKey: ["pipeline"],
    queryFn: fetchPipelineStatus,
    refetchInterval: 15_000,
  });
}

export function useKafkaTopics() {
  return useQuery({
    queryKey: ["kafka"],
    queryFn: fetchKafkaTopics,
    refetchInterval: 15_000,
  });
}

export function useModels() {
  return useQuery({
    queryKey: ["models"],
    queryFn: fetchModels,
    staleTime: 5 * 60_000,
    refetchInterval: 60_000,
  });
}

export function useSetKeywords() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: setKeywords,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["keywords"] });
      queryClient.invalidateQueries({ queryKey: ["overview"] });
    },
  });
}

export function useDrift() {
  return useQuery({
    queryKey: ["drift"],
    queryFn: fetchDrift,
    refetchInterval: 60_000,
  });
}

export function useFlinkJobs() {
  return useQuery({
    queryKey: ["flink-jobs"],
    queryFn: fetchFlinkJobs,
    refetchInterval: 30_000,
  });
}

export function useAlerts() {
  return useQuery({
    queryKey: ["alerts"],
    queryFn: fetchAlerts,
    refetchInterval: 30_000,
  });
}

export function useStreamSentiment(keyword: string) {
  return useQuery({
    queryKey: ["stream", keyword],
    queryFn: () => fetchSentiment(keyword, 20),
    enabled: !!keyword,
    refetchInterval: 5_000,
  });
}
