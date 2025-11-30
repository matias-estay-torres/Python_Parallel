"""
Módulo de métricas y logging.
Maneja contadores de correcciones, errores y logging estructurado.
"""

from typing import Dict, List, Any
from collections import defaultdict
import sys
from dataclasses import dataclass, field


@dataclass
class ProcessMetrics:
    """Métricas recopiladas por un proceso."""
    rows_processed: int = 0
    corrections_by_column: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    corrections_by_station: Dict[int, int] = field(default_factory=lambda: defaultdict(int))
    errors: List[Dict[str, Any]] = field(default_factory=list)
    
    def merge(self, other: 'ProcessMetrics') -> 'ProcessMetrics':
        """
        Fusiona métricas de otro proceso.
        
        Args:
            other: Otras métricas a fusionar
        
        Returns:
            Nuevas métricas fusionadas
        """
        merged = ProcessMetrics()
        merged.rows_processed = self.rows_processed + other.rows_processed
        
        # Fusionar correcciones por columna
        for col, count in self.corrections_by_column.items():
            merged.corrections_by_column[col] += count
        for col, count in other.corrections_by_column.items():
            merged.corrections_by_column[col] += count
        
        # Fusionar correcciones por estación
        for station, count in self.corrections_by_station.items():
            merged.corrections_by_station[station] += count
        for station, count in other.corrections_by_station.items():
            merged.corrections_by_station[station] += count
        
        # Fusionar errores
        merged.errors = self.errors + other.errors
        
        return merged


class MetricsCollector:
    """Recopila y gestiona métricas del procesamiento."""
    
    def __init__(self, verbose: bool = False, diagnostic: bool = False):
        """
        Inicializa el recolector de métricas.
        
        Args:
            verbose: Si True, muestra más información
            diagnostic: Si True, muestra información detallada de errores
        """
        self.verbose = verbose
        self.diagnostic = diagnostic
        self.metrics = ProcessMetrics()
    
    def record_row_processed(self) -> None:
        """Registra que se procesó una fila."""
        self.metrics.rows_processed += 1
    
    def record_correction(
        self, 
        column: str, 
        station_fk: int
    ) -> None:
        """
        Registra una corrección.
        
        Args:
            column: Nombre de la columna corregida
            station_fk: ID de la estación
        """
        self.metrics.corrections_by_column[column] += 1
        self.metrics.corrections_by_station[station_fk] += 1
    
    def record_error(
        self, 
        error_type: str, 
        message: str, 
        context: Dict[str, Any] = None
    ) -> None:
        """
        Registra un error.
        
        Args:
            error_type: Tipo de error
            message: Mensaje de error
            context: Contexto adicional (estación, pk, columna, etc.)
        """
        error_record = {
            'type': error_type,
            'message': message,
            'context': context or {}
        }
        self.metrics.errors.append(error_record)
        
        if self.diagnostic:
            print(
                f"ERROR [{error_type}]: {message}",
                file=sys.stderr
            )
            if context:
                print(f"  Contexto: {context}", file=sys.stderr)
    
    def get_metrics(self) -> ProcessMetrics:
        """
        Obtiene las métricas acumuladas.
        
        Returns:
            Métricas actuales
        """
        return self.metrics
    
    def merge_metrics(self, other_metrics: ProcessMetrics) -> None:
        """
        Fusiona métricas de otro proceso.
        
        Args:
            other_metrics: Métricas a fusionar
        """
        self.metrics = self.metrics.merge(other_metrics)
    
    def print_summary(
        self, 
        integrantes: List[str] = None
    ) -> None:
        """
        Imprime el resumen final de métricas.
        
        Args:
            integrantes: Lista de nombres de integrantes del grupo
        """
        print("\n" + "="*70)
        print("RESUMEN DE CORRECCIÓN")
        print("="*70)
        
        # Total de filas procesadas
        print(f"\nTotal de filas procesadas: {self.metrics.rows_processed:,}")
        
        # Correcciones por columna
        print("\nCantidad de valores corregidos por columna:")
        if self.metrics.corrections_by_column:
            for column in sorted(self.metrics.corrections_by_column.keys()):
                count = self.metrics.corrections_by_column[column]
                print(f"  {column}: {count:,}")
        else:
            print("  (ninguna corrección)")
        
        # Correcciones por estación
        print("\nCantidad de valores corregidos por estación:")
        if self.metrics.corrections_by_station:
            # Ordenar por cantidad de correcciones (descendente)
            sorted_stations = sorted(
                self.metrics.corrections_by_station.items(),
                key=lambda x: x[1],
                reverse=True
            )
            
            # Limitar a las primeras 50 si hay muchas (para no saturar la salida)
            display_stations = sorted_stations[:50]
            for station_id, count in display_stations:
                print(f"  station_id {station_id}: {count:,}")
            
            if len(sorted_stations) > 50:
                print(f"  ... y {len(sorted_stations) - 50} estaciones más")
        else:
            print("  (ninguna corrección)")
        
        # Errores
        if self.metrics.errors:
            print(f"\nADVERTENCIA: Se encontraron {len(self.metrics.errors)} errores durante el procesamiento")
            if self.diagnostic:
                print("\nDetalle de errores:")
                for i, error in enumerate(self.metrics.errors[:10], 1):  # Mostrar primeros 10
                    print(f"  {i}. [{error['type']}]: {error['message']}")
                    if error['context']:
                        print(f"     Contexto: {error['context']}")
                if len(self.metrics.errors) > 10:
                    print(f"  ... y {len(self.metrics.errors) - 10} errores más")
        else:
            print("\nProcesamiento completado exitosamente sin errores.")
        
        # Integrantes
        if integrantes:
            print("\nIntegrantes del grupo:")
            for integrante in integrantes:
                print(f"  - {integrante}")
        
        print("\n" + "="*70)


