import { Bell, CheckCheck, CircleAlert, MessageSquareText, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { SlideOver } from "@/components/shell/dialog";
import { SourceBadge } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { useNotifications } from "@/lib/hooks/use-workspace-data";
import { cn } from "@/lib/utils";

const KIND_ICON = {
  approval: ShieldCheck,
  alert: CircleAlert,
  mention: MessageSquareText,
  system: Bell,
} as const;

export function NotificationPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const notificationsQuery = useNotifications();
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [readIds, setReadIds] = useState<Set<string>>(() => new Set());
  const navigate = useNavigate();

  const notifications = useMemo(
    () =>
      notificationsQuery.data.map((notification) => ({
        ...notification,
        unread: notification.unread && !readIds.has(notification.id),
      })),
    [notificationsQuery.data, readIds],
  );
  const unreadCount = notifications.filter((notification) => notification.unread).length;
  const visible = filter === "unread" ? notifications.filter((notification) => notification.unread) : notifications;

  const openNotification = (href: string, id: string) => {
    setReadIds((current) => new Set(current).add(id));
    onClose();
    navigate(href);
  };

  return (
    <SlideOver
      open={open}
      onClose={onClose}
      title="Notifications"
      description="Approvals, alerts and mentions that need a human decision."
      width="max-w-md"
      footer={
        <div className="flex items-center justify-between gap-3">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setReadIds(new Set(notifications.map((notification) => notification.id)))}
            disabled={unreadCount === 0}
          >
            <CheckCheck aria-hidden="true" />
            Mark all read
          </Button>
          <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
            {unreadCount} unread
          </span>
        </div>
      }
    >
      <div className="border-b px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-1">
            {(["all", "unread"] as const).map((value) => (
              <button
                key={value}
                type="button"
                onClick={() => setFilter(value)}
                className={cn(
                  "px-2.5 py-1.5 text-xs font-medium capitalize transition-colors",
                  filter === value
                    ? "bg-foreground text-background"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                {value}
                {value === "unread" ? ` (${unreadCount})` : ""}
              </button>
            ))}
          </div>
          <SourceBadge source={notificationsQuery.source} />
        </div>
      </div>

      {notificationsQuery.error ? (
        <div className="border-b bg-destructive/5 px-4 py-3 text-xs leading-5 text-destructive">
          Live notifications are unavailable. Showing the demo queue. {notificationsQuery.error}
        </div>
      ) : null}

      <div className="divide-y">
        {visible.length === 0 ? (
          <div className="px-4 py-12 text-center">
            <Bell className="mx-auto size-5 text-muted-foreground" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium">You are caught up.</p>
            <p className="mt-1 text-xs text-muted-foreground">No unread notifications in this view.</p>
          </div>
        ) : (
          visible.map((notification) => {
            const Icon = KIND_ICON[notification.kind];
            return (
              <button
                key={notification.id}
                type="button"
                onClick={() => openNotification(notification.href, notification.id)}
                className={cn(
                  "flex w-full items-start gap-3 px-4 py-4 text-left transition-colors hover:bg-muted/45",
                  notification.unread && "bg-primary/[0.035]",
                )}
              >
                <span
                  className={cn(
                    "mt-0.5 flex size-8 shrink-0 items-center justify-center border",
                    notification.kind === "alert"
                      ? "border-destructive/25 bg-destructive/10 text-destructive"
                      : notification.kind === "approval"
                        ? "border-warning/25 bg-warning/10 text-warning-foreground dark:text-warning"
                        : "border-border bg-muted/40 text-muted-foreground",
                  )}
                >
                  <Icon className="size-3.5" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-start justify-between gap-2">
                    <span className="text-sm font-medium leading-5">{notification.title}</span>
                    {notification.unread ? (
                      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary" aria-label="Unread" />
                    ) : null}
                  </span>
                  <span className="mt-1 block text-xs leading-5 text-muted-foreground">{notification.detail}</span>
                  <span className="mt-2 flex items-center gap-2">
                    <StatusIndicator
                      tone={notification.kind === "alert" ? "critical" : notification.kind === "approval" ? "warning" : "neutral"}
                      label={notification.kind}
                    />
                    <span className="font-mono text-[10px] text-muted-foreground">{notification.time}</span>
                  </span>
                </span>
              </button>
            );
          })
        )}
      </div>
    </SlideOver>
  );
}
