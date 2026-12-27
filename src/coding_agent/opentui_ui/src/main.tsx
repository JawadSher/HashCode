import { createCliRenderer } from "@opentui/core";
import { createRoot, useKeyboard } from "@opentui/react";
import { App } from "./app/App";
import { useBackend } from "./hooks/useBackend";
import { TransportClient } from "./transport";

const transportFactory = (options: ConstructorParameters<typeof TransportClient>[0]) =>
  new TransportClient(options);

function Root() {
  const backend = useBackend(transportFactory);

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

const renderer = await createCliRenderer({ exitOnCtrlC: false });
const root = createRoot(renderer);
root.render(<Root />);

const shutdown = async () => {
  renderer.destroy();
};

process.once("SIGINT", () => void shutdown());
process.once("SIGTERM", () => void shutdown());
