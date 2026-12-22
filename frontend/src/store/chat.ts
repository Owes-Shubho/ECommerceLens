import { create } from "zustand";
import { newConversationId, type AskResponse, type InsightReport } from "@/ai/lens";

export type ChatTurn =
  | { id: string; role: "user"; text: string }
  | { id: string; role: "assistant"; reply: AskResponse }
  | { id: string; role: "report"; report: InsightReport }
  | { id: string; role: "error"; text: string; offline?: boolean };

interface ChatState {
  conversationId: string;
  turns: ChatTurn[];
  pending: string | null; // what is running, e.g. "question" or "Anomaly report"
  push: (t: ChatTurn) => void;
  setPending: (p: string | null) => void;
  reset: () => void;
}

/** The assistant conversation, kept while you move between pages. The server remembers the last 5 turns. */
export const useChat = create<ChatState>((set) => ({
  conversationId: newConversationId(),
  turns: [],
  pending: null,
  push: (t) => set((s) => ({ turns: [...s.turns, t] })),
  setPending: (pending) => set({ pending }),
  reset: () => set({ turns: [], pending: null, conversationId: newConversationId() }),
}));
