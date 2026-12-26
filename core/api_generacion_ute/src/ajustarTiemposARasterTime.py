import numpy as np

def ajustarTiemposARasterTime(rf, gz, gx, mcm_raster_time):
    """
    Ajusta los tiempos y delays de los gradientes y RF al MCM raster time
    para asegurar sincronización precisa entre componentes

    Entradas:
        rf - Pulso RF
        gz - Gradiente de selección de corte
        gx - Gradiente de lectura
        mcm_raster_time - Tiempo de raster global (MCM)

    Salidas:
        rf - Pulso RF con tiempos ajustados
        gz - Gradiente de selección de corte con tiempos ajustados
        gx - Gradiente de lectura con tiempos ajustados
    """
    # Ajustar tiempos del pulso RF
    rf.delay = np.ceil(rf.delay / mcm_raster_time) * mcm_raster_time
    rf.shape_dur = np.ceil(rf.shape_dur / mcm_raster_time) * mcm_raster_time

    # Ajustar tiempos del gradiente de selección de corte
    gz.delay = np.ceil(gz.delay / mcm_raster_time) * mcm_raster_time
    gz.rise_time = np.ceil(gz.rise_time / mcm_raster_time) * mcm_raster_time
    gz.flat_time = np.ceil(gz.flat_time / mcm_raster_time) * mcm_raster_time
    gz.fall_time = np.ceil(gz.fall_time / mcm_raster_time) * mcm_raster_time

    # Ajustar tiempos del gradiente de lectura
    gx.rise_time = np.ceil(gx.rise_time / mcm_raster_time) * mcm_raster_time
    gx.flat_time = np.ceil(gx.flat_time / mcm_raster_time) * mcm_raster_time
    gx.fall_time = np.ceil(gx.fall_time / mcm_raster_time) * mcm_raster_time

    return rf, gz, gx
