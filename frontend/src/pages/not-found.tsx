import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-4 text-center">
      <p className="font-mono text-xs uppercase tracking-[0.3em] text-muted-foreground">
        Error 404
      </p>
      <h2 className="text-3xl font-semibold tracking-tight">This route is not wired yet.</h2>
      <p className="max-w-md text-sm text-muted-foreground">
        The page you requested does not exist in this release of the Humisense Brain console.
      </p>
      <Button asChild>
        <Link to="/">
          <ArrowLeft aria-hidden="true" />
          Back to overview
        </Link>
      </Button>
    </div>
  );
}
