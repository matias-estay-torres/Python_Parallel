"""
Módulo de orquestación paralela.
Coordina el procesamiento paralelo usando multiprocessing.
"""

import multiprocessing
from typing import List, Dict, Any, Tuple
import sys
from config import Config
from db import DatabaseConnection
from correction import Corrector
from metrics import ProcessMetrics, MetricsCollector


def process_stations_worker(
    station_ids: List[int],
    config_dict: Dict[str, Any]
) -> ProcessMetrics:
    """
    Función worker que procesa un subconjunto de estaciones.
    
    Esta función se ejecuta en un proceso separado. Cada proceso tiene su propia
    conexión a la base de datos y procesa un conjunto de estaciones independiente.
    
    Args:
        station_ids: Lista de station_fk a procesar
        config_dict: Diccionario con la configuración (serializable)
    
    Returns:
        Métricas del procesamiento
    """
    # Reconstruir configuración desde diccionario
    # Crear un objeto tipo Config manualmente
    class SimpleConfig:
        def __init__(self, d):
            for k, v in d.items():
                setattr(self, k, v)
        
        def get_connection_params(self):
            """Retorna los parámetros de conexión como diccionario."""
            return {
                "host": self.host,
                "port": self.port,
                "database": self.database,
                "user": self.user,
                "password": self.password
            }
    
    config = SimpleConfig(config_dict)
    
    # Crear conexión y corrector para este proceso
    db = DatabaseConnection(config)
    corrector = Corrector(config, db)
    metrics = MetricsCollector(config.verbose, config.diagnostic)
    
    try:
        db.connect()
        
        process_id = multiprocessing.current_process().pid
        total_stations = len(station_ids)
        
        if config.verbose:
            print(f"[Proceso {process_id}] "
                  f"Procesando {total_stations} estaciones: {station_ids[:5]}{'...' if total_stations > 5 else ''}",
                  file=sys.stderr)
        
        # Procesar cada estación
        for idx, station_id in enumerate(station_ids, 1):
            try:
                _process_single_station(
                    station_id=station_id,
                    db=db,
                    corrector=corrector,
                    metrics=metrics,
                    config=config,
                    chunk_size=config.chunk_size
                )
                
                if config.verbose and idx % 10 == 0:
                    print(f"[Proceso {process_id}] Progreso: {idx}/{total_stations} estaciones procesadas",
                          file=sys.stderr)
                        
            except Exception as e:
                error_msg = f"Error al procesar estación {station_id}: {e}"
                metrics.record_error(
                    error_type="STATION_PROCESSING",
                    message=error_msg,
                    context={"station_id": station_id}
                )
                if config.diagnostic:
                    import traceback
                    print(f"Traceback para estación {station_id}:", file=sys.stderr)
                    traceback.print_exc(file=sys.stderr)
        
    except Exception as e:
        error_msg = f"Error crítico en worker: {e}"
        metrics.record_error(
            error_type="WORKER_CRITICAL",
            message=error_msg
        )
        if config.diagnostic:
            import traceback
            traceback.print_exc(file=sys.stderr)
    finally:
        db.close()
        if config.verbose:
            final_metrics = metrics.get_metrics()
            print(f"[Proceso {process_id}] Finalizado. Procesadas {total_stations} estaciones, "
                  f"{final_metrics.rows_processed} filas, "
                  f"{sum(final_metrics.corrections_by_column.values())} correcciones",
                  file=sys.stderr)
    
    return metrics.get_metrics()


def _process_single_station(
    station_id: int,
    db: DatabaseConnection,
    corrector: Corrector,
    metrics: MetricsCollector,
    config: Config,
    chunk_size: int
) -> None:
    """
    Procesa una sola estación en bloques.
    
    Args:
        station_id: ID de la estación
        db: Conexión a la base de datos
        corrector: Instancia del corrector
        metrics: Recolector de métricas
        config: Configuración
        chunk_size: Tamaño de bloque
    """
    offset = 0
    
    while True:
        # Leer un bloque de filas para esta estación
        rows = db.get_observations_by_station(
            station_ids=[station_id],
            offset=offset,
            limit=chunk_size
        )
        
        if not rows:
            break
        
        # Corregir el bloque
        corrections = corrector.correct_batch(rows)
        
        # Actualizar en la base de datos
        if corrections:
            try:
                db.update_corrections(corrections)
                
                # Registrar métricas
                for correction in corrections:
                    # Contar correcciones por columna y estación
                    for column in correction.keys():
                        if column != 'pk':
                            metrics.record_correction(column, station_id)
            except Exception as e:
                error_msg = f"Error al actualizar correcciones: {e}"
                metrics.record_error(
                    error_type="UPDATE_ERROR",
                    message=error_msg,
                    context={"station_id": station_id, "offset": offset}
                )
                # Continuar con el siguiente bloque en lugar de fallar silenciosamente
                if config.diagnostic:
                    print(f"  Error en bloque (offset {offset}): {error_msg}", file=sys.stderr)
        # Registrar filas procesadas
        for row in rows:
            metrics.record_row_processed()
        
        offset += len(rows)
        
        # Si obtuvimos menos filas que el chunk_size, terminamos
        if len(rows) < chunk_size:
            break


def partition_stations(
    station_ids: List[int], 
    num_processes: int
) -> List[List[int]]:
    """
    Particiona la lista de estaciones en N grupos para procesamiento paralelo.
    
    Args:
        station_ids: Lista completa de station_fk
        num_processes: Número de procesos
    
    Returns:
        Lista de listas de station_ids, una por proceso
    """
    if not station_ids:
        return []
    
    if num_processes <= 1:
        return [station_ids]
    
    # Calcular tamaño de cada partición
    chunk_size = max(1, len(station_ids) // num_processes)
    
    partitions = []
    for i in range(0, len(station_ids), chunk_size):
        partitions.append(station_ids[i:i + chunk_size])
    
    # Asegurar que tenemos exactamente num_processes particiones
    # Si hay menos, algunas estarán vacías
    while len(partitions) < num_processes:
        partitions.append([])
    
    return partitions[:num_processes]


def process_parallel(
    config: Config,
    station_ids: List[int]
) -> ProcessMetrics:
    """
    Procesa las estaciones en paralelo usando multiprocessing.
    
    Args:
        config: Configuración del programa
        station_ids: Lista de todas las estaciones a procesar
    
    Returns:
        Métricas agregadas de todos los procesos
    """
    # Particionar estaciones
    partitions = partition_stations(station_ids, config.num_processes)
    
    # Filtrar particiones vacías
    partitions = [p for p in partitions if p]
    
    if not partitions:
        print("No hay estaciones para procesar", file=sys.stderr)
        return ProcessMetrics()
    
    if config.verbose:
        print(f"Iniciando procesamiento paralelo con {len(partitions)} procesos...", file=sys.stderr)
        print(f"Total de estaciones: {len(station_ids)}", file=sys.stderr)
    else:
        print(f"Procesando {len(station_ids)} estaciones en {len(partitions)} procesos paralelos...", file=sys.stderr)
        print("(Esto puede tomar varios minutos dependiendo del tamaño de la base de datos)", file=sys.stderr)
    
    # Preparar configuración serializable para los workers
    config_dict = {
        'host': config.host,
        'port': config.port,
        'database': config.database,
        'user': config.user,
        'password': config.password,
        'num_processes': config.num_processes,
        'chunk_size': config.chunk_size,
        'verbose': config.verbose,
        'diagnostic': config.diagnostic,
        'schema': config.schema,
        'table': config.table,
        'ERROR_VALUE': config.ERROR_VALUE
    }
    
    # Crear pool de procesos
    with multiprocessing.Pool(processes=len(partitions)) as pool:
        # Crear tareas
        tasks = [
            (part, config_dict)
            for part in partitions
        ]
        
        # Ejecutar en paralelo
        results = pool.starmap(process_stations_worker, tasks)
    
    print("Procesamiento paralelo completado. Agregando resultados...", file=sys.stderr)
    
    # Fusionar métricas de todos los procesos
    aggregated_metrics = ProcessMetrics()
    for result_metrics in results:
        aggregated_metrics = aggregated_metrics.merge(result_metrics)
    
    return aggregated_metrics

