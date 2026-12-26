import { useTranslation } from "react-i18next";
import { LogOut, User } from "lucide-react";

import { Button } from "./ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";

interface AccountMenuProps {
  username: string;
  onLogout: () => void | Promise<void>;
}

export function AccountMenu({ username, onLogout }: AccountMenuProps) {
  const { t } = useTranslation();

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="size-9 gap-2 px-0 sm:w-auto sm:px-2"
          data-testid="account-menu"
          aria-label={t("account.menuLabel", { username })}
        >
          <span
            className="grid size-7 shrink-0 place-items-center rounded-full bg-accent text-accent-foreground ring-1 ring-inset ring-primary/20"
          >
            <User className="size-4" aria-hidden="true" />
          </span>
          <span className="hidden max-w-24 truncate text-xs font-semibold sm:inline">
            {username}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuLabel className="font-normal">
          <span className="block text-xs font-medium text-muted-foreground">
            {t("account.signedIn")}
          </span>
          <span className="block truncate text-sm font-semibold text-foreground">
            {username}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          data-testid="account-logout"
          onSelect={() => void onLogout()}
        >
          <LogOut className="mr-2" aria-hidden="true" />
          <span>{t("nav.logout")}</span>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
