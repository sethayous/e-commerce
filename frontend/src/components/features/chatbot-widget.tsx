"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { Bot, MessageCircle, Send, X } from "lucide-react";
import toast from "react-hot-toast";
import { ApiError, api } from "@/src/lib/api-client";

type ChatMessage = { role: string; content: string };

const SESSION_KEY = "phsarkhmer_chat_session";
const GUEST_TOKEN_KEY = "phsarkhmer_chat_guest_token";

function getStoredGuestToken(): string | undefined {
  if (typeof window === "undefined") return undefined;
  return window.localStorage.getItem(GUEST_TOKEN_KEY) || undefined;
}

function storeGuestToken(token: string | null | undefined): void {
  if (typeof window === "undefined" || !token) return;
  window.localStorage.setItem(GUEST_TOKEN_KEY, token);
}

function rotateSession(): string {
  const nextSession = crypto.randomUUID();
  localStorage.setItem(SESSION_KEY, nextSession);
  localStorage.removeItem(GUEST_TOKEN_KEY);
  return nextSession;
}

function isSessionConflict(error: unknown): boolean {
  return error instanceof ApiError && error.statusCode === 409;
}

function isSessionAccessError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.statusCode === 403 ||
      error.statusCode === 404 ||
      error.statusCode === 409)
  );
}

function normalizeMessages(messages: Array<Record<string, unknown>>): ChatMessage[] {
  return messages
    .map((message) => ({
      role: typeof message.role === "string" ? message.role : "assistant",
      content: typeof message.content === "string" ? message.content : "",
    }))
    .filter((message) => message.content.length > 0);
}

export function ChatbotWidget() {
  const [open, setOpen] = useState(false);
  const [sessionId, setSessionId] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  useEffect(() => {
    const stored = localStorage.getItem(SESSION_KEY);
    const nextSession = stored || crypto.randomUUID();
    localStorage.setItem(SESSION_KEY, nextSession);
    if (!stored) localStorage.removeItem(GUEST_TOKEN_KEY);
    setSessionId(nextSession);
  }, []);

  useEffect(() => {
    if (!open || !sessionId) return;
    let active = true;
    async function loadConversation(): Promise<void> {
      const guestToken = getStoredGuestToken();
      try {
        const conversation = await api.chatbot.getSession(
          sessionId,
          guestToken,
        );
        if (!active) return;
        const serverMessages = normalizeMessages(conversation.messages);
        if (serverMessages.length > 0) setMessages(serverMessages);
      } catch {
        try {
          const conversation = await api.chatbot.createConversation(
            sessionId,
            guestToken,
          );
          if (!active) return;
          storeGuestToken(conversation.guest_token);
          const serverMessages = normalizeMessages(conversation.messages);
          if (serverMessages.length > 0) setMessages(serverMessages);
        } catch (error) {
          if (!active) return;
          if (isSessionConflict(error)) {
            // Guest and signed-in conversations cannot change ownership;
            // start a clean session owned by the current actor instead.
            setMessages([]);
            setSessionId(rotateSession());
          }
          // Otherwise the local conversation remains usable if persistence
          // is temporarily unavailable.
        }
      }
    }
    void loadConversation();
    return () => {
      active = false;
    };
  }, [open, sessionId]);

  const visibleMessages = useMemo(() => messages.slice(-30), [messages]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = input.trim();
    if (!content || !sessionId || sending) return;

    setInput("");
    setMessages((current) => [...current, { role: "user", content }]);
    setSending(true);
    try {
      const conversation = await api.chatbot.sendMessage(
        sessionId,
        content,
        getStoredGuestToken(),
      );
      const serverMessages = normalizeMessages(conversation.messages);
      if (serverMessages.length > 0) setMessages(serverMessages);
    } catch (error) {
      if (isSessionAccessError(error)) {
        const freshSession = rotateSession();
        try {
          const created = await api.chatbot.createConversation(freshSession);
          storeGuestToken(created.guest_token);
          const conversation = await api.chatbot.sendMessage(
            freshSession,
            content,
            created.guest_token ?? getStoredGuestToken(),
          );
          setSessionId(freshSession);
          const serverMessages = normalizeMessages(conversation.messages);
          setMessages(
            serverMessages.length > 0
              ? serverMessages
              : [{ role: "user", content }],
          );
          return;
        } catch (retryError) {
          toast.error(
            retryError instanceof Error
              ? retryError.message
              : "Chat is unavailable",
          );
          return;
        }
      }
      toast.error(error instanceof Error ? error.message : "Chat is unavailable");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="fixed bottom-5 right-5 z-50">
      {open && (
        <section className="mb-3 flex h-[32rem] w-[min(24rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-2xl dark:border-gray-700 dark:bg-gray-900">
          <header className="flex items-center justify-between bg-orange-500 px-4 py-3 text-white">
            <div className="flex items-center gap-2">
              <Bot className="h-5 w-5" />
              <div>
                <p className="text-sm font-semibold">Shopping Support</p>
                <p className="text-[11px] text-orange-100">Persistent conversation history</p>
              </div>
            </div>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close chat"><X className="h-5 w-5" /></button>
          </header>
          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {visibleMessages.length === 0 && (
              <div className="rounded-xl bg-gray-50 p-4 text-sm text-gray-500 dark:bg-gray-800 dark:text-gray-400">
                Send a shopping or order question. Messages are saved by the
                backend; automated assistant replies are not enabled yet.
              </div>
            )}
            {visibleMessages.map((message, index) => (
              <div key={`${message.role}-${index}`} className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}>
                <p className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${message.role === "user" ? "bg-orange-500 text-white" : "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-100"}`}>
                  {message.content}
                </p>
              </div>
            ))}
            {sending && <p className="text-xs text-gray-400">Saving message…</p>}
          </div>
          <form onSubmit={submit} className="flex gap-2 border-t border-gray-100 p-3 dark:border-gray-800">
            <input value={input} onChange={(event) => setInput(event.target.value)} maxLength={4000} placeholder="Send a product or order question…" className="min-w-0 flex-1 rounded-xl border border-gray-200 px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-800" />
            <button disabled={sending || !input.trim()} className="rounded-xl bg-orange-500 p-2.5 text-white disabled:opacity-50" aria-label="Send message"><Send className="h-4 w-4" /></button>
          </form>
        </section>
      )}
      <button type="button" onClick={() => setOpen((value) => !value)} className="ml-auto flex h-14 w-14 items-center justify-center rounded-full bg-orange-500 text-white shadow-lg hover:bg-orange-600" aria-label="Open shopping support">
        {open ? <X className="h-6 w-6" /> : <MessageCircle className="h-6 w-6" />}
      </button>
    </div>
  );
}
