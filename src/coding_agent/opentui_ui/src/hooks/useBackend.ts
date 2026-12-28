import { useEffect, useRef, useState } from "react";
import type { BackendEvent } from "../protocol";
import {
  initialState,
  recordAppError,
  setConnectionStatus,
  setSessionsLoading,
  type AppState,
} from "../state";

export type BackendTransport = {
  start(): Promise<void>;
  stop(): void;
  shutdown(reason?: string): Promise<void>;
  sendMessage(text: string): Promise<void>;
  sendApprovalResponse(
    approvalId: string,
    choice: "once" | "session" | "reject",
    confirmation?: string,
    reason?: string,
  ): Promise<void>;
  sendCancel(reason?: string): Promise<void>;
  sendCommand(name: string, argument?: string): Promise<void>;
  sendListSessions(): Promise<void>;
  sendNewSession(): Promise<void>;
  sendResumeSession(sessionId: string): Promise<void>;
  sendDeleteSession(sessionId: string): Promise<void>;
  getState(): AppState;
};

export type BackendTransportOptions = {
  onEvent?: (event: BackendEvent) => void;
  onStatusChange?: (status: string) => void;
  onError?: (error: Error) => void;
  onStderr?: (text: string) => void;
};

export type BackendController = {
  state: AppState;
  ready: boolean;
  sessionManagerOpen: boolean;
  openSessionManager(): void;
  closeSessionManager(): void;
  sendMessage(text: string): Promise<void>;
  sendCancel(reason?: string): Promise<void>;
  sendCommand(name: string, argument?: string): Promise<void>;
  sendApprovalResponse(
    id: string,
    choice: "once" | "session" | "reject",
    confirmation?: string,
  ): Promise<void>;
  listSessions(): Promise<void>;
  newSession(): Promise<void>;
  resumeSession(sessionId: string): Promise<void>;
  deleteSession(sessionId: string): Promise<void>;
  shutdown(reason?: string): Promise<void>;
};

export type BackendActions = Pick<
  BackendController,
  | "sendMessage"
  | "sendCancel"
  | "sendCommand"
  | "sendApprovalResponse"
  | "listSessions"
  | "newSession"
  | "resumeSession"
  | "deleteSession"
  | "shutdown"
>;

export function createTransportActions(
  transport: BackendTransport,
): BackendActions {
  return {
    sendMessage: (text) => transport.sendMessage(text),
    sendCancel: (reason) => transport.sendCancel(reason),
    sendCommand: (name, argument) => transport.sendCommand(name, argument),
    sendApprovalResponse: (id, choice, confirmation) =>
      transport.sendApprovalResponse(id, choice, confirmation),
    listSessions: () => transport.sendListSessions(),
    newSession: () => transport.sendNewSession(),
    resumeSession: (sessionId) => transport.sendResumeSession(sessionId),
    deleteSession: (sessionId) => transport.sendDeleteSession(sessionId),
    shutdown: (reason) => transport.shutdown(reason),
  };
}

export function useBackend(
  transportFactory: (options: BackendTransportOptions) => BackendTransport,
): BackendController {
  const transportRef = useRef<BackendTransport | null>(null);
  const startedRef = useRef(false);
  const [state, setState] = useState<AppState>({
    ...initialState,
    connection: "connecting",
  });
  const [ready, setReady] = useState(false);
  const [sessionManagerOpen, setSessionManagerOpen] = useState(false);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;

    const transport = transportFactory({
      onEvent: () => {
        const next = transportRef.current?.getState() ?? initialState;
        setState(next);
        if (next.connection === "connected") setReady(true);
      },
      onStatusChange: (status) => {
        if (status.includes("backend started")) {
          setState((current) => setConnectionStatus(current, "connecting"));
        } else if (status.includes("backend exited")) {
          setReady(false);
          setState((current) => setConnectionStatus(current, "disconnected"));
        }
      },
      onError: (error) => {
        setReady(false);
        setState((current) =>
          recordAppError(current, {
            source: "connection",
            message: error.message,
          }),
        );
      },
      onStderr: (text) => {
        const detail = text.trim();
        if (detail.length > 0) {
          setState((current) =>
            recordAppError(current, {
              source: "backend",
              message: "Backend diagnostic",
              detail,
            }),
          );
        }
      },
    });
    transportRef.current = transport;
    void transport.start().catch((error: unknown) => {
      const normalized = error instanceof Error ? error : new Error(String(error));
      setReady(false);
      setState((current) =>
        recordAppError(current, {
          source: "connection",
          message: normalized.message,
        }),
      );
    });

    return () => {
      transport.stop();
      transportRef.current = null;
      startedRef.current = false;
    };
  }, [transportFactory]);

  const call = async (
    operation: (transport: BackendTransport) => Promise<void>,
  ): Promise<void> => {
    const transport = transportRef.current;
    if (transport === null) throw new Error("backend is not connected");
    await operation(transport);
  };

  return {
    state,
    ready,
    sessionManagerOpen,
    openSessionManager: () => {
      setSessionManagerOpen(true);
      setState((current) => setSessionsLoading(current, true));
      void call((transport) => transport.sendListSessions()).catch(() => undefined);
    },
    closeSessionManager: () => setSessionManagerOpen(false),
    sendMessage: (text) => call((transport) => transport.sendMessage(text)),
    sendCancel: (reason) => call((transport) => transport.sendCancel(reason)),
    sendCommand: (name, argument) => call((transport) => transport.sendCommand(name, argument)),
    sendApprovalResponse: (id, choice, confirmation) =>
      call((transport) =>
        transport.sendApprovalResponse(id, choice, confirmation),
      ),
    listSessions: () =>
      call((transport) => transport.sendListSessions()),
    newSession: () =>
      call((transport) => transport.sendNewSession()),
    resumeSession: (sessionId) =>
      call((transport) => transport.sendResumeSession(sessionId)),
    deleteSession: (sessionId) =>
      call((transport) => transport.sendDeleteSession(sessionId)),
    shutdown: (reason) =>
      call((transport) => transport.shutdown(reason)),
  };
}
