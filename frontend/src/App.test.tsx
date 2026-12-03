import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import App from "@/App";
import { QueryProvider } from "@/providers/query-provider";
import { ThemeProvider } from "@/providers/theme-provider";

function renderAt(path: string) {
  window.history.pushState({}, "", path);
  return render(
    <ThemeProvider>
      <QueryProvider>
        <App />
      </QueryProvider>
    </ThemeProvider>,
  );
}

describe("Humisense application shell", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  it("renders the operating shell and home dashboard", () => {
    renderAt("/");

    expect(screen.getByRole("heading", { name: "Good morning, Maya." })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Unified Inbox/ })).toBeInTheDocument();
    expect(screen.getByText("Today's work")).toBeInTheDocument();
    expect(screen.getAllByText("Demo data").length).toBeGreaterThan(0);
  });

  it("navigates from home to the unified inbox", async () => {
    const user = userEvent.setup();
    renderAt("/");

    await user.click(screen.getByRole("link", { name: /Unified Inbox/ }));

    expect(await screen.findByRole("heading", { name: "Unified Inbox" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New work item" })).toBeInTheDocument();
  });

  it("captures a work item through the inbox dialog", async () => {
    const user = userEvent.setup();
    renderAt("/inbox");

    await user.click(screen.getByRole("button", { name: "New work item" }));
    await user.type(screen.getByLabelText("Title"), "Compressor C spare sensor arrival check");
    await user.type(screen.getByLabelText("Description"), "Confirm the spare arrives before the afternoon shift.");
    await user.click(screen.getByRole("button", { name: "Create work item" }));

    expect(await screen.findByText("Compressor C spare sensor arrival check")).toBeInTheDocument();
    expect(screen.getByText("Work item saved locally for this demo session.")).toBeInTheDocument();
  });
});
