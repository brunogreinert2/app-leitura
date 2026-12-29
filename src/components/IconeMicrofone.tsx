/** Microfone do ditado; `parar` desenha o quadrado, para o estado não ser só cor. */
export function IconeMicrofone({ parar }: { parar?: boolean }) {
  return (
    <svg
      className="ditado-icone"
      viewBox="0 0 20 20"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      aria-hidden="true"
      focusable="false"
    >
      {parar ? (
        <rect x="4.5" y="4.5" width="11" height="11" rx="1.5" fill="currentColor" />
      ) : (
        <>
          <rect x="7" y="1.5" width="6" height="10" rx="3" />
          <path d="M 3.5 9 a 6.5 6.5 0 0 0 13 0 M 10 15.5 V 18.5 M 6.5 18.5 H 13.5" />
        </>
      )}
    </svg>
  )
}
