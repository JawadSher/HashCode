import { useEffect } from "react";
import { createCliRenderer } from "@opentui/core";
import { createRoot, useKeyboard } from "@opentui/react";
import { App } from "./app/App";
import { useBackend, type BackendController } from "./hooks/useBackend";
import { createShutdownLifecycle } from "./lifecycle";
import { TransportClient } from "./transport";

const transportFactory = (options: ConstructorParameters<typeof TransportClient>[0]) =>
  new TransportClient(options);

const renderer = await createCliRenderer({ exitOnCtrlC: false });
const root = createRoot(renderer);
let activeBackend: BackendController | null = null;

const shutdown = createShutdownLifecycle({
  shutdownBackend: (reason) =>
    activeBackend?.shutdown(reason) ?? Promise.resolve(),
  destroyRenderer: async () => {
    try {
      root.unmount();
    } finally {
      renderer.destroy();
    }
    await renderer.closed;
  },
  onError: (error) => {
    const message = error instanceof Error ? error.message : String(error);
    process.stderr.write(`HashCode shutdown warning: ${message}\n`);
  },
});

function Root() {
  const backend = useBackend(transportFactory);

  useEffect(() => {
    activeBackend = backend;
    return () => {
      if (activeBackend === backend) activeBackend = null;
    };
  }, [backend]);

  useEffect(() => {
    if (backend.state.exitRequested) {
      void shutdown("exit command");
    }
  }, [backend.state.exitRequested]);

  useKeyboard((event) => {
    if (event.name === "c" && event.ctrl) {
      event.preventDefault();
      void backend.sendCancel("Ctrl+C").catch(() => undefined);
    }
  });

  return (
    <App
      state={backend.state}
      onSubmit={(text) => void backend.sendMessage(text).catch(() => undefined)}
      onCancel={() => void backend.sendCancel("composer cancel").catch(() => undefined)}
      onCommand={(name, argument) =>
        void backend.sendCommand(name, argument).catch(() => undefined)
      }
      onApprovalResponse={(id, choice, confirmation) =>
        void backend
          .sendApprovalResponse(id, choice, confirmation)
          .catch(() => undefined)
      }
      onListSessions={() => void backend.listSessions().catch(() => undefined)}
      onNewSession={() => void backend.newSession().catch(() => undefined)}
      onResumeSession={(id) =>
        void backend.resumeSession(id).catch(() => undefined)
      }
      onDeleteSession={(id) =>
        void backend.deleteSession(id).catch(() => undefined)
      }
      sessionManagerOpen={backend.sessionManagerOpen}
      onSessionManagerClose={backend.closeSessionManager}
      onOpenSessionManager={backend.openSessionManager}
      composerDisabled={!backend.ready}
    />
  );
}

root.render(<Root />);

process.once("SIGINT", () => void shutdown("SIGINT"));
process.once("SIGTERM", () => void shutdown("SIGTERM"));
