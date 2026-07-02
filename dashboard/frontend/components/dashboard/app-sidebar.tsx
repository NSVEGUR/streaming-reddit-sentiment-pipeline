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
  Palette,
  TrendingUp,
  Search,
  Check,
  Type,
  Tags,
} from "lucide-react";
import { useColorTheme, COLOR_THEMES } from "@/lib/hooks/use-color-theme";
import { useFont, FONTS } from "@/lib/hooks/use-font";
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { label: "Overview", icon: Home, href: "/" },
  { label: "Keywords", icon: Tags, href: "/keywords" },
  { label: "Compare", icon: BarChart2, href: "/compare" },
  { label: "Deep-dive", icon: Search, href: "/keyword/Amazon" },
  { label: "Stream", icon: Radio, href: "/stream" },
  { label: "Ops", icon: Activity, href: "/ops" },
  { label: "Models", icon: Cpu, href: "/models" },
];

export function AppSidebar() {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const { colorTheme, setColorTheme } = useColorTheme();
  const { font, setFont } = useFont();

  const activeTheme = COLOR_THEMES.find((t) => t.id === colorTheme);
  const activeFont = FONTS.find((f) => f.id === font);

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
        {/* Dark/light toggle */}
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

        {/* Color theme dropdown */}
        {mounted && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="sm"
                className="w-full justify-start gap-2 group-data-[collapsible=icon]:justify-center"
              >
                <Palette className="h-4 w-4 shrink-0" />
                <span className="group-data-[collapsible=icon]:hidden flex-1 text-left">
                  {activeTheme?.label ?? "Theme"}
                </span>
                <div className="flex gap-0.5 group-data-[collapsible=icon]:hidden">
                  {activeTheme?.swatches.map((c, i) => (
                    <span
                      key={i}
                      className="h-2.5 w-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: c }}
                    />
                  ))}
                </div>
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent side="top" align="start" className="w-48">
              <DropdownMenuLabel className="text-xs text-muted-foreground">
                Color theme
              </DropdownMenuLabel>
              {COLOR_THEMES.map((t) => (
                <DropdownMenuItem
                  key={t.id}
                  onClick={() => setColorTheme(t.id)}
                  className={cn(
                    "flex items-center gap-2 cursor-pointer",
                    colorTheme === t.id && "bg-accent"
                  )}
                >
                  <div className="flex gap-0.5 shrink-0">
                    {t.swatches.map((c, i) => (
                      <span
                        key={i}
                        className="h-3 w-3 rounded-full"
                        style={{ backgroundColor: c }}
                      />
                    ))}
                  </div>
                  <span className="flex-1">{t.label}</span>
                  {colorTheme === t.id && (
                    <Check className="h-3 w-3 shrink-0" />
                  )}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        )}

        {/* Font dropdown */}
        {mounted && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="sm"
                className="w-full justify-start gap-2 group-data-[collapsible=icon]:justify-center"
              >
                <Type className="h-4 w-4 shrink-0" />
                <span className="group-data-[collapsible=icon]:hidden">
                  {activeFont?.label ?? "Font"}
                </span>
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent side="top" align="start" className="w-44">
              <DropdownMenuLabel className="text-xs text-muted-foreground">
                Font
              </DropdownMenuLabel>
              {FONTS.map((f) => (
                <DropdownMenuItem
                  key={f.id}
                  onClick={() => setFont(f.id)}
                  className={cn(
                    "flex items-center gap-2 cursor-pointer",
                    font === f.id && "bg-accent"
                  )}
                >
                  <span className="flex-1">{f.label}</span>
                  <span className="text-xs text-muted-foreground">
                    {f.description}
                  </span>
                  {font === f.id && <Check className="h-3 w-3 shrink-0" />}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </SidebarFooter>
    </Sidebar>
  );
}
