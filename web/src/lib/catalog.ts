import { api, type EventItem, type TicketType } from "./api";

/** 訂單只帶 id；畫面要顯示活動名稱與票種名稱時，一次把用到的活動資料抓回來。 */
export type Catalog = {
  events: Record<number, EventItem>;
  ticketTypes: Record<number, TicketType>;
};

export async function loadCatalog(eventIds: number[]): Promise<Catalog> {
  const unique = [...new Set(eventIds)];
  const results = await Promise.all(
    unique.map(async (id) => {
      const [ev, tts] = await Promise.all([
        api<EventItem>(`/api/v1/events/${id}`, { auth: false }).catch(() => null),
        api<TicketType[]>(`/api/v1/events/${id}/ticket-types`, { auth: false }).catch(() => []),
      ]);
      return { ev, tts };
    }),
  );
  const catalog: Catalog = { events: {}, ticketTypes: {} };
  for (const { ev, tts } of results) {
    if (ev) catalog.events[ev.id] = ev;
    for (const tt of tts) catalog.ticketTypes[tt.id] = tt;
  }
  return catalog;
}
