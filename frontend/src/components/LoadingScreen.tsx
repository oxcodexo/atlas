export function LoadingScreen({ label }: { label: string }) {
  return (
    <main
      className="flex min-h-screen items-center justify-center gap-3 bg-background text-sm text-muted-foreground"
      aria-live="polite"
    >
      <span
        className="size-4 animate-spin rounded-full border-2 border-border border-t-primary"
        aria-hidden="true"
      />
      {label}
    </main>
  );
}
