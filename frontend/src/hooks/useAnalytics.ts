import { useQuery } from "@tanstack/react-query";

import { getAnalyticsOverview } from "@/api/analytics";
import { useAuth } from "@/hooks/useAuth";

export function useAnalyticsOverview() {
  const { token, isAdmin } = useAuth();
  return useQuery({
    queryKey: ["analytics-overview"],
    queryFn: () => getAnalyticsOverview(token ?? ""),
    enabled: Boolean(token && isAdmin),
  });
}
