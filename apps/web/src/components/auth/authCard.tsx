import type { ReactNode } from "react";

import { Wordmark } from "@/components/header/wordmark";
import { Card, CardContent } from "@/components/ui/card";

type AuthCardProps = {
  title: string;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
};

/** The frame of the auth pages (and the 404 and error pages): the logo, which links home, above a centered card. */
export function AuthCard({ title, description, children, footer }: AuthCardProps) {
  return (
    <main className="flex flex-1 flex-col items-center px-4 py-10 sm:justify-center sm:py-16">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <Wordmark className="self-center text-xl" />
        <Card className="sm:[--card-spacing:--spacing(6)]">
          <CardContent className="flex flex-col gap-6">
            <header className="flex flex-col gap-1.5">
              <h1 className="text-xl font-semibold tracking-tight text-balance">{title}</h1>
              {typeof description === "string" ? (
                <p className="text-sm text-pretty text-muted-foreground">{description}</p>
              ) : (
                description
              )}
            </header>
            {children}
          </CardContent>
        </Card>
        {footer ? <div className="text-center text-sm text-muted-foreground">{footer}</div> : null}
      </div>
    </main>
  );
}
