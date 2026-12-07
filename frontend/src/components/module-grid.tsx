import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface ModuleInfo {
  label: string;
  description: string;
}

const MODULE_INFO: Record<string, ModuleInfo> = {
  api: { label: "API", description: "Versioned HTTP surface, dependencies and route modules." },
  core: { label: "Core", description: "Settings, structured logging, errors and middleware." },
  database: { label: "Database", description: "Async MySQL engine, session lifecycle and health." },
  models: { label: "Models", description: "SQLAlchemy models with tenant-scoped keys." },
  schemas: { label: "Schemas", description: "Pydantic contracts for every request and response." },
  repositories: { label: "Repositories", description: "Organization-scoped data access layer." },
  services: { label: "Services", description: "Business logic kept out of HTTP handlers." },
  security: { label: "Security", description: "Password hashing, JWT primitives and tenant context." },
  connectors: { label: "Connectors", description: "Adapters for OPC-UA, MQTT, ERP and historians." },
  intelligence: { label: "Intelligence", description: "Domain engines that turn signals into insights." },
  llm: { label: "LLM", description: "Provider-independent OpenAI, Claude, Groq and Gemini gateway." },
  ml: { label: "ML", description: "pandas, NumPy and scikit-learn model runtime." },
  agents: { label: "Agents", description: "Agent specifications and execution runtime." },
  workflows: { label: "Workflows", description: "Durable multi-step orchestration definitions." },
  memory: { label: "Memory", description: "Namespaced, organization-scoped knowledge store." },
  tasks: { label: "Tasks", description: "Cron-compatible scheduled jobs and CLI runner." },
};

export function ModuleGrid({ modules }: { modules: string[] }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {modules.map((name) => {
        const info = MODULE_INFO[name] ?? {
          label: name,
          description: "Module registered by the backend.",
        };
        return (
          <Card key={name} className="transition-colors hover:border-primary/40">
            <CardHeader className="gap-2">
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="text-base">{info.label}</CardTitle>
                <Badge variant="outline" className="font-mono text-[10px]">
                  {name}
                </Badge>
              </div>
              <CardDescription>{info.description}</CardDescription>
            </CardHeader>
            <CardContent>
              <Badge variant="secondary">Scaffolded</Badge>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
