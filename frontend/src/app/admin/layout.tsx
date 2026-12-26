'use client';
// Layout components
import { useLabels, Language } from 'components/Language';
import { usePathname } from 'next/navigation';
import { useContext, useState } from 'react';
import routes from 'routes';
import {
  getActiveNavbar,
  getActiveRoute,
  isWindowAvailable,
} from 'utils/navigation';
import React from 'react';
import { Portal } from '@chakra-ui/portal';
import { HiMenu, HiX } from 'react-icons/hi';
import { MdChevronLeft, MdChevronRight } from 'react-icons/md';
import Navbar from 'components/navbar';
import Sidebar from 'components/sidebar';
import Footer from 'components/footer/Footer';

export default function Admin({ children }: { children: React.ReactNode }) {
  // states and functions
  const [open, setOpen] = useState(false);
  // Escritorio (xl+): colapsar/expandir el sidebar
  const [collapsed, setCollapsed] = useState(false);
  const pathname = usePathname();
  const tr = useLabels();
  if (isWindowAvailable()) document.documentElement.dir = 'ltr';
  return (
    <div className="flex h-full w-full bg-background-100 dark:bg-background-900">
      <Sidebar routes={routes} open={open} setOpen={setOpen} collapsed={collapsed} variant="admin" />

      {/* Toggle flotante — MÓVIL/TABLET (abajo, mano derecha) */}
      <button
        onClick={() => setOpen(!open)}
        aria-label={open ? tr('Ocultar menú') : tr('Mostrar menú')}
        className="fixed bottom-5 right-5 z-[60] flex h-12 w-12 items-center justify-center rounded-full bg-brand-500 text-white shadow-lg shadow-brand-500/40 transition-all hover:bg-brand-600 active:scale-95 xl:hidden"
      >
        {open ? <HiX className="h-6 w-6" /> : <HiMenu className="h-6 w-6" />}
      </button>

      {/* Toggle ad-hoc — ESCRITORIO (chevron pegado al borde del sidebar) */}
      <button
        onClick={() => setCollapsed(!collapsed)}
        aria-label={collapsed ? tr('Mostrar menú') : tr('Ocultar menú')}
        title={collapsed ? tr('Mostrar menú') : tr('Ocultar menú')}
        className={`fixed top-1/2 z-[60] hidden h-14 w-6 -translate-y-1/2 items-center justify-center rounded-r-lg bg-brand-500 text-white shadow-lg shadow-brand-500/30 transition-all duration-300 hover:bg-brand-600 xl:flex ${
          collapsed ? 'left-0' : 'left-[300px]'
        }`}
      >
        {collapsed ? <MdChevronRight className="h-5 w-5" /> : <MdChevronLeft className="h-5 w-5" />}
      </button>

      {/* Navbar & Main Content */}
      <div className="h-full w-full font-dm dark:bg-navy-900">
        {/* Main Content */}
        <main
          className={`mx-2.5  flex-none transition-all duration-300 dark:bg-navy-900
              md:pr-2 ${collapsed ? 'xl:ml-0' : 'xl:ml-[323px]'}`}
        >
          {/* Routes */}
          <div>
            <Navbar
              onOpenSidenav={() => setOpen(!open)}
              brandText={getActiveRoute(routes, pathname)}
              secondary={getActiveNavbar(routes, pathname)}
            />
            <div className="mx-auto min-h-screen p-2 !pt-[10px] md:p-2">
              {children}
            </div>
            <div className="p-3">
              <Footer />
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
