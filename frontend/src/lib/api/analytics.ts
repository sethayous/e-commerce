import type {
  BehaviorEventCreateRequest,
  EventType,
} from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

const SESSION_KEY = "behavior_session_id";

export type ClientEventType = Exclude<EventType, "purchase">;

function getSessionId(): string | undefined {
  if (typeof window === "undefined") return undefined;
  let id = sessionStorage.getItem(SESSION_KEY);
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem(SESSION_KEY, id);
  }
  return id;
}

export const analyticsApi = {
  track: async (
    eventType: ClientEventType,
    productId?: string,
    eventData?: Record<string, unknown>,
    authenticated = false,
  ): Promise<void> => {
    const payload: BehaviorEventCreateRequest = {
      session_id: getSessionId() ?? null,
      product_id: productId ?? null,
      event_type: eventType,
      event_data: eventData ?? null,
    };
    await apiFetch<void>(
      authenticated ? "/analytics/events/me" : "/analytics/events",
      { method: "POST", body: jsonBody(payload) },
    );
  },
};
