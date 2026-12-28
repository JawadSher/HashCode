import { describe, expect, it, vi } from "vitest";
import { createShutdownLifecycle } from "./lifecycle";

describe("createShutdownLifecycle", () => {
  it("shuts down the backend before destroying the renderer", async () => {
    const order: string[] = [];
    let finishBackend: (() => void) | undefined;
    const backend = new Promise<void>((resolve) => {
      finishBackend = resolve;
    });
    const lifecycle = createShutdownLifecycle({
      shutdownBackend: vi.fn(async () => {
        order.push("backend:start");
        await backend;
        order.push("backend:done");
      }),
      destroyRenderer: vi.fn(async () => {
        order.push("renderer");
      }),
    });

    const shutdown = lifecycle("exit command");
    await Promise.resolve();
    expect(order).toEqual(["backend:start"]);

    finishBackend?.();
    await shutdown;
    expect(order).toEqual(["backend:start", "backend:done", "renderer"]);
  });

  it("runs repeated exit signals only once and returns the same promise", async () => {
    const shutdownBackend = vi.fn(async () => undefined);
    const destroyRenderer = vi.fn(async () => undefined);
    const lifecycle = createShutdownLifecycle({
      shutdownBackend,
      destroyRenderer,
    });

    const first = lifecycle("exit command");
    const second = lifecycle("exit command");
    const third = lifecycle("signal");

    expect(second).toBe(first);
    expect(third).toBe(first);
    await first;
    expect(shutdownBackend).toHaveBeenCalledTimes(1);
    expect(shutdownBackend).toHaveBeenCalledWith("exit command");
    expect(destroyRenderer).toHaveBeenCalledTimes(1);
  });

  it("still tears down the renderer when backend shutdown fails", async () => {
    const onError = vi.fn();
    const destroyRenderer = vi.fn(async () => undefined);
    const lifecycle = createShutdownLifecycle({
      shutdownBackend: vi.fn(async () => {
        throw new Error("shutdown failed");
      }),
      destroyRenderer,
      onError,
    });

    await lifecycle("exit command");

    expect(onError).toHaveBeenCalledTimes(1);
    expect(destroyRenderer).toHaveBeenCalledTimes(1);
  });
});
