"""Create an offline filterable copy, retaining leading zeroes and missing intervals."""
from pathlib import Path
import pandas as pd
import openpyxl
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table,TableStyleInfo

dest=Path("docs/qa")
def load(name):
    df=pd.read_csv(dest/f"m2-{name}.csv",dtype={"subject":str},keep_default_na=False)
    for k in ["sd_log","lower_ms","upper_ms","width_ms","magnitude_pw_ms"]:
        if k in df:
            df[k]=pd.to_numeric(df[k],errors="coerce")
    return df

rows=load("historial")
labels=dict(CS="CS",M2_ON="M2 con corrección",M2_OFF="M2 sin corrección")
names=dict(circle="Circular",full="Máscara completa",clock="Reloj")
wide=rows.pivot(index=["subject","roi","sector"],columns="method",
                values=["pw_ms","sd_log","stable","fiable","closed","width_ms"])
wide.columns=[a+" · "+labels[b] for a,b in wide.columns]
wide=wide.reset_index()
wide.roi=wide.roi.map(names)
rows.roi=rows.roi.map(names)
rows.method=rows.method.map(labels)
cols=["subject","roi","sector","method","phase","pw_ms","sd_log","lower_ms","upper_ms","width_ms",
      "closed","profile_pw","stable","fiable","sensitivity","magnitude_ok","reasons"]
rows=rows[cols+[c for c in rows.columns if c not in cols]]
trans=dict(mixed_trajectory="Trayectoria mixta",subject="Sujeto",roi="Región",sector="Sector",method="Reconstrucción",phase="Corrección de fase",
    pw_ms="T2* poro (ms)",sd_log="DE log PW",lower_ms="Límite inferior (ms)",upper_ms="Límite superior (ms)",
    width_ms="Ancho IC (ms)",closed="IC cerrado",profile_pw="Perfil PW cerrado",stable="Estable",fiable="Fiable",
    sensitivity="Supera sensibilidad",magnitude_ok="Supera magnitud",reasons="Motivos de revisión",
    echoes="Ecos",pixels="Píxeles",acquisition="Adquisición",seg="Segmentación",folder="Carpeta",date="Fecha",
    median_ms="Mediana PW (ms)",median_sd="Mediana DE log PW",missing="DE ausentes",reliable="Fiables",ceiling="En techo",
    improved="Menor DE",improved_subjects="Sujetos con menor DE",median_pct="Cambio mediano (%)",low_pct="Inferior (%)",high_pct="Superior (%)")
wb=openpyxl.Workbook()
wb.remove(wb.active)
def sheet(title,df,freeze):
    ws=wb.create_sheet(title)
    ws.append([trans.get(c,c) for c in df.columns])
    for x in df.itertuples(index=False,name=None):
        ws.append([None if pd.isna(v) else v for v in x])
    table=Table(displayName=title,ref=ws.dimensions)
    table.tableStyleInfo=TableStyleInfo(name="TableStyleMedium2",showRowStripes=True)
    ws.add_table(table)
    ws.freeze_panes=freeze
    ws.sheet_view.showGridLines=False
    ws.row_dimensions[1].height=32
    for col in ws.iter_cols():
        key=get_column_letter(col[0].column)
        width=min(45,max(13,len(col[0].value)+5,max(len(str(c.value)) for c in col[:40])+1))
        ws.column_dimensions[key].width=width
        col[0].font=Font(color="FFFFFF",bold=True)
        col[0].fill=PatternFill("solid",fgColor="125759")
        col[0].alignment=Alignment(vertical="center")
        for cell in col[1:]:
            if isinstance(cell.value,float):
                cell.number_format='0.000'
            if col[0].value=="Sujeto":
                cell.number_format="@"
    return ws
sheet("Resumen",load("resumen"),"C2")
sheet("Ajustes",rows,"E2")
sheet("Comparacion",wide,"D2")
sheet("Pares",load("pares"),"D2")
sheet("Resumen20",load("resumen20"),"C2")
sheet("Pares20",load("pares20"),"D2")
sheet("Integridad",load("integridad"),"C2")
sheet("Lectura",pd.DataFrame([
    ("PW","T2* de agua de poro del ajuste complejo en milisegundos."),
    ("DE log PW","Desviación estándar de log T2*. Un valor menor indica menor incertidumbre local."),
    ("Fiable","Exige estabilidad compleja y fiabilidad del ajuste de magnitud."),
    ("Sector","S0 a S7 usan las mismas coordenadas en los tres métodos. Una celda vacía indica ROI global."),
    ("Corrección de fase","ON y OFF identifican joint_phase en M2. NA corresponde a CS."),
    ("IC","Intervalo local aproximado del 95 %. Límites ausentes indican un intervalo abierto."),
    ("Pares","Cambio porcentual de DE respecto a ref. Para el reloj se toma primero la mediana por sujeto."),
    ("Integridad","Error relativo de las magnitudes y de los complejos tras invertir la rotación de fase."),
    ("Resumen20 y Pares20","Excluyen los casos con trayectoria mixta. La escala entre las trayectorias de esos dos sujetos no está calibrada."),
    ("Origen","Carpeta, fecha, MID y firma de la ROI permiten identificar el ajuste en el proyecto.")
],columns=["Campo","Descripción"]),"B2").column_dimensions["B"].width=120
out=dest/"comparacion-m2-cs.xlsx"
wb.save(out)
check=openpyxl.load_workbook(out)
assert check["Ajustes"].max_row==661 and check["Comparacion"].max_row==221
assert check["Ajustes"]["A2"].value=="051300"
assert sum(c.data_type=="n" and c.value is not None for c in check["Ajustes"]["G"])==659
for ws in check:
    assert len({c.value.lower() for c in ws[1]})==ws.max_column
