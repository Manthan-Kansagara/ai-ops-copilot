import { apiRequest } from "@/api/client";
import type { AnalyticsOverviewResponse } from "@/api/types";

export function getAnalyticsOverview(token: string) {
  return apiRequest<AnalyticsOverviewResponse>("/api/v1/analytics/overview", {
    token,
  });
}
