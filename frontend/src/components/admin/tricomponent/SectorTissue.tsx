import DepthSelector,{type DepthView} from './DepthSelector';
import { useUiText } from 'components/Language';
import {useCallback,useState} from 'react';
import SharedSegmentation from '../mapas-t2/SharedSegmentation';
import {MapasT2Service} from 'services/mapasT2.service';
import type {ROISubmitPayload, ROIPixelSet} from 'types/tricomponent.types';
import {SectorSelector} from '../banco/SectorSelector';
import type {ReconstructionConfig} from './ReconstructionSelector';
import TriComponentROICanvas from './TriComponentROICanvas';

export default function SectorTissue({depth=false,config,imageUrl,pedirMedula,onSubmit}:{
  depth?:boolean;
  config: ReconstructionConfig;
  imageUrl: string;
  pedirMedula: boolean;
  onSubmit: (payload:ROISubmitPayload)=>void;
}) {
  const uiText = useUiText();
  const {date,folder,algorithm,algorithms,usarAlineadas,dimensions}=config;
  const [id,setId]=useState('');
  const [view,setView]=useState<DepthView>();
  const [selected,select]=useState([0,1,2,3,4,5,6,7]);
  const compatible=usarAlineadas && algorithms.length===1;
  const choose=useCallback((next:string)=>{setView(undefined);setId(next);},[]);
  const first=config.images[0];
  const aligned=first?MapasT2Service.alignedImageUrl(date,folder,algorithm,'magnitude',first.filename):imageUrl;
  if(!compatible)return <p role="alert">{uiText('Usa una reconstrucción con imágenes alineadas.')}</p>;

  const valid=view && view.width===dimensions.width && view.height===dimensions.height;
  const ready=valid && selected.length>0 && selected.every(i=>view.sectors[i]?.length);
  function submit(payload:ROISubmitPayload){
    if(!ready || !view)return;
    const tissues=selected.map((i):ROIPixelSet=>({
      tipo:'pixeles',nombre:'TEJIDO',origen:depth?'capas_t2':'reloj_t2',
      tramo_ref:depth?JSON.stringify({method:'edt_v1',layer:i+1,count:view.sectors.length}):undefined,mask_ref:id,
      pixels:view.sectors[i] as [number,number][],
    }));
    onSubmit({...payload,rois:payload.rois.filter(r=>r.nombre!=='TEJIDO'),
      rois_tejido:tissues,etiquetas_tejido:selected.map(i=>depth?'C'+(i+1)+'/'+view.sectors.length:'S'+i)});
  }
  return <div className="space-y-4">
    <SharedSegmentation date={date} folder={folder} algorithm={algorithm} width={dimensions.width}
      height={dimensions.height} imageUrl={aligned} te={first?.te_us??null} id={id} select={choose}/>
    {id && depth && <DepthSelector key={id} config={config} id={id} image={aligned} view={view}
      update={setView} selected={selected} select={select}/>}
    {id && !depth && <SectorSelector key={id} id={id} selected={selected} change={select} onPreview={setView}/>}
    {view && !valid && <p role="alert">{uiText("Las dimensiones del reloj y la serie no coinciden.")}</p>}
    {valid && !ready && depth && <p>{uiText('Selecciona una capa como mínimo.')}</p>}
    {!depth && valid && !ready && <p>{uiText("Selecciona al menos un sector y desmarca los sectores vacíos.")}</p>}
    {ready && <>
      {!depth && <p>{selected.map(i=>'S'+i+' ('+view.sectors[i].length+' px)').join(' · ')}</p>}
      {depth?<p>{uiText('Las capas comparten las ROI de referencia.')}</p>:<p>{uiText("Se realizará un ajuste por sector con las mismas ROI de")} {pedirMedula?uiText("médula y ruido"):uiText("ruido")}{uiText(". Puedes usar las guardadas.")}</p>}
      <TriComponentROICanvas key={id+String(pedirMedula)} study={config} imageUrl={aligned}
        imageWidth={dimensions.width} imageHeight={dimensions.height} imageFilename={config.images[0]?.filename??''}
        tipoTejido="cortical" roiOrderOverride={pedirMedula?['MEDULA','RUIDO']:['RUIDO']} onSubmit={submit}/>
    </>}
  </div>;
}
