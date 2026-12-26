import { useUiText } from 'components/Language';
import {useCallback,useState} from 'react';
import SharedSegmentation from '../mapas-t2/SharedSegmentation';
import {MapasT2Service} from 'services/mapasT2.service';
import type {ROISubmitPayload, ROIPixelSet} from 'types/tricomponent.types';
import {SectorSelector, type SectorView} from '../banco/SectorSelector';
import type {ReconstructionConfig} from './ReconstructionSelector';
import TriComponentROICanvas from './TriComponentROICanvas';

export default function SectorTissue({config,imageUrl,pedirMedula,onSubmit}:{
  config: ReconstructionConfig;
  imageUrl: string;
  pedirMedula: boolean;
  onSubmit: (payload:ROISubmitPayload)=>void;
}) {
  const uiText = useUiText();
  const {date,folder,algorithm,algorithms,usarAlineadas,dimensions}=config;
  const [id,setId]=useState('');
  const [view,setView]=useState<SectorView>();
  const [selected,select]=useState([0,1,2,3,4,5,6,7]);
  const compatible=usarAlineadas && algorithms.length===1;
  const choose=useCallback((next:string)=>{setView(undefined);setId(next);},[]);
  const first=config.images[0];
  const aligned=first?MapasT2Service.alignedImageUrl(date,folder,algorithm,'magnitude',first.filename):imageUrl;
  if(!compatible)return <p role="alert">{uiText("Selecciona una sola reconstrucción y activa las imágenes alineadas para usar el reloj.")}</p>;

  const valid=view && view.width===dimensions.width && view.height===dimensions.height;
  const ready=valid && selected.length>0 && selected.every(i=>view.sectors[i]?.length);
  function submit(payload:ROISubmitPayload){
    if(!ready || !view)return;
    const tissues=selected.map((i):ROIPixelSet=>({
      tipo:'pixeles',nombre:'TEJIDO',origen:'reloj_t2',mask_ref:id,
      pixels:view.sectors[i] as [number,number][],
    }));
    onSubmit({...payload,rois:payload.rois.filter(r=>r.nombre!=='TEJIDO'),
      rois_tejido:tissues,etiquetas_tejido:selected.map(i=>'S'+i)});
  }
  return <div className="space-y-4">
    <SharedSegmentation date={date} folder={folder} algorithm={algorithm} width={dimensions.width}
      height={dimensions.height} imageUrl={aligned} te={first?.te_us??null} id={id} select={choose}/>
    {id && <SectorSelector key={id} id={id} selected={selected} change={select} onPreview={setView}/>}
    {view && !valid && <p role="alert">{uiText("Las dimensiones del reloj y la serie no coinciden.")}</p>}
    {valid && !ready && <p>{uiText("Selecciona al menos un sector y desmarca los sectores vacíos.")}</p>}
    {ready && <>
      <p>{selected.map(i=>'S'+i+' ('+view.sectors[i].length+' px)').join(' · ')}</p>
      <p>{uiText("Se realizará un ajuste por sector con las mismas ROI de")} {pedirMedula?uiText("médula y ruido"):uiText("ruido")}{uiText(". Puedes usar las guardadas.")}</p>
      <TriComponentROICanvas key={id+String(pedirMedula)} study={config} imageUrl={aligned}
        imageWidth={dimensions.width} imageHeight={dimensions.height} imageFilename={config.images[0]?.filename??''}
        tipoTejido="cortical" roiOrderOverride={pedirMedula?['MEDULA','RUIDO']:['RUIDO']} onSubmit={submit}/>
    </>}
  </div>;
}
