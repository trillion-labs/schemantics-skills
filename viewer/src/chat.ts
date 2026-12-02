// Chat box state machine: idle → working → idle | error; a 409 makes it busy.
export type ChatStatus = "idle" | "working" | "error" | "busy";
export type ChatState = { status: ChatStatus; message: string; progress: string[] };
export type ChatEvent =
  | { type: "send" }
  | { type: "progress"; text: string }
  | { type: "done"; text?: string }
  | { type: "error"; message: string }
  | { type: "conflict"; message: string };

export const initialChat: ChatState = { status: "idle", message: "", progress: [] };

export function chatReduce(s: ChatState, e: ChatEvent): ChatState {
  switch (e.type) {
    case "send":
      return s.status === "working" ? s : { status: "working", message: "", progress: [] };
    case "progress":
      return s.status === "working" ? { ...s, progress: [...s.progress, e.text].slice(-4) } : s;
    case "done":
      return { status: "idle", message: e.text || "", progress: [] };
    case "error":
      return { status: "error", message: e.message, progress: [] };
    case "conflict":
      return { status: "busy", message: e.message, progress: [] };
  }
}
