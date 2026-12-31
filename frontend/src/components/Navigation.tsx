"use client";

import { CalendarDays, LayoutDashboard, MessageCircle, ReceiptText, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useRobot } from "@/lib/robot";

import { Gullu } from "./Gullu";

const TABS = [
  { href: "/home", label: "Home", icon: LayoutDashboard },
  { href: "/spends", label: "Spends", icon: ReceiptText },
  { href: "/plan", label: "Plan", icon: CalendarDays },
  { href: "/me", label: "Me", icon: UserRound },
] as const;

/** A bar along the bottom on phones, and along the top on wider screens. */
export function Navigation() {
  const pathname = usePathname();
  const robot = useRobot();
  const isCurrent = (href: string) =>
    pathname.startsWith(href) || (href === "/home" && pathname.startsWith("/goals"));

  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-10 bg-paper pb-[env(safe-area-inset-bottom)] md:static md:bg-transparent md:pb-0"
    >
      <div className="mx-auto flex max-w-7xl items-center md:gap-6 md:px-8 md:py-4">
        <Link href="/home" className="hidden items-center gap-2 text-2xl font-extrabold md:flex">
          <Gullu className="w-10" />
          GoalGullak
        </Link>
        <ul className="flex flex-1 md:justify-end md:gap-1">
          {TABS.map(({ href, label, icon: Icon }, index) => (
            <li key={href} className={`flex-1 md:order-none md:flex-none ${index < 2 ? "order-1" : "order-3"}`}>
              <Link
                href={href}
                aria-current={isCurrent(href) ? "page" : undefined}
                className="flex min-h-16 flex-col items-center justify-center gap-0.5 text-base text-dusk aria-[current=page]:font-semibold aria-[current=page]:text-jamun md:min-h-11 md:rounded-full md:px-5 md:text-lg md:hover:bg-paper/60 md:aria-[current=page]:bg-paper"
              >
                <Icon size={24} aria-hidden className="md:hidden" />
                {label}
              </Link>
            </li>
          ))}
          <li className="order-2 grid w-20 place-items-center md:order-none md:w-auto">
            <button
              type="button"
              onClick={() => robot.tell()}
              className="-mt-6 grid size-16 place-items-center rounded-full bg-haldi text-jamun ring-6 ring-paper hover:bg-haldi/90 md:mt-0 md:flex md:size-auto md:min-h-11 md:items-center md:gap-2 md:px-5 md:text-lg md:font-semibold md:ring-0"
            >
              <MessageCircle size={26} aria-hidden className="md:size-5" />
              <span className="sr-only md:not-sr-only">Tell Gullu</span>
            </button>
          </li>
        </ul>
      </div>
    </nav>
  );
}
