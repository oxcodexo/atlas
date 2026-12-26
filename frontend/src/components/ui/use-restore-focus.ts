import * as React from "react";

type AutoFocusHandler = ((event: Event) => void) | undefined;

function isInsideDialog(element: Element | null) {
  return Boolean(element?.closest('[role="dialog"], [role="alertdialog"]'));
}

function isOutsideDialogElement(
  element: Element | null,
): element is HTMLElement {
  return (
    element instanceof HTMLElement &&
    element !== document.body &&
    !isInsideDialog(element)
  );
}

export function useRestoreFocus(
  onOpenAutoFocus?: AutoFocusHandler,
  onCloseAutoFocus?: AutoFocusHandler,
) {
  const previouslyFocusedElement = React.useRef<HTMLElement | null>(null);
  const initialFocusElement = React.useRef<HTMLElement | null>(
    typeof document !== "undefined" &&
      isOutsideDialogElement(document.activeElement)
      ? document.activeElement
      : null,
  );
  const lastOutsideFocusElement = React.useRef<HTMLElement | null>(null);

  React.useEffect(() => {
    if (isOutsideDialogElement(document.activeElement)) {
      lastOutsideFocusElement.current = document.activeElement;
    }
    const handleFocusIn = (event: FocusEvent) => {
      if (isOutsideDialogElement(event.target as Element | null)) {
        lastOutsideFocusElement.current = event.target as HTMLElement;
      }
    };
    document.addEventListener("focusin", handleFocusIn, true);
    return () => {
      document.removeEventListener("focusin", handleFocusIn, true);
    };
  }, []);

  const handleOpenAutoFocus = React.useCallback(
    (event: Event) => {
      const active = document.activeElement;
      if (isOutsideDialogElement(active)) {
        lastOutsideFocusElement.current = active;
      }
      previouslyFocusedElement.current = lastOutsideFocusElement.current;
      onOpenAutoFocus?.(event);
    },
    [onOpenAutoFocus],
  );

  const handleCloseAutoFocus = React.useCallback(
    (event: Event) => {
      onCloseAutoFocus?.(event);
      if (event.defaultPrevented) {
        return;
      }
      const previous =
        previouslyFocusedElement.current ??
        lastOutsideFocusElement.current ??
        initialFocusElement.current;
      if (!previous?.isConnected || isInsideDialog(previous)) {
        return;
      }
      event.preventDefault();
      previous.focus();
      previouslyFocusedElement.current = null;
    },
    [onCloseAutoFocus],
  );

  return {
    onOpenAutoFocus: handleOpenAutoFocus,
    onCloseAutoFocus: handleCloseAutoFocus,
  };
}
