"use client";

import { ChevronDown, Menu, Ticket } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { AccountSettingsDialog } from "@/components/auth/account-settings-dialog";
import { NotificationBell } from "@/components/notifications/notification-bell";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatRole, getInitials } from "@/lib/format";
import { cn } from "@/lib/utils";

const publicNavigation = [{ href: "/events", label: "Browse events" }];
const authedNavigation = [
  { href: "/bookings", label: "My bookings" },
  { href: "/notifications", label: "Notifications" },
];

function Brand({ onClick }: { onClick?: () => void }) {
  return (
    <Link
      href="/events"
      onClick={onClick}
      className="inline-flex items-center gap-2 rounded-sm text-sm font-semibold tracking-tight"
    >
      <span className="grid h-6 w-6 place-items-center rounded-sm bg-foreground text-background">
        <Ticket className="h-3.5 w-3.5" />
      </span>
      EventDesk
    </Link>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const [settingsOpen, setSettingsOpen] = useState(false);

  if (!user) {
    return null;
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" className="h-9 gap-2 px-2">
            <span className="grid h-7 w-7 place-items-center rounded-full border border-border text-[11px] font-medium">
              {getInitials(user.full_name)}
            </span>
            <span className="hidden max-w-32 truncate text-sm sm:block">
              {user.full_name}
            </span>
            <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-60">
          <DropdownMenuLabel className="font-normal">
            <span className="block truncate text-sm font-medium">
              {user.full_name}
            </span>
            <span className="mt-0.5 block truncate text-xs text-muted-foreground">
              {user.email}
            </span>
            <span className="mt-2 block text-xs text-muted-foreground">
              {formatRole(user.role)}
            </span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem asChild>
            <Link href="/bookings">My bookings</Link>
          </DropdownMenuItem>
          <DropdownMenuItem asChild>
            <Link href="/notifications">Notifications</Link>
          </DropdownMenuItem>
          {user.role === "organizer" || user.role === "admin" ? (
            <DropdownMenuItem asChild>
              <Link href="/dashboard">Dashboard</Link>
            </DropdownMenuItem>
          ) : null}
          {user.role === "admin" ? (
            <DropdownMenuItem asChild>
              <Link href="/admin">Admin</Link>
            </DropdownMenuItem>
          ) : null}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setSettingsOpen(true)}>
            Account settings
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => void logout()}>
            Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <AccountSettingsDialog
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
      />
    </>
  );
}

function AuthActions({ onNavigate }: { onNavigate?: () => void }) {
  const { user, status } = useAuth();

  if (status === "loading") {
    return <div className="h-9 w-24 animate-pulse rounded-md bg-muted" />;
  }

  if (user) {
    return <UserMenu />;
  }

  return (
    <div className="flex items-center gap-2">
      <Button variant="ghost" size="sm" asChild>
        <Link href="/login" onClick={onNavigate}>
          Sign in
        </Link>
      </Button>
      <Button size="sm" asChild>
        <Link href="/register" onClick={onNavigate}>
          Create account
        </Link>
      </Button>
    </div>
  );
}

function MobileAuthFooter({ onClose }: { onClose: () => void }) {
  const { user, status, logout } = useAuth();

  if (status === "loading") {
    return <div className="h-12 w-full animate-pulse rounded-md bg-muted" />;
  }

  if (user) {
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-border text-xs font-medium">
            {getInitials(user.full_name)}
          </span>
          <div className="min-w-0">
            <p className="truncate text-sm font-medium">{user.full_name}</p>
            <p className="truncate text-xs text-muted-foreground">
              {user.email}
            </p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              {formatRole(user.role)}
            </p>
          </div>
        </div>
        <Button
          type="button"
          variant="secondary"
          className="w-full"
          onClick={() => {
            onClose();
            void logout();
          }}
        >
          Sign out
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <Button variant="secondary" className="w-full" asChild>
        <Link href="/login" onClick={onClose}>
          Sign in
        </Link>
      </Button>
      <Button className="w-full" asChild>
        <Link href="/register" onClick={onClose}>
          Create account
        </Link>
      </Button>
    </div>
  );
}

export function SiteHeader() {
  const pathname = usePathname();
  const { user } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  const navItems = (() => {
    if (!user) return publicNavigation;
    const items = [...publicNavigation, ...authedNavigation];
    if (user.role === "organizer" || user.role === "admin") {
      items.push({ href: "/dashboard", label: "Dashboard" });
    }
    if (user.role === "admin") {
      items.push({ href: "/admin", label: "Admin" });
    }
    return items;
  })();

  return (
    <header className="border-b">
      <div className="container flex h-16 max-w-[1120px] items-center justify-between gap-4">
        <div className="flex items-center gap-8">
          <Brand />
          <nav
            className="hidden items-center gap-6 md:flex"
            aria-label="Main navigation"
          >
            {navItems.map((item) => {
              const isCurrent = pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={isCurrent ? "page" : undefined}
                  className={cn(
                    "text-sm text-muted-foreground transition-colors hover:text-foreground",
                    isCurrent && "font-medium text-foreground",
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-1 sm:gap-2">
          <NotificationBell />
          <ThemeToggle />
          <div className="hidden md:block">
            <AuthActions />
          </div>

          <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
            <SheetTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                className="md:hidden"
                aria-label="Open navigation"
              >
                <Menu className="h-5 w-5" />
              </Button>
            </SheetTrigger>
            <SheetContent side="right" className="w-[300px]">
              <SheetHeader>
                <SheetTitle className="text-left">
                  <Brand onClick={() => setMobileOpen(false)} />
                </SheetTitle>
              </SheetHeader>
              <nav
                className="mt-8 flex flex-col gap-1"
                aria-label="Mobile navigation"
              >
                {navItems.map((item) => {
                  const isCurrent = pathname.startsWith(item.href);
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      aria-current={isCurrent ? "page" : undefined}
                      className={cn(
                        "rounded-md px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                        isCurrent && "bg-muted font-medium text-foreground",
                      )}
                    >
                      {item.label}
                    </Link>
                  );
                })}
              </nav>
              <div className="mt-8 border-t pt-6">
                <MobileAuthFooter onClose={() => setMobileOpen(false)} />
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </div>
    </header>
  );
}
