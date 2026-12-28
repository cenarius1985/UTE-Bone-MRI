import { useRef, useState } from 'react';
import type { ROICircle, ROIPolygon } from 'types/tricomponent.types';

type Region = ROICircle | ROIPolygon;

type Edit = {index: number; shape: Region};
type Drag = {x: number; y: number; shape: Region; vertex: number};

const clamp = (x: number, max: number) => Math.min(max, Math.max(0, x));

function moveShape(drag: Drag, x: number, y: number, w: number, h: number): Region {
  const {shape, vertex} = drag;
  if (shape.tipo === 'circulo') {
    if (vertex >= 0) {
      const radius = Math.round(Math.hypot(x - shape.cx, y - shape.cy));
      return {...shape, r: Math.max(1, Math.min(radius, Math.max(w,h)))};
    }
    return {...shape, cx: clamp(shape.cx+x-drag.x,w-1), cy: clamp(shape.cy+y-drag.y,h-1)};
  }
  if (vertex >= 0) {
    const points = shape.points.slice();
    points[vertex] = [x,y];
    return {...shape, points};
  }
  let dx = x-drag.x, dy = y-drag.y;
  for (const [px,py] of shape.points) {
    dx = Math.max(-px, Math.min(w-1-px, dx));
    dy = Math.max(-py, Math.min(h-1-py, dy));
  }
  return {...shape, points: shape.points.map(([px,py]) => [px+dx,py+dy])};
}

export function useBandRegions(originals: Region[], labels: string[] | undefined,
  width: number, height: number, reset: () => void) {
  const [active, setActive] = useState(0);
  const [changes, setChanges] = useState<Record<number,Region>>({});
  const [editing, setEditing] = useState<Edit | null>(null);
  const [reshape, setReshape] = useState(false);

  const drag = useRef<Drag | null>(null);
  const rows = originals.map((roi,index) => ({
    index, active: index === active, modified: !!changes[index],
    shape: changes[index] ?? roi,
    label: labels?.[index] || 'ROI '+(index+1),

    color: 'hsl('+((index*137.5+164)%360)+' 85% 56%)',
  }));
  const selected = rows.filter(row => row.active);

  function toggle(index: number) {
    reset();
    setActive(index);
  }
  function begin(index: number) {
    drag.current = null;
    setReshape(false);
    setEditing({index, shape: rows[index].shape});
  }
  function finish(apply: boolean) {
    if (editing && apply) {
      reset();
      setChanges(old => ({...old, [editing.index]: editing.shape}));
    }
    drag.current = null;
    setEditing(null);
  }
  function restore(index: number) {
    reset();
    setChanges(old => { const copy={...old}; delete copy[index]; return copy; });
  }
  function editPixel(x: number, y: number, kind: 'down'|'move'|'up') {
    if (!editing) return;
    if (kind==='down') {
      const {shape} = editing;
      let vertex = -1;
      if (reshape) {
        vertex = 0;
        if (shape.tipo==='libre') {
          let distance = Infinity;
          shape.points.forEach(([px,py],i)=>{
            const d = (px-x)**2+(py-y)**2;
            if (d<distance) { distance=d; vertex=i; }
          });
        }
      }
      drag.current = {x,y,shape,vertex};
    }
    if (!drag.current) return;
    const shape = moveShape(drag.current,x,y,width,height);
    setEditing({index:editing.index,shape});
    if (kind==='up') drag.current=null;
  }
  function draw(ctx: CanvasRenderingContext2D, scale: number) {
    ctx.save();
    for (const row of selected) {
      const current = editing?.index === row.index;
      const shape = current ? editing!.shape : row.shape;
      const color = current ? '#fff' : row.color;
      ctx.lineWidth = current ? 2.5 : 1.5;
      ctx.beginPath();
      let anchor: number[];
      if (shape.tipo==='circulo') {
        ctx.arc(shape.cx*scale,shape.cy*scale,shape.r*scale,0,2*Math.PI);
        anchor=[shape.cx,shape.cy];
      } else {
        if (!shape.points.length) continue;
        anchor=shape.points[0];
        for (const [x,y] of shape.points) ctx.lineTo(x*scale,y*scale);
        ctx.closePath();
      }
      ctx.strokeStyle=color;
      ctx.stroke();
      ctx.fillStyle=color;
      ctx.globalAlpha=current ? .24 : .10;
      ctx.fill('evenodd');
      ctx.globalAlpha=1;
      if (current && reshape && shape.tipo==='libre') {
        for (const [x,y] of shape.points) ctx.fillRect(x*scale-2,y*scale-2,4,4);
      }
      ctx.font='bold 13px sans-serif';
      const x=clamp(anchor[0]*scale+3,ctx.canvas.width-22);
      const y=Math.max(14,anchor[1]*scale-3);
      ctx.lineWidth=3;
      ctx.strokeStyle='#111827';
      ctx.strokeText(String(row.index+1),x,y);
      ctx.fillText(String(row.index+1),x,y);
    }
    ctx.restore();
  }
  return {rows,selected,editing,begin,finish,restore,toggle,draw,editPixel,
    reshape,setReshape};
}
