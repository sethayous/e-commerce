import type { ChatbotConversation } from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

export const chatbotApi = {
  createConversation: (sessionId: string) =>
    apiFetch<ChatbotConversation>("/chatbot/conversations", {
      method: "POST",
      body: jsonBody({ session_id: sessionId, messages: [] }),
    }),
  getSession: (sessionId: string) =>
    apiFetch<ChatbotConversation>(`/chatbot/sessions/${sessionId}`),
  sendMessage: (sessionId: string, content: string) =>
    apiFetch<ChatbotConversation>(`/chatbot/sessions/${sessionId}/messages`, {
      method: "POST",
      body: jsonBody({ role: "user", content }),
    }),
};
