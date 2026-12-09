import logoUrl from '../assets/logo.png';

export function BrandLogo({ height = 26 }: { height?: number }) {
  return (
    <img
      src={logoUrl}
      alt=""
      aria-hidden="true"
      className="mp-brand-logo"
      style={{
        display: 'block',
        flexShrink: 0,
        height,
        width: 'auto',
        objectFit: 'contain',
      }}
    />
  );
}
