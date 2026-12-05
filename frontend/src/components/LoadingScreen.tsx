export function LoadingScreen({ label }: { label: string }) {
  return (
    <main className="loading-shell" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </main>
  );
}
