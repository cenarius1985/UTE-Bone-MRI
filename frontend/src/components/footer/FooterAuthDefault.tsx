import { useUiText } from 'components/Language';
/*eslint-disable*/
export default function Footer() {
  const uiText = useUiText();
  return (
    <div className="z-[5] mx-auto flex w-full max-w-screen-sm flex-col items-center justify-between px-[20px] pb-4 lg:mb-6 lg:max-w-[100%] lg:flex-row xl:mb-2 xl:w-[1310px] xl:pb-6">
      <p className="mb-6 text-center text-sm text-gray-600 md:text-base lg:mb-0">
        ©{new Date().getFullYear()} {uiText("MRI-US BDat - Universidad de Valparaíso")}
      </p>
      <ul className="flex flex-wrap items-center sm:flex-nowrap">
        {/* Links removed as per request to clean template data */}
      </ul>
    </div>
  );
}
