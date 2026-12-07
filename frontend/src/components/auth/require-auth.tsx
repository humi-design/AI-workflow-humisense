import { Navigate, Outlet, useLocation } from "react-router-dom";

import { MfaEnrollmentPage } from "@/pages/mfa-enrollment";
import { useAuth } from "@/providers/auth-provider";

export function RequireAuth() {
  const { status, session } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <div className="flex flex-col items-center gap-3">
          <span className="size-6 animate-spin border-2 border-primary border-t-transparent" />
          <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
            Restoring secure session
          </p>
        </div>
      </div>
    );
  }

  if (status === "unauthenticated") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (session?.mfaEnrollmentRequired) {
    return <MfaEnrollmentPage />;
  }

  return <Outlet />;
}

export function PublicOnly() {
  const { status } = useAuth();
  if (status === "authenticated") {
    return <Navigate to="/" replace />;
  }
  if (status === "loading") {
    return null;
  }
  return <Outlet />;
}
