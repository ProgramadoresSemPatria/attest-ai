import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createTRPCClient, TRPCClientError, type TRPCLink, routerType } from "@trpc/client";
import type { inferRouterInputs, inferRouterOutputs, TRPC_ERROR_CODE_KEY } from "@trpc/server";
import { observable } from "@trpc/server/observable";
import { Component, type ReactNode } from "react";

import { Toaster } from "@/components/ui/sonner";
import type { ErrorCode } from "@/constants/errorCodes";
import type { AppRouter } from "@/server/api/root";
import { TRPCProvider } from "@/trpc/client";
import { makeQueryClient } from "@/trpc/queryClient";

import { RedirectError } from "./navigation";

type Inputs = inferRouterInputs<AppRouter>;
type Outputs = inferRouterOutputs<AppRouter>;
type Procedure = { [A in keyof Outputs]: `${A}.${keyof Outputs[A] & string}` }[keyof Outputs];
type At<Map, P> = P extends `${infer A}.${infer N}` ? (A extends keyof Map ? (N extends keyof Map[A] ? Map[A][N] : never) : never) : never;

/**
 * How the BFF answers each procedure the component calls, typed by the real router: a changed answer breaks
 * the tests' types. A handler throws `apiError(...)` to refuse, or returns a promise to hold the answer.
 */
export type Script = { [P in Procedure]?: (input: At<Inputs, P>) => At<Outputs, P> | Promise<At<Outputs, P>> };

export type Call = { path: string; input: unknown };

let unscripted: string[] = [];

/** The calls no script answered since the last time it was asked; `setup.ts` fails the test on any. */
export function takeUnscriptedCalls(): string[] {
  const calls = unscripted;
  unscripted = [];
  return calls;
}

const HTTP_CODES: Record<number, TRPC_ERROR_CODE_KEY> = {
  400: "BAD_REQUEST",
  401: "UNAUTHORIZED",
  403: "FORBIDDEN",
  404: "NOT_FOUND",
  409: "CONFLICT",
  422: "UNPROCESSABLE_CONTENT",
  429: "TOO_MANY_REQUESTS",
  503: "SERVICE_UNAVAILABLE",
};

/** A refusal as it reaches the browser: the shape the BFF's `errorFormatter` sends, FastAPI's code included. */
export function apiError(httpStatus: number, apiCode: ErrorCode | null): TRPCClientError<AppRouter> {
  const code = HTTP_CODES[httpStatus] ?? "INTERNAL_SERVER_ERROR";
  return TRPCClientError.from<AppRouter>({
    error: { message: "Refused by the script.", code: -32603, data: { code, httpStatus, apiCode } },
  });
}

/** An answer the test releases when it wants, to look at the screen while the request is on its way. */
export function held<T>() {
  let release: (value: T) => void = () => undefined;
  const answer = new Promise<T>((resolve) => {
    release = resolve;
  });
  return { answer, release };
}

function scriptedLink(script: Script, calls: Call[]): TRPCLink<AppRouter> {
  return () =>
    ({ op }) =>
      observable((observer) => {
        calls.push({ path: op.path, input: op.input });
        const answer = script[op.path as Procedure] as ((input: unknown) => unknown) | undefined;
        if (!answer) unscripted.push(op.path);
        Promise.resolve()
          .then(() => {
            if (!answer) throw apiError(500, null);
            return answer(op.input);
          })
          .then(
            (data) => {
              observer.next({ result: { type: "data", data } });
              observer.complete();
            },
            (error: unknown) => observer.error(TRPCClientError.from<AppRouter>(error as Error)),
          );
      });
}

/** Takes a redirect thrown while rendering, as Next's router does, and shows nothing; any other error goes on. */
class RedirectBoundary extends Component<{ children: ReactNode }, { redirected: boolean }> {
  override state = { redirected: false };

  static getDerivedStateFromError(error: unknown) {
    if (error instanceof RedirectError) return { redirected: true };
    throw error;
  }

  override render() {
    return this.state.redirected ? null : this.props.children;
  }
}

/**
 * Renders `ui` as the app does: the real QueryClient (its retry rule, without the waits), the real tRPC hooks
 * and the toasts. Only the network is replaced, by `script`. `calls` lists what reached it, in order.
 */
export function renderApp(ui: ReactNode, script: Script = {}) {
  const calls: Call[] = [];
  const queryClient: QueryClient = makeQueryClient();
  const defaults = queryClient.getDefaultOptions();
  queryClient.setDefaultOptions({ ...defaults, queries: { ...defaults.queries, retryDelay: 0 } });
  const trpcClient = createTRPCClient({ router: routerType<AppRouter>(), links: [scriptedLink(script, calls)] });
  const user = userEvent.setup();
  const view = render(
    <QueryClientProvider client={queryClient}>
      <TRPCProvider trpcClient={trpcClient} queryClient={queryClient}>
        <RedirectBoundary>{ui}</RedirectBoundary>
        <Toaster theme="dark" />
      </TRPCProvider>
    </QueryClientProvider>,
    // React reports every caught error; a redirect is expected, anything else stays visible.
    { onCaughtError: (error) => (error instanceof RedirectError ? undefined : console.error(error)) },
  );
  return {
    ...view,
    user,
    queryClient,
    calls,
    /** The inputs sent to one procedure, in order. */
    sentTo: (path: Procedure) => calls.filter((call) => call.path === path).map((call) => call.input),
  };
}
