import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { PublicOnly, RequireAuth } from "@/components/auth/require-auth";
import { AppShell } from "@/components/layout/app-shell";
import { AuthProvider } from "@/providers/auth-provider";

const AcceptInvitationPage = lazy(() =>
  import("@/pages/accept-invitation").then((module) => ({ default: module.AcceptInvitationPage })),
);
const CompanionPage = lazy(() =>
  import("@/pages/companion").then((module) => ({ default: module.CompanionPage })),
);
const ConnectorDetailPage = lazy(() =>
  import("@/pages/connector-detail").then((module) => ({ default: module.ConnectorDetailPage })),
);
const ConnectorsPage = lazy(() =>
  import("@/pages/connectors").then((module) => ({ default: module.ConnectorsPage })),
);
const CanaryPage = lazy(() =>
  import("@/pages/canary").then((module) => ({ default: module.CanaryPage })),
);
const DocumentsPage = lazy(() =>
  import("@/pages/documents").then((module) => ({ default: module.DocumentsPage })),
);
const OperationsPage = lazy(() =>
  import("@/pages/operations").then((module) => ({ default: module.OperationsPage })),
);
const CopilotPage = lazy(() =>
  import("@/pages/copilot").then((module) => ({ default: module.CopilotPage })),
);
const ForgotPasswordPage = lazy(() =>
  import("@/pages/forgot-password").then((module) => ({ default: module.ForgotPasswordPage })),
);
const HomePage = lazy(() =>
  import("@/pages/home").then((module) => ({ default: module.HomePage })),
);
const InboxPage = lazy(() =>
  import("@/pages/inbox").then((module) => ({ default: module.InboxPage })),
);
const LoginPage = lazy(() =>
  import("@/pages/login").then((module) => ({ default: module.LoginPage })),
);
const MemoryPage = lazy(() =>
  import("@/pages/memory").then((module) => ({ default: module.MemoryPage })),
);
const MlIntelligencePage = lazy(() =>
  import("@/pages/ml-intelligence").then((module) => ({ default: module.MlIntelligencePage })),
);
const ModulesPage = lazy(() =>
  import("@/pages/modules").then((module) => ({ default: module.ModulesPage })),
);
const NotFoundPage = lazy(() =>
  import("@/pages/not-found").then((module) => ({ default: module.NotFoundPage })),
);
const ProductionPage = lazy(() =>
  import("@/pages/production").then((module) => ({ default: module.ProductionPage })),
);
const RegisterPage = lazy(() =>
  import("@/pages/register").then((module) => ({ default: module.RegisterPage })),
);
const ResetPasswordPage = lazy(() =>
  import("@/pages/reset-password").then((module) => ({ default: module.ResetPasswordPage })),
);
const SettingsPage = lazy(() =>
  import("@/pages/settings").then((module) => ({ default: module.SettingsPage })),
);
const VerifyEmailPage = lazy(() =>
  import("@/pages/verify-email").then((module) => ({ default: module.VerifyEmailPage })),
);
const WorkforcePage = lazy(() =>
  import("@/pages/workforce").then((module) => ({ default: module.WorkforcePage })),
);

function RouteFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background">
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
        Loading workspace…
      </p>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/verify-email" element={<VerifyEmailPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />
            <Route path="/accept-invitation" element={<AcceptInvitationPage />} />
            <Route element={<PublicOnly />}>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
            </Route>
            <Route element={<RequireAuth />}>
              <Route element={<AppShell />}>
                <Route index element={<HomePage />} />
                <Route path="inbox" element={<InboxPage />} />
                <Route path="production" element={<ProductionPage />} />
                <Route path="copilot" element={<CopilotPage />} />
                <Route path="memory" element={<MemoryPage />} />
                <Route path="ml" element={<MlIntelligencePage />} />
                <Route path="workforce" element={<WorkforcePage />} />
                <Route path="companion" element={<CompanionPage />} />
                <Route path="canary" element={<CanaryPage />} />
                <Route path="connectors" element={<ConnectorsPage />} />
                <Route path="connectors/:connectorId" element={<ConnectorDetailPage />} />
                <Route path="documents" element={<DocumentsPage />} />
                <Route path="operations" element={<OperationsPage />} />
                <Route path="settings" element={<SettingsPage />} />
                <Route path="modules" element={<ModulesPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Route>
          </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  );
}
