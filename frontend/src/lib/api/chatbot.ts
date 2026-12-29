import type { ChatbotConversation } from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

function guestHeaders(guestToken?: string): HeadersInit | undefined {
  return guestToken ? { "X-Chatbot-Token": guestToken } : undefined;
}

export const chatbotApi = {
  createConversation: (sessionId: string, guestToken?: string) =>
    apiFetch<ChatbotConversation>("/chatbot/conversations", {
      method: "POST",
      headers: guestHeaders(guestToken),
      body: jsonBody({ session_id: sessionId, messages: [] }),
    }),
  getSession: (sessionId: string, guestToken?: string) =>
    apiFetch<ChatbotConversation>(`/chatbot/sessions/${sessionId}`, {
      headers: guestHeaders(guestToken),
    }),
  sendMessage: (sessionId: string, content: string, guestToken?: string) =>
    apiFetch<ChatbotConversation>(`/chatbot/sessions/${sessionId}/messages`, {
      method: "POST",
      headers: guestHeaders(guestToken),
      body: jsonBody({ role: "user", content }),
    }),
};
