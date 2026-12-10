"use client";

import { buttonVariants } from "@/components/ui/button";
import { useProviders } from "@/hooks/useProviders";
import { cn } from "@/lib/utils";
import type { IdentityProvider } from "@/schemas/auth";

const PROVIDER_LABELS: Record<IdentityProvider, string> = {
  google: "Google",
  github: "GitHub",
};

/**
 * Login with Google or GitHub (BR-016). Each button is a full page navigation to FastAPI's start route
 * through the /api/v1 proxy, never a fetch: the provider's page must open in the browser. Shows nothing
 * while loading, on error or when no provider is on.
 */
export function ProviderButtons() {
  const { data } = useProviders();
  const providers = data?.providers ?? [];
  if (providers.length === 0) return null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        {providers.map((provider) => (
          <a
            key={provider}
            href={`/api/v1/auth/${provider}/start`}
            className={cn(buttonVariants({ variant: "outline" }), "h-11 w-full sm:h-9")}
          >
            Continuar com {PROVIDER_LABELS[provider]}
          </a>
        ))}
      </div>
      <div className="flex items-center gap-3 text-xs text-muted-foreground">
        <span className="h-px flex-1 bg-border" aria-hidden />
        ou
        <span className="h-px flex-1 bg-border" aria-hidden />
      </div>
    </div>
  );
}
