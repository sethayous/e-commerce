"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { Bot, MessageCircle, Send, X } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";

type ChatMessage = { role: string; content: string };

const SESSION_KEY = "phsarkhmer_chat_session";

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
    setSessionId(nextSession);
  }, []);

  useEffect(() => {
    if (!open || !sessionId) return;
    api.chatbot
      .getSession(sessionId)
      .then((conversation) => {
        const serverMessages = normalizeMessages(conversation.messages);
        if (serverMessages.length > 0) setMessages(serverMessages);
      })
      .catch(async () => {
        try {
          await api.chatbot.createConversation(sessionId);
        } catch {
          // The local conversation remains usable if persistence is unavailable.
        }
      });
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
      const conversation = await api.chatbot.sendMessage(sessionId, content);
      const serverMessages = normalizeMessages(conversation.messages);
      if (serverMessages.length > 0) setMessages(serverMessages);
    } catch (error) {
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
            <input value={input} onChange={(event) => setInput(event.target.value)} maxLength={10000} placeholder="Send a product or order question…" className="min-w-0 flex-1 rounded-xl border border-gray-200 px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-800" />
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
