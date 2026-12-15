import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/hooks/useAuth";

interface ProtectedRouteProps {
  children: ReactNode;
  requireReviewer?: boolean;
  requireAdmin?: boolean;
}

export function ProtectedRoute({
  children,
  requireReviewer = false,
  requireAdmin = false,
}: ProtectedRouteProps) {
  const { isAuthenticated, isReviewer, isAdmin, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <p className="text-sm text-muted-foreground">Restoring session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requireAdmin && !isAdmin) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Admin access required</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Your account does not have permission to view this section.
          </p>
        </CardContent>
      </Card>
    );
  }

  if (requireReviewer && !isReviewer) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Reviewer access required</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Reviewer or admin permissions are required to inspect workflow
            approvals.
          </p>
        </CardContent>
      </Card>
    );
  }

  return <>{children}</>;
}
