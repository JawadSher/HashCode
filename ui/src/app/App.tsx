import { Conversation } from "../components/Conversation";
import { initialState, type AppState } from "../state";
import { ThemeProvider } from "../themes";
import { AppShell } from "./AppShell";

export type AppProps = {
  /** App state is owned by the wiring layer (TASK-026) or supplied by tests. */
  state?: AppState;
};

export function App({ state = initialState }: AppProps) {
  return (
    <ThemeProvider theme={state.theme} availableThemes={state.availableThemes}>
      {/*
        TASK-020 now supplies the conversation body (which renders the Welcome
        screen when there are no messages). TASK-021/022 pass the composer and
        statusBar slots.
      */}
      <AppShell state={state} conversation={<Conversation state={state} />} />
    </ThemeProvider>
  );
}
