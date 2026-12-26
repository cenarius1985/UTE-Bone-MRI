"""Umbrales multinivel y clasificación de la ROI mediante Julia."""
import numpy as np
from app.core.julia_worker import execute
from src.configuracion import Config

OBJECTIVES = {"Otsu": 1, "Kapur": 2, "Tsallis": 3}


def segment_roi(original, roi_mask, req):
    if req.metaheuristic not in Config.ALGORITHMS or req.objective not in OBJECTIVES:
        raise ValueError("Metaheurística u objetivo no admitido")
    n, epochs = (10, 5) if req.mode == "TEST" else (req.pop_size, req.epochs)
    d = req.dimension
    pixels = np.column_stack((original.ravel(), roi_mask.ravel()))
    header = [OBJECTIVES[req.objective], n, epochs, d, req.seed, req.robust_percentile]
    start = 3 + d + epochs
    raw = execute(req.metaheuristic, np.concatenate((header, pixels.ravel())), start+3*original.size)
    low, high, fitness = raw[:3].tolist()
    cuts = raw[3:3+d].tolist()
    trace = raw[3+d:start].tolist()
    base, levels, labels = raw[start:].reshape(3, *original.shape).astype(np.uint8)
    masks = [(levels == level).astype(np.uint8) for level in range(1, d+2)]
    return low, high, fitness, cuts, trace, base, masks, labels


def _thresholds(algo_name, image, obj_func, config, n, epochs):
    # Interfaz histórica de los scripts de experimentación.
    if algo_name not in Config.ALGORITHMS or (config.LB, config.UB) != (0, 255):
        raise ValueError("Se requiere un algoritmo válido e imagen normalizada a 8 bits")
    objective = OBJECTIVES[obj_func.__name__.split("_")[0].capitalize()]
    d = config.DIM
    header = [objective, n, epochs, d, getattr(config, "seed", 42)]
    raw = execute("thresholds_"+algo_name, np.concatenate((header, image.ravel())), 1+d+epochs)
    return float(raw[0]), raw[1:1+d].tolist(), raw[1+d:].tolist()


def run_algorithm(algo_name, image, obj_func, config):
    return _thresholds(algo_name, image, obj_func, config, config.N, config.T)


def run_algorithm_test(algo_name, image, obj_func, config):
    return _thresholds(algo_name, image, obj_func, config, 10, 5)
