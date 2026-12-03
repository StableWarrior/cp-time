export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="brand">
      <span className="brand-symbol" aria-hidden="true">
        CP
        <span />
      </span>
      {!compact && (
        <div>
          <strong>CP Time</strong>
          <small>Цифровое Приморье</small>
        </div>
      )}
    </div>
  );
}
