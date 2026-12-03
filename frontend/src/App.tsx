import { BrowserRouter, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { CompanionPage } from "@/pages/companion";
import { CopilotPage } from "@/pages/copilot";
import { HomePage } from "@/pages/home";
import { InboxPage } from "@/pages/inbox";
import { ModulesPage } from "@/pages/modules";
import { NotFoundPage } from "@/pages/not-found";
import { ProductionPage } from "@/pages/production";
import { SettingsPage } from "@/pages/settings";
import { WorkforcePage } from "@/pages/workforce";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<HomePage />} />
          <Route path="inbox" element={<InboxPage />} />
          <Route path="production" element={<ProductionPage />} />
          <Route path="copilot" element={<CopilotPage />} />
          <Route path="workforce" element={<WorkforcePage />} />
          <Route path="companion" element={<CompanionPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="modules" element={<ModulesPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
