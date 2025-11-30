"""
Módulo principal del programa.
Integra todos los módulos y orquesta la ejecución.
"""

import sys
from config import Config
from db import DatabaseConnection
from parallel import process_parallel
from metrics import MetricsCollector, ProcessMetrics


def main():
    """Función principal del programa."""
    # Leer configuración
    try:
        config = Config()
    except Exception as e:
        print(f"Error al leer configuración: {e}", file=sys.stderr)
        sys.exit(1)
    
    # Crear conexión principal (solo para validación)
    db = DatabaseConnection(config)
    
    try:
        # Probar conexión
        print("Conectando a la base de datos...", file=sys.stderr)
        if not db.test_connection():
            print("ERROR: No se pudo conectar a la base de datos", file=sys.stderr)
            sys.exit(1)
        
        # Validar esquema
        print("Validando esquema de la base de datos...", file=sys.stderr)
        try:
            db.validate_schema()
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        
        # Obtener columnas numéricas
        numeric_columns = db.get_numeric_columns()
        print(f"Columnas numéricas detectadas: {', '.join(numeric_columns)}", file=sys.stderr)
        
        # Obtener lista de estaciones
        print("Obteniendo lista de estaciones...", file=sys.stderr)
        station_ids = db.get_station_ids()
        print(f"Total de estaciones encontradas: {len(station_ids)}", file=sys.stderr)
        
        if not station_ids:
            print("ADVERTENCIA: No se encontraron estaciones en la base de datos", file=sys.stderr)
            sys.exit(0)
        
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        if config.diagnostic:
            import traceback
            traceback.print_exc(file=sys.stderr)
        sys.exit(1)
    finally:
        db.close()
    
    # Procesar en paralelo
    print(f"\nIniciando procesamiento paralelo con {config.num_processes} procesos...", file=sys.stderr)
    print(f"Tamaño de bloque: {config.chunk_size} filas", file=sys.stderr)
    
    try:
        aggregated_metrics = process_parallel(config, station_ids)
    except Exception as e:
        print(f"ERROR crítico durante el procesamiento: {e}", file=sys.stderr)
        if config.diagnostic:
            import traceback
            traceback.print_exc(file=sys.stderr)
        sys.exit(1)
    
    # Crear recolector de métricas para el reporte
    metrics_collector = MetricsCollector(config.verbose, config.diagnostic)
    metrics_collector.merge_metrics(aggregated_metrics)
    
    # Nombres de integrantes
    integrantes = [
        "Matías Estay",
        "Ignacio Molina",
    ]
    
    # Imprimir resumen
    metrics_collector.print_summary(integrantes=integrantes)


if __name__ == "__main__":
    main()

