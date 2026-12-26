import type { BackendEvent } from './protocol';

export type Message = { id: string; role: 'user' | 'assistant' | 'tool' | 'error'; text: string; streaming?: boolean };
export type AppState = {
  messages: Message[];
  status: string;
  detail: string;
  sessionId: string;
  cwd: string;
  model: string;
  provider: string;
  mode: string;
  lastSequence: number;
};

export const initialState: AppState = {
  messages: [], status: 'idle', detail: 'Ready', sessionId: '', cwd: '', model: '', provider: '', mode: 'build', lastSequence: -1,
};

export function applyEvent(state: AppState, sequence: number, event: BackendEvent): AppState {
  if (!Number.isSafeInteger(sequence) || sequence <= state.lastSequence) return state;
  const next = { ...state, lastSequence: sequence };
  const appendOnce = (message: Message) => {
    const index = next.messages.findIndex((item) => item.id === message.id);
    if (index < 0) next.messages = [...next.messages, message];
    else next.messages = next.messages.map((item, i) => i === index ? { ...item, ...message } : item);
  };
  switch (event.type) {
    case 'hello': return { ...next, sessionId: event.sessionId, cwd: event.cwd, model: event.model, provider: event.provider, mode: event.mode };
    case 'user_message': appendOnce({ id: event.id, role: 'user', text: event.text }); break;
    case 'assistant_start': appendOnce({ id: event.id, role: 'assistant', text: '', streaming: true }); break;
    case 'assistant_delta': {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({ id: event.id, role: 'assistant', text: (current?.text ?? '') + event.text, streaming: true });
      break;
    }
    case 'assistant_end': next.messages = next.messages.map((item) => item.id === event.id ? { ...item, streaming: false } : item); break;
    case 'tool_start': appendOnce({ id: event.id, role: 'tool', text: event.name + ': ' + event.summary }); break;
    case 'tool_update': {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({ id: event.id, role: 'tool', text: current?.text ? current.text.split('
')[0] + '
' + event.summary : event.summary });
      break;
    }
    case 'tool_end': {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({ id: event.id, role: event.success ? 'tool' : 'error', text: current?.text ? current.text.split('
')[0] + '
' + event.summary : event.summary });
      break;
    }
    case 'status': next.status = event.status; next.detail = event.detail ?? event.status; break;
    case 'error': appendOnce({ id: 'error:' + sequence, role: 'error', text: event.message }); next.status = 'error'; next.detail = event.message; break;
    case 'cancelled': next.status = 'cancelled'; next.detail = 'Cancelled'; break;
    case 'approval_required': next.status = 'approval'; next.detail = event.prompt; break;
    case 'session_updated': next.sessionId = event.sessionId; break;
    case 'session_list': {
      // Handle session list
      break;
    }
    case 'session_deleted': {
      // Handle session deletion
      break;
    }
    case 'theme_updated': {
      // Handle theme update
      break;
    }
    case 'command_result': {
      // Handle command result
      break;
    }
    case 'final_report': {
      // Handle final report
      break;
    }
    case 'shutdown_ack': {
      // Handle shutdown acknowledgment
      break;
    }
  }
  return next;
}
