import type { MetadataRoute } from 'next';

const base = process.env.NEXT_PUBLIC_BASE_PATH ?? '';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'CFMS-BMC Front Office',
    short_name: 'Café Front Office',
    description: 'Tables, orders, kitchen queue and payments on a tablet or phone.',
    id: base || '/',
    start_url: base || '/',
    scope: base || '/',
    display: 'fullscreen',
    background_color: '#F4F6F5',
    theme_color: '#134E4A',
    icons: [192, 512].map((size) => ({ src: `${base}/icon-${size}.png`, sizes: `${size}x${size}`, type: 'image/png' })),
  };
}
