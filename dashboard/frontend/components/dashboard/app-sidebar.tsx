"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { useEffect, useState } from "react";
import {
  Home,
  BarChart2,
  Radio,
  Activity,
  Cpu,
  Sun,
  Moon,
  TrendingUp,
  Search,
} from "lucide-react";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarTrigger,
} from "@/components/ui/sidebar";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { label: "Overview", icon: Home, href: "/" },
  { label: "Compare", icon: BarChart2, href: "/compare" },
  { label: "Deep-dive", icon: Search, href: "/keyword/Android" },
  { label: "Stream", icon: Radio, href: "/stream" },
  { label: "Ops", icon: Activity, href: "/ops" },
  { label: "Models", icon: Cpu, href: "/models" },
];

export function AppSidebar() {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="border-b">
        {/* Expanded - icon + label + trigger */}
        <div className="flex items-center gap-2 px-1 py-1 group-data-[collapsible=icon]:hidden">
          <TrendingUp className="h-5 w-5 text-primary shrink-0" />
          <span className="font-semibold text-sm truncate">Sentiment</span>
          <SidebarTrigger className="ml-auto" />
        </div>
        {/* Collapsed - trigger only, centered */}
        <div className="hidden group-data-[collapsible=icon]:flex justify-center py-1">
          <SidebarTrigger />
        </div>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              {NAV_ITEMS.map(({ label, icon: Icon, href }) => {
                const active =
                  href === "/"
                    ? pathname === "/"
                    : href.startsWith("/keyword/")
                      ? pathname.startsWith("/keyword/")
                      : pathname.startsWith(href);
                return (
                  <SidebarMenuItem key={href}>
                    <SidebarMenuButton
                      asChild
                      isActive={active}
                      tooltip={label}
                    >
                      <Link href={href}>
                        <Icon className="h-4 w-4" />
                        <span>{label}</span>
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                );
              })}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="border-t">
        <Button
          variant="ghost"
          size="sm"
          className="w-full justify-start gap-2 group-data-[collapsible=icon]:justify-center"
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          suppressHydrationWarning
        >
          {mounted && theme === "dark" ? (
            <Sun className="h-4 w-4 shrink-0" />
          ) : (
            <Moon className="h-4 w-4 shrink-0" />
          )}
          <span
            className="group-data-[collapsible=icon]:hidden"
            suppressHydrationWarning
          >
            {mounted
              ? theme === "dark"
                ? "Light mode"
                : "Dark mode"
              : "Toggle theme"}
          </span>
        </Button>
      </SidebarFooter>
    </Sidebar>
  );
}
