"use client";

import { ChevronDown, CircleUser, KeyRound, LogOut } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { ROUTES } from "@/constants/routes";
import { useLogout } from "@/hooks/useLogout";
import { useSession } from "@/hooks/useSession";
import { cn } from "@/lib/utils";
import { getErrorMessage } from "@/utils/errorMessage";

/** The account e-mail, "Trocar senha" (BR-022) and "Sair". Logging out clears the session, and each page decides what to show then. */
export function AccountMenu() {
  const session = useSession();
  const logout = useLogout();
  const account = session.data;

  // Loading: hold the space so the header does not jump. Error or no session: the page decides what to show.
  if (session.isPending) return <Skeleton className="h-9 w-24" />;
  if (!account) return null;

  function handleLogout() {
    logout.mutate(undefined, {
      onSuccess: () => toast("Você saiu da conta."),
      onError: (error) => toast.error(getErrorMessage(error)),
    });
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger className={cn(buttonVariants({ variant: "ghost" }), "h-11 sm:h-9")}>
        <CircleUser aria-hidden />
        Conta
        <ChevronDown aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Você entrou como</DropdownMenuLabel>
          <p className="px-1.5 pb-1.5 text-sm font-medium wrap-anywhere">{account.email}</p>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem render={<Link href={ROUTES.CHANGE_PASSWORD} />}>
          <KeyRound aria-hidden />
          Trocar senha
        </DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onClick={handleLogout} disabled={logout.isPending}>
          <LogOut aria-hidden />
          Sair
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}