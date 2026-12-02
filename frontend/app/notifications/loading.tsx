import { Skeleton } from "@/components/ui/skeleton";

export default function NotificationsLoading() {
  return (
    <div className="page-shell">
      <div className="flex items-end justify-between gap-4">
        <div className="space-y-2">
          <Skeleton className="h-8 w-44" />
          <Skeleton className="h-4 w-32" />
        </div>
        <Skeleton className="h-9 w-36" />
      </div>
      <div className="mt-8 space-y-3">
        {[1, 2, 3].map((row) => (
          <Skeleton key={row} className="h-28 w-full rounded-lg" />
        ))}
      </div>
    </div>
  );
}
