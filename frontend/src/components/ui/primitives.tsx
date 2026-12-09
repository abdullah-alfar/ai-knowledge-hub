// Dashboard adapters keep the generated Shadcn components consistent with the theme.
import * as React from "react";
import { cn } from "@/lib/utils";
import { Button as ShadcnButton } from "./button";
import { Card as ShadcnCard } from "./card";
import { Badge as ShadcnBadge } from "./badge";
import { Skeleton as ShadcnSkeleton } from "./skeleton";
import { Table as ShadcnTable } from "./table";
import * as ShadcnTabs from "./tabs";
import * as ShadcnDialog from "./dialog";
import * as ShadcnSheet from "./sheet";
export { cn } from "@/lib/utils";
export function Button({
  className,
  variant = "default",
  ...props
}: React.ComponentProps<typeof ShadcnButton>) {
  return (
    <ShadcnButton
      variant={variant}
      className={cn("button", `button-${variant}`, className)}
      {...props}
    />
  );
}
export function Card({
  className,
  ...props
}: React.ComponentProps<typeof ShadcnCard>) {
  return <ShadcnCard className={cn("card", className)} {...props} />;
}
export function Badge({
  className,
  ...props
}: React.ComponentProps<typeof ShadcnBadge>) {
  return <ShadcnBadge className={cn("badge", className)} {...props} />;
}
export function Skeleton({ className }: { className?: string }) {
  return (
    <ShadcnSkeleton
      aria-label="Loading"
      className={cn("skeleton", className)}
    />
  );
}
export const Dialog = ShadcnDialog.Dialog;
export const DialogTrigger = ShadcnDialog.DialogTrigger;
export const DialogClose = ShadcnDialog.DialogClose;
export function DialogContent({
  title,
  description,
  children,
  sheet = false,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  sheet?: boolean;
}) {
  if (sheet)
    return (
      <ShadcnSheet.SheetContent className="sheet dashboard-sheet">
        <ShadcnSheet.SheetTitle className="dialog-title">
          {title}
        </ShadcnSheet.SheetTitle>
        <ShadcnSheet.SheetDescription>
          {description || "Inspect the details below."}
        </ShadcnSheet.SheetDescription>
        {children}
      </ShadcnSheet.SheetContent>
    );
  return (
    <ShadcnDialog.DialogContent className="dialog">
      <ShadcnDialog.DialogTitle className="dialog-title">
        {title}
      </ShadcnDialog.DialogTitle>
      <ShadcnDialog.DialogDescription>
        {description || "Inspect the details below."}
      </ShadcnDialog.DialogDescription>
      {children}
    </ShadcnDialog.DialogContent>
  );
}
export const Tabs = ShadcnTabs.Tabs;
export function TabsList({
  className,
  ...props
}: React.ComponentProps<typeof ShadcnTabs.TabsList>) {
  return (
    <ShadcnTabs.TabsList className={cn("tabs-list", className)} {...props} />
  );
}
export function TabsTrigger({
  className,
  ...props
}: React.ComponentProps<typeof ShadcnTabs.TabsTrigger>) {
  return (
    <ShadcnTabs.TabsTrigger
      className={cn("tabs-trigger", className)}
      {...props}
    />
  );
}
export function TabsContent({
  className,
  ...props
}: React.ComponentProps<typeof ShadcnTabs.TabsContent>) {
  return (
    <ShadcnTabs.TabsContent
      className={cn("tabs-content", className)}
      {...props}
    />
  );
}
export function Table(props: React.ComponentProps<typeof ShadcnTable>) {
  return <ShadcnTable {...props} />;
}
