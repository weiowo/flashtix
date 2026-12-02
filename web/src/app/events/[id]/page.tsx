import { Suspense } from "react";
import { EventView } from "@/components/event/event-view";
import { Card, Spinner } from "@/components/ui";

export default function EventPage({ params }: PageProps<"/events/[id]">) {
  return (
    <Suspense
      fallback={
        <Card className="flex items-center gap-3 text-muted">
          <Spinner /> 載入活動中⋯
        </Card>
      }
    >
      <EventView params={params} />
    </Suspense>
  );
}
