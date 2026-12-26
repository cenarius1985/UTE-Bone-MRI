import Swal from 'sweetalert2';

export async function confirmRoiDelete(roi:{id:number;label:string;algorithm:string}) {
  const scope=roi.algorithm ? 'la reconstrucción '+roi.algorithm.toUpperCase() : 'todas las reconstrucciones que comparten esta ROI';
  const dark=document.documentElement.classList.contains('dark');
  const result=await Swal.fire({
    titleText:'¿Eliminar la ROI #'+roi.id+'?',
    text:'«'+roi.label+'» se quitará de la biblioteca de '+scope+'. Los análisis guardados se conservarán.',
    icon:'warning', iconColor:'#e35b54', showCancelButton:true, focusCancel:true, reverseButtons:true,
    cancelButtonText:'Cancelar',confirmButtonText:'Eliminar ROI',
    background:dark?'#111c44':'#fff', color:dark?'#f1f5f9':'#1e293b',
    buttonsStyling:false,
    customClass:{popup:'!rounded-2xl !p-6',title:'!text-xl',htmlContainer:'!text-sm !leading-6',
      actions:'!gap-3',cancelButton:'rounded-xl border px-5 py-2 text-sm font-semibold',
      confirmButton:'rounded-xl bg-red-600 px-5 py-2 text-sm font-semibold text-white hover:bg-red-700'},
  });
  return result.isConfirmed;
}
