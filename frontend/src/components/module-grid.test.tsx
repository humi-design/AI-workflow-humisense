import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ModuleGrid } from "./module-grid";

describe("ModuleGrid", () => {
  it("renders known modules with their descriptions", () => {
    render(<ModuleGrid modules={["api", "llm"]} />);

    expect(screen.getByText("API")).toBeInTheDocument();
    expect(screen.getByText("LLM")).toBeInTheDocument();
    expect(
      screen.getByText("Provider-independent OpenAI, Claude, Groq and Gemini gateway."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Scaffolded")).toHaveLength(2);
  });

  it("falls back gracefully for unknown modules", () => {
    render(<ModuleGrid modules={["experimental"]} />);

    expect(screen.getAllByText("experimental").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Module registered by the backend.")).toBeInTheDocument();
  });
});
