"""
Módulo de lógica de corrección.
Implementa el criterio determinista para corregir valores -32768.
"""

from typing import Dict, List, Optional, Tuple, Any
from db import DatabaseConnection
from config import Config
import sys


class Corrector:
    """Implementa la lógica de corrección de valores -32768."""
    
    def __init__(self, config: Config, db: DatabaseConnection):
        """
        Inicializa el corrector.
        
        Args:
            config: Configuración del programa
            db: Conexión a la base de datos
        """
        self.config = config
        self.db = db
        self.error_value = config.ERROR_VALUE
        self.numeric_columns = None
        self._station_avg_cache = {}  # Cache de promedios por estación y columna
    
    def _get_station_avg_cached(self, station_fk: int, column: str) -> Optional[float]:
        """
        Obtiene el promedio de la estación usando cache.
        
        Args:
            station_fk: ID de la estación
            column: Nombre de la columna
        
        Returns:
            Promedio o None
        """
        cache_key = (station_fk, column)
        if cache_key not in self._station_avg_cache:
            avg = self.db.get_station_avg(station_fk, column)
            self._station_avg_cache[cache_key] = avg
        return self._station_avg_cache[cache_key]
    
    def correct_value(
        self, 
        row: Dict[str, Any], 
        column: str,
        station_fk: int,
        pk: int,
        date_time: Any
    ) -> Optional[float]:
        """
        Calcula el valor corregido para una celda específica.
        
        Criterio de corrección (determinista):
        1. Si el valor != -32768 → retorna None (no necesita corrección)
        2. Si el valor == -32768:
           a. Buscar valor válido anterior y posterior para esa estación y columna
           b. Si existen ambos → usar el promedio
           c. Si solo existe uno → usar ese
           d. Si no existe ninguno → usar promedio global de esa estación para esa columna
           e. Si la estación no tiene valores válidos → mantener None (no se puede corregir)
        
        Args:
            row: Fila completa de la observación
            column: Nombre de la columna a corregir
            station_fk: ID de la estación
            pk: Clave primaria de la fila
            date_time: Fecha/hora de la observación
        
        Returns:
            Valor corregido o None si no se puede corregir o no necesita corrección
        """
        current_value = row.get(column)
        
        # Si no es el valor de error, no necesita corrección
        if current_value != self.error_value:
            return None
        
        # Buscar valores vecinos válidos
        previous_values, next_values = self.db.get_valid_neighbors(
            station_fk=station_fk,
            column=column,
            current_pk=pk,
            current_date_time=date_time,
            limit_previous=1,
            limit_next=1
        )
        
        # Determinar valor corregido según criterio
        if previous_values and next_values:
            # Caso 1: Ambos valores existen → promedio
            corrected = (previous_values[0] + next_values[0]) / 2.0
        elif previous_values:
            # Caso 2: Solo valor anterior → usar ese
            corrected = previous_values[0]
        elif next_values:
            # Caso 3: Solo valor siguiente → usar ese
            corrected = next_values[0]
        else:
            # Caso 4: No hay vecinos → usar promedio de la estación
            station_avg = self._get_station_avg_cached(station_fk, column)
            if station_avg is not None:
                corrected = station_avg
            else:
                # Caso 5: Estación sin valores válidos → no se puede corregir
                if self.config.diagnostic:
                    print(
                        f"ADVERTENCIA: No se pudo corregir {column} para estación {station_fk}, "
                        f"pk={pk}: no hay valores válidos ni vecinos",
                        file=sys.stderr
                    )
                return None
        
        return corrected
    
    def correct_row(
        self, 
        row: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Corrige todas las columnas numéricas de una fila.
        
        Args:
            row: Fila completa de la observación
        
        Returns:
            Diccionario con pk y solo las columnas que necesitan corrección,
            o diccionario vacío si no hay correcciones
        """
        if self.numeric_columns is None:
            self.numeric_columns = self.db.get_numeric_columns()
        
        station_fk = row['station_fk']
        pk = row['pk']
        date_time = row['date_time']
        
        corrections = {}
        corrections_applied = False
        
        for column in self.numeric_columns:
            corrected_value = self.correct_value(row, column, station_fk, pk, date_time)
            
            if corrected_value is not None:
                corrections[column] = corrected_value
                corrections_applied = True
        
        if corrections_applied:
            corrections['pk'] = pk
        
        return corrections
    
    def correct_batch(
        self, 
        rows: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Corrige un lote de filas.
        
        Args:
            rows: Lista de filas a corregir
        
        Returns:
            Lista de diccionarios con correcciones (solo filas que necesitan actualización)
        """
        all_corrections = []
        
        for row in rows:
            corrections = self.correct_row(row)
            if corrections:
                all_corrections.append(corrections)
        
        return all_corrections


