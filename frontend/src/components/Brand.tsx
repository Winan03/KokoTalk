export default function Brand({ center = false }: { center?: boolean }) {
  return (
    <span className={`brand${center ? ' brand--center' : ''}`}>
      <span className="brand__mark" aria-hidden="true">
        🗣
      </span>
      Koko<span className="brand__accent">Talk</span>
    </span>
  )
}
