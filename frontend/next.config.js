/** @type {import('next').NextConfig} */

const nextConfig = {
  output: 'standalone',
  basePath: process.env.NEXT_PUBLIC_BASE_PATH,
  assetPrefix: process.env.NEXT_PUBLIC_BASE_PATH,
  images: {
    // Next 16 eliminó `images.domains`; se usa `remotePatterns`.
    remotePatterns: [
      { protocol: 'https', hostname: 'images.unsplash.com' },
      { protocol: 'https', hostname: 'i.ibb.co' },
      { protocol: 'https', hostname: 'scontent.fotp8-1.fna.fbcdn.net' },
    ],
    unoptimized: true,
  },
  typescript: {
    // En false desde el 2026-07-22, con la cuenta de errores en CERO.
    //
    // Con la bandera puesta el build pasaba con 27 errores de tipos delante, y
    // el problema no era el build —funcionaba— sino que un error introducido de
    // verdad no se distinguia del ruido de fondo. La red estaba descolgada.
    //
    // Ponerla a false es lo unico que impide que la cuenta vuelva a crecer: sin
    // este paso, arreglar los 27 se deshace solo en unas semanas.
    ignoreBuildErrors: false,
  },
  eslint: {
    ignoreDuringBuilds: true,
  },
};

module.exports = nextConfig;
