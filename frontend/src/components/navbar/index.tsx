import { useLabels, Language } from 'components/Language';
import React, { useEffect, useState } from 'react';
import Dropdown from 'components/dropdown';
import { FiAlignJustify } from 'react-icons/fi';
import NavLink from 'components/link/NavLink';
import { BsArrowBarUp } from 'react-icons/bs';
import { FiSearch } from 'react-icons/fi';
import { RiMoonFill, RiSunFill } from 'react-icons/ri';
import { IoMdNotificationsOutline, IoMdInformationCircleOutline } from 'react-icons/io';
import { MdSettings, MdPeople, MdCloudQueue, MdPsychology } from 'react-icons/md';
import avatar from '/public/img/avatars/avatar4.png';
import Image from 'next/image';
import { useRouter } from 'next/navigation';
import { AuthService } from 'services/auth.service';
import { RemoteSyncService } from 'services/remote-sync.service';
import Parse from 'utils/parseClient';

const Navbar = (props: {
  onOpenSidenav: () => void;
  brandText: string;
  secondary?: boolean | string;
  [x: string]: any;
}) => {
  const { onOpenSidenav, brandText, mini, hovered } = props;
  const [darkmode, setDarkmode] = React.useState(
    document.body.classList.contains('dark'),
  );
  const [displayName, setDisplayName] = useState('');
  const [photoURL, setPhotoURL] = useState<string | null>(null);
  // Estado del respaldo remoto (Neon): true si NO está configurado/activo o el servicio no responde.
  const [remoteNotConfigured, setRemoteNotConfigured] = useState(false);
  // Engranaje de administración: visible solo para admin / super-admin (accessLevel >= 4).
  const [isAdmin, setIsAdmin] = useState(false);
  const router = useRouter();
  const tr = useLabels();

  const loadUser = () => {
    const profile = AuthService.getCurrentUserProfile();
    if (profile) {
      setDisplayName(profile.displayName);
      setPhotoURL(profile.photoURL);
    }
  };

  useEffect(() => {
    loadUser();

    const handleProfileUpdate = () => loadUser();
    window.addEventListener('user-profile-updated', handleProfileUpdate);
    return () => window.removeEventListener('user-profile-updated', handleProfileUpdate);
  }, []);

  // Verifica el estado del módulo de almacenamiento remoto (Neon) al montar.
  // Si no está configurado/activo, o el servicio no responde, se marca la alerta.
  useEffect(() => {
    let mounted = true;
    RemoteSyncService.getConfig()
      .then((cfg) => { if (mounted) setRemoteNotConfigured(!cfg.configured || !cfg.enabled); })
      .catch(() => { if (mounted) setRemoteNotConfigured(true); });
    return () => { mounted = false; };
  }, []);

  // Determina si el usuario es admin / super-admin (accessLevel >= 4).
  useEffect(() => {
    const u = Parse.User.current();
    setIsAdmin(!!u && (u.get('accessLevel') || 1) >= 4);
  }, []);

  const handleLogout = async () => {
    try {
      await AuthService.logout();
      // Recarga completa para limpiar todo el estado de React y Parse
      window.location.href = '/auth/sign-in';
    } catch (error) {
      console.error('Error logging out:', error);
      window.location.href = '/auth/sign-in';
    }
  };

  return (
    <nav className="sticky top-4 z-40 flex flex-row flex-wrap items-center justify-between rounded-xl bg-white/10 p-2 backdrop-blur-xl dark:bg-[#0b14374d]">
      <div className="ml-[6px]">
        <div className="h-6 w-[224px] pt-1">
          <a
            className="text-sm font-normal text-navy-700 hover:underline dark:text-white dark:hover:text-white"
            href=" "
          >
            Admin
            <span className="mx-1 text-sm text-navy-700 hover:text-navy-700 dark:text-white">
              {' '}
              /{' '}
            </span>
          </a>
          <NavLink
            className="text-sm font-normal capitalize text-navy-700 hover:underline dark:text-white dark:hover:text-white"
            href="#"
          >
            {tr(brandText)}
          </NavLink>
        </div>
        <p className="shrink text-[33px] capitalize text-navy-700 dark:text-white">
          <NavLink
            href="#"
            className="font-bold capitalize hover:text-navy-700 dark:hover:text-white"
          >
            {tr(brandText)}
          </NavLink>
        </p>
      </div>

      <div className="relative mt-[3px] flex h-[61px] w-[355px] flex-grow items-center justify-around gap-2 rounded-full bg-white px-2 py-2 shadow-xl shadow-shadow-500 dark:!bg-navy-800 dark:shadow-none md:w-[365px] md:flex-grow-0 md:gap-1 xl:w-[365px] xl:gap-2">
        <div className="flex h-full items-center rounded-full bg-lightPrimary text-navy-700 dark:bg-navy-900 dark:text-white xl:w-[225px]">
          <p className="pl-3 pr-2 text-xl">
            <FiSearch className="h-4 w-4 text-gray-400 dark:text-white" />
          </p>
          <input
            type="text"
            placeholder={tr('Buscar...')}
            className="block h-full w-full rounded-full bg-lightPrimary text-sm font-medium text-navy-700 outline-none placeholder:!text-gray-400 dark:bg-navy-900 dark:text-white dark:placeholder:!text-white sm:w-fit"
          />
        </div>
        <span
          className="flex cursor-pointer text-xl text-gray-600 dark:text-white xl:hidden"
          onClick={onOpenSidenav}
        >
          <FiAlignJustify className="h-5 w-5" />
        </span>
        <Language />
        {/* Notifications */}
        <Dropdown
          button={
            <p className="relative cursor-pointer">
              <IoMdNotificationsOutline className="h-4 w-4 text-gray-600 dark:text-white" />
              {remoteNotConfigured && (
                <span className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-red-500 ring-2 ring-white dark:ring-navy-800" />
              )}
            </p>
          }
          animation="origin-[65%_0%] md:origin-top-right transition-all duration-300 ease-in-out"
          classNames={'py-2 top-4 -left-[230px] md:-left-[440px] w-max'}
        >
          <div className="flex w-[360px] flex-col gap-3 rounded-[20px] bg-white p-4 shadow-xl shadow-shadow-500 dark:!bg-navy-700 dark:text-white dark:shadow-none sm:w-[460px]">
            <div className="flex items-center justify-between">
              <p className="text-base font-bold text-navy-700 dark:text-white">
                {tr('Notificaciones')}
              </p>
              <p className="text-sm font-bold text-navy-700 dark:text-white">
                {tr('Marcar todas como leídas')}
              </p>
            </div>
            {remoteNotConfigured ? (
              <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-3 dark:border-red-500/30 dark:bg-red-500/10">
                <IoMdInformationCircleOutline className="mt-0.5 h-5 w-5 flex-shrink-0 text-red-500" />
                <div className="flex flex-col">
                  <p className="text-sm font-bold text-red-600 dark:text-red-400">
                    {tr('Módulo de almacenamiento remoto no configurado')}
                  </p>
                  <p className="mt-0.5 text-xs text-red-500/90 dark:text-red-300/90">
                    {tr('El respaldo remoto (Neon) no está activo. Configúralo en')}
                    {tr('⚙ → Almacenamiento remoto para habilitar el guardado en la nube.')}
                  </p>
                </div>
              </div>
            ) : (
              <div className="p-4 text-center text-gray-500 text-sm">
                {tr('No hay notificaciones nuevas')}
              </div>
            )}
          </div>
        </Dropdown>

        <div
          className="cursor-pointer text-gray-600"
          onClick={() => {
            if (darkmode) {
              document.body.classList.remove('dark');
              setDarkmode(false);
            } else {
              document.body.classList.add('dark');
              setDarkmode(true);
            }
          }}
        >
          {darkmode ? (
            <RiSunFill className="h-4 w-4 text-gray-600 dark:text-white" />
          ) : (
            <RiMoonFill className="h-4 w-4 text-gray-600 dark:text-white" />
          )}
        </div>
        {/* Engranaje de administración (solo admin / super-admin) */}
        {isAdmin && (
          <Dropdown
            button={
              <p className="relative cursor-pointer">
                <MdSettings className="h-5 w-5 text-gray-600 dark:text-white" />
                {remoteNotConfigured && (
                  <span className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-red-500 ring-2 ring-white dark:ring-navy-800" />
                )}
              </p>
            }
            classNames={'py-2 top-8 -left-[200px] w-max'}
          >
            <div className="flex h-max w-64 flex-col rounded-[20px] bg-white p-3 shadow-xl shadow-shadow-500 dark:!bg-navy-700 dark:text-white dark:shadow-none">
              <p className="px-1 pb-2 text-xs font-bold uppercase tracking-wide text-gray-400">
                {tr('Administración')}
              </p>
              <a
                href="/admin/user-management"
                className="flex items-center gap-2 rounded-lg px-2 py-2 text-sm text-gray-800 hover:bg-gray-50 dark:text-white dark:hover:bg-navy-600"
              >
                <MdPeople className="h-4 w-4 text-brand-500" /> {tr('Gestión de usuarios')}
              </a>
              <a
                href="/admin/settings/remote-storage"
                className="flex items-center gap-2 rounded-lg px-2 py-2 text-sm text-gray-800 hover:bg-gray-50 dark:text-white dark:hover:bg-navy-600"
              >
                <MdCloudQueue className="h-4 w-4 text-brand-500" /> {tr('Almacenamiento remoto')}
                {remoteNotConfigured && (
                  <span className="ml-auto h-2 w-2 rounded-full bg-red-500" title={tr('No configurado')} />
                )}
              </a>
              <a href="/admin/settings/projects"
                 className="flex items-center gap-2 rounded-lg px-2 py-2 text-sm text-gray-800 hover:bg-gray-50 dark:text-white dark:hover:bg-navy-600">
                <MdCloudQueue className="h-4 w-4 text-brand-500" /> {tr('Carpeta de proyectos')}
              </a>
              <a
                href="/admin/settings/llm"
                className="flex items-center gap-2 rounded-lg px-2 py-2 text-sm text-gray-800 hover:bg-gray-50 dark:text-white dark:hover:bg-navy-600"
              >
                <MdPsychology className="h-4 w-4 text-brand-500" /> {tr('Modelo de IA')}
              </a>
            </div>
          </Dropdown>
        )}

        {/* Profile & Dropdown */}
        <Dropdown
          button={
            <Image
              className="h-10 w-10 rounded-full object-cover"
              width={40}
              height={40}
              src={photoURL || avatar}
              alt={tr('Avatar de usuario')}
            />
          }
          classNames={'py-2 top-8 -left-[180px] w-max'}
        >
          <div className="flex h-max w-56 flex-col justify-start rounded-[20px] bg-white bg-cover bg-no-repeat shadow-xl shadow-shadow-500 dark:!bg-navy-700 dark:text-white dark:shadow-none">
            <div className="mt-3 ml-4">
              <div className="flex items-center gap-2">
                <p className="text-sm font-bold text-navy-700 dark:text-white">
                  {tr('Hola,')} {displayName || tr('Usuario')}
                </p>
              </div>
            </div>
            <div className="mt-3 h-px w-full bg-gray-200 dark:bg-white/20 " />

            <div className="mt-3 ml-4 flex flex-col">
              <a
                href="/admin/profile"
                className="text-sm text-gray-800 dark:text-white hover:dark:text-white"
              >
                {tr('Configuración de Perfil')}
              </a>
              <button
                onClick={handleLogout}
                className="mt-3 mb-2 text-sm font-medium text-red-500 hover:text-red-500 text-left"
              >
                {tr('Cerrar Sesión')}
              </button>
            </div>
          </div>
        </Dropdown>
      </div>
    </nav>
  );
};

export default Navbar;
