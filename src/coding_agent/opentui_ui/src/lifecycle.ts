/**
 * Frontend application shutdown lifecycle.
 *
 * The shutdown controller is idempotent so duplicate `/exit` signals or
 * signal handlers share one shutdown sequence. The backend shutdown completes
 * before the renderer is torn down, keeping the terminal attached while the
 * child acknowledges and exits. Stage failures are reported without skipping
 * later cleanup stages.
 */

export type ShutdownLifecycleStages = {
  shutdownBackend: (reason?: string) => Promise<void> | void;
  destroyRenderer: () => Promise<void> | void;
  onError?: (error: unknown) => void;
};

export function createShutdownLifecycle(
  stages: ShutdownLifecycleStages,
): (reason?: string) => Promise<void> {
  let activeShutdown: Promise<void> | null = null;

  return (reason?: string): Promise<void> => {
    if (activeShutdown !== null) return activeShutdown;

    activeShutdown = (async () => {
      try {
        await stages.shutdownBackend(reason);
      } catch (error) {
        stages.onError?.(error);
      }
      try {
        await stages.destroyRenderer();
      } catch (error) {
        stages.onError?.(error);
      }
    })();

    return activeShutdown;
  };
}
