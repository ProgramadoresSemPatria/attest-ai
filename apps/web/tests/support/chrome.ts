// A minimal headless Chrome driver over the DevTools Protocol, for the opt-in end-to-end tests: no
// Playwright or Puppeteer dependency, only Node's built-in WebSocket. Each browser gets a fresh profile in a
// temporary directory, removed once Chrome has exited (Chrome writes to it while shutting down, so a removal
// before the exit leaves the folder behind). A run that ends without closing its browsers (a crash, a kill
// by the driving pytest) still removes the profiles it created, and only those.
import { type ChildProcess, spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

type Message = { id?: number; method?: string; params?: Record<string, unknown>; sessionId?: string; result?: unknown; error?: { message: string } };
type Listener = (params: Record<string, unknown>, sessionId: string | undefined) => void;

export interface DocumentResponse {
  status: number;
  headers: Record<string, string>;
}

const STEP_TIMEOUT_MS = 20_000;
const EXIT_TIMEOUT_MS = 10_000;

/** Browsers this process launched and has not closed: cleaned up synchronously if the process exits. */
const open = new Set<{ process: ChildProcess; profile: string }>();
process.once("exit", () => {
  for (const { process: child, profile } of open) {
    child.kill("SIGKILL");
    rmSync(profile, { recursive: true, force: true });
  }
});

export class Chrome {
  private nextId = 1;
  private readonly pending = new Map<number, { resolve: (value: unknown) => void; reject: (error: Error) => void }>();
  private readonly listeners = new Set<{ method: string; listener: Listener }>();

  private constructor(
    private readonly process: ChildProcess,
    private readonly profile: string,
    private readonly socket: WebSocket,
    private readonly entry: { process: ChildProcess; profile: string },
  ) {
    socket.addEventListener("message", (event) => this.receive(JSON.parse(String(event.data)) as Message));
  }

  static async launch(executable: string): Promise<Chrome> {
    const profile = mkdtempSync(join(tmpdir(), "attest-e2e-chrome-"));
    const child = spawn(
      executable,
      [
        "--headless=new",
        "--remote-debugging-port=0",
        `--user-data-dir=${profile}`,
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--disable-extensions",
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        "about:blank",
      ],
      { stdio: "ignore" },
    );
    const entry = { process: child, profile };
    open.add(entry);
    const endpoint = await waitFor(() => {
      try {
        const [port, path] = readFileSync(join(profile, "DevToolsActivePort"), "utf8").split("\n");
        return port && path ? `ws://127.0.0.1:${port}${path}` : null;
      } catch {
        return null;
      }
    }, "Chrome's DevTools endpoint");
    const socket = new WebSocket(endpoint);
    await new Promise((resolve, reject) => {
      socket.addEventListener("open", resolve, { once: true });
      socket.addEventListener("error", () => reject(new Error("could not connect to Chrome")), { once: true });
    });
    return new Chrome(child, profile, socket, entry);
  }

  async newPage(): Promise<Page> {
    const { targetId } = (await this.send("Target.createTarget", { url: "about:blank" })) as { targetId: string };
    const { sessionId } = (await this.send("Target.attachToTarget", { targetId, flatten: true })) as { sessionId: string };
    const page = new Page(this, sessionId);
    await Promise.all([page.send("Page.enable"), page.send("Network.enable"), page.send("Runtime.enable")]);
    return page;
  }

  async close(): Promise<void> {
    try {
      await this.send("Browser.close");
    } catch {
      // Already gone.
    }
    this.socket.close();
    await this.exited();
    rmSync(this.profile, { recursive: true, force: true, maxRetries: 5 });
    open.delete(this.entry);
  }

  /** Waits for Chrome to exit after Browser.close; kills it if it has not within EXIT_TIMEOUT_MS. */
  private async exited(): Promise<void> {
    if (this.process.exitCode !== null || this.process.signalCode !== null) return;
    const exit = once(this.process, "exit");
    const timer = setTimeout(() => this.process.kill("SIGKILL"), EXIT_TIMEOUT_MS);
    try {
      await exit;
    } finally {
      clearTimeout(timer);
    }
  }

  send(method: string, params: Record<string, unknown> = {}, sessionId?: string): Promise<unknown> {
    const id = this.nextId++;
    this.socket.send(JSON.stringify({ id, method, params, sessionId }));
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      setTimeout(() => {
        if (this.pending.delete(id)) reject(new Error(`${method} timed out`));
      }, STEP_TIMEOUT_MS).unref();
    });
  }

  on(method: string, listener: Listener): () => void {
    const entry = { method, listener };
    this.listeners.add(entry);
    return () => this.listeners.delete(entry);
  }

  private receive(message: Message): void {
    if (message.id !== undefined) {
      const waiter = this.pending.get(message.id);
      if (!waiter) return;
      this.pending.delete(message.id);
      if (message.error) waiter.reject(new Error(message.error.message));
      else waiter.resolve(message.result);
      return;
    }
    for (const { method, listener } of this.listeners) {
      if (method === message.method) listener(message.params ?? {}, message.sessionId);
    }
  }
}

export class Page {
  constructor(
    private readonly chrome: Chrome,
    private readonly sessionId: string,
  ) {}

  send(method: string, params: Record<string, unknown> = {}): Promise<unknown> {
    return this.chrome.send(method, params, this.sessionId);
  }

  /** Loads `url` and waits for the load event; returns the main document's status and headers. */
  async visit(url: string): Promise<DocumentResponse> {
    const response = this.documentResponse();
    const loaded = this.event("Page.loadEventFired");
    const { errorText } = (await this.send("Page.navigate", { url })) as { errorText?: string };
    if (errorText) throw new Error(`navigation failed: ${errorText}`);
    const [document] = await Promise.all([response, loaded]);
    return document;
  }

  /** Starts loading `url` without waiting for it to finish; resolves once the document's headers arrive. */
  async start(url: string): Promise<{ response: DocumentResponse; loaded: Promise<unknown> }> {
    const response = this.documentResponse();
    const loaded = this.event("Page.loadEventFired");
    await this.send("Page.navigate", { url });
    return { response: await response, loaded };
  }

  async evaluate<T>(expression: string, options: { userGesture?: boolean } = {}): Promise<T> {
    const { result, exceptionDetails } = (await this.send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
      userGesture: options.userGesture ?? false,
    })) as { result: { value: T }; exceptionDetails?: unknown };
    if (exceptionDetails) throw new Error(`evaluation failed: ${JSON.stringify(exceptionDetails)}`);
    return result.value;
  }

  async waitUntil(expression: string, what: string): Promise<void> {
    await waitFor(async () => ((await this.evaluate<boolean>(expression)) ? true : null), what);
  }

  async setCookie(url: string, name: string, value: string): Promise<void> {
    const { success } = (await this.send("Network.setCookie", { url, name, value, path: "/" })) as { success: boolean };
    if (!success) throw new Error(`cookie ${name} was refused`);
  }

  private documentResponse(): Promise<DocumentResponse> {
    return new Promise((resolve) => {
      const stop = this.chrome.on("Network.responseReceived", (params, sessionId) => {
        if (sessionId !== this.sessionId || params.type !== "Document") return;
        const response = params.response as { status: number; headers: Record<string, string> };
        const headers = Object.fromEntries(Object.entries(response.headers).map(([k, v]) => [k.toLowerCase(), v]));
        stop();
        resolve({ status: response.status, headers });
      });
    });
  }

  private event(method: string): Promise<unknown> {
    return new Promise((resolve) => {
      const stop = this.chrome.on(method, (params, sessionId) => {
        if (sessionId !== this.sessionId) return;
        stop();
        resolve(params);
      });
    });
  }
}

async function waitFor<T>(probe: () => T | null | Promise<T | null>, what: string): Promise<T> {
  const deadline = Date.now() + STEP_TIMEOUT_MS;
  while (Date.now() < deadline) {
    const value = await probe();
    if (value !== null) return value;
    await sleep(50);
  }
  throw new Error(`timed out waiting for ${what}`);
}
