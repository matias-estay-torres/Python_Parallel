"""
Módulo de acceso a la base de datos PostgreSQL.
Maneja conexiones, validación de esquema, lectura por bloques y actualizaciones transaccionales.
"""

import psycopg2
import psycopg2.extras
from psycopg2.extras import RealDictCursor
from typing import List, Dict, Tuple, Optional, Iterator, Any
import sys
from config import Config


class DatabaseConnection:
    """Maneja la conexión y operaciones con PostgreSQL."""
    
    def __init__(self, config: Config):
        """
        Inicializa la conexión a la base de datos.
        
        Args:
            config: Configuración del programa
        """
        self.config = config
        self.conn = None
    
    def connect(self) -> None:
        """
        Crea una conexión a PostgreSQL.
        
        Raises:
            psycopg2.Error: Si la conexión falla
        """
        try:
            params = self.config.get_connection_params()
            self.conn = psycopg2.connect(**params)
            self.conn.autocommit = False  # Usaremos transacciones explícitas
        except psycopg2.Error as e:
            raise ConnectionError(
                f"Error al conectar a PostgreSQL ({self.config.host}:{self.config.port}/{self.config.database}): {e}"
            )
    
    def test_connection(self) -> bool:
        """
        Prueba la conexión con una consulta simple.
        
        Returns:
            True si la conexión funciona, False en caso contrario
        """
        try:
            if self.conn is None:
                self.connect()
            cursor = self.conn.cursor()
            cursor.execute("SELECT 1")
            cursor.close()
            return True
        except Exception as e:
            print(f"Error al probar conexión: {e}", file=sys.stderr)
            return False
    
    def close(self) -> None:
        """Cierra la conexión a la base de datos."""
        if self.conn:
            self.conn.close()
            self.conn = None
    
    def validate_schema(self) -> None:
        """
        Valida que la tabla y columnas existan.
        
        Raises:
            ValueError: Si la tabla o columnas no existen
        """
        if self.conn is None:
            self.connect()
        
        cursor = self.conn.cursor()
        
        try:
            # Verificar que la tabla existe
            cursor.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_schema = %s AND table_name = %s
                )
            """, (self.config.schema, self.config.table))
            
            if not cursor.fetchone()[0]:
                raise ValueError(
                    f"La tabla {self.config.schema}.{self.config.table} no existe"
                )
            
            # Obtener columnas numéricas
            cursor.execute("""
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = %s 
                  AND table_name = %s
                  AND data_type IN ('double precision', 'real', 'bigint', 'integer', 'numeric')
                  AND column_name NOT IN ('pk', 'station_fk')
                ORDER BY ordinal_position
            """, (self.config.schema, self.config.table))
            
            numeric_columns = cursor.fetchall()
            
            if not numeric_columns:
                raise ValueError(
                    f"No se encontraron columnas numéricas en {self.config.schema}.{self.config.table}"
                )
            
            # Verificar que existe station_fk
            cursor.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.columns
                    WHERE table_schema = %s 
                      AND table_name = %s
                      AND column_name = 'station_fk'
                )
            """, (self.config.schema, self.config.table))
            
            if not cursor.fetchone()[0]:
                raise ValueError(
                    f"La columna station_fk no existe en {self.config.schema}.{self.config.table}"
                )
            
        finally:
            cursor.close()
    
    def get_numeric_columns(self) -> List[str]:
        """
        Obtiene la lista de columnas numéricas a corregir.
        
        Returns:
            Lista de nombres de columnas numéricas (excluyendo pk y station_fk)
        """
        if self.conn is None:
            self.connect()
        
        cursor = self.conn.cursor()
        
        try:
            cursor.execute("""
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = %s 
                  AND table_name = %s
                  AND data_type IN ('double precision', 'real', 'bigint', 'integer', 'numeric')
                  AND column_name NOT IN ('pk', 'station_fk')
                ORDER BY ordinal_position
            """, (self.config.schema, self.config.table))
            
            return [row[0] for row in cursor.fetchall()]
        finally:
            cursor.close()
    
    def get_station_ids(self) -> List[int]:
        """
        Obtiene la lista de todas las estaciones en la tabla.
        
        Returns:
            Lista de station_fk únicos
        """
        if self.conn is None:
            self.connect()
        
        cursor = self.conn.cursor()
        
        try:
            cursor.execute(f"""
                SELECT DISTINCT station_fk
                FROM {self.config.schema}.{self.config.table}
                ORDER BY station_fk
            """)
            
            return [row[0] for row in cursor.fetchall()]
        finally:
            cursor.close()
    
    def get_observations_by_station(
        self, 
        station_ids: List[int], 
        offset: int = 0, 
        limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Obtiene observaciones para las estaciones especificadas en bloques.
        
        Args:
            station_ids: Lista de station_fk a consultar
            offset: Desplazamiento para paginación
            limit: Límite de filas a retornar (None = sin límite)
        
        Returns:
            Lista de diccionarios con las filas (usando RealDictCursor)
        """
        if self.conn is None:
            self.connect()
        
        # Usar la conexión existente (cada proceso tiene su propia conexión)
        cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        
        try:
            station_ids_str = ','.join(str(sid) for sid in station_ids)
            query = f"""
                SELECT pk, station_fk, date_time
            """
            
            # Agregar todas las columnas numéricas
            numeric_cols = self.get_numeric_columns()
            for col in numeric_cols:
                query += f", {col}"
            
            query += f"""
                FROM {self.config.schema}.{self.config.table}
                WHERE station_fk IN ({station_ids_str})
                ORDER BY station_fk, date_time, pk
            """
            
            if limit:
                query += f" LIMIT {limit} OFFSET {offset}"
            
            cursor.execute(query)
            rows = cursor.fetchall()
            
            # Convertir RealDictRow a dict normal para serialización
            return [dict(row) for row in rows]
        finally:
            cursor.close()
    
    def count_observations_by_station(self, station_ids: List[int]) -> int:
        """
        Cuenta el total de observaciones para las estaciones especificadas.
        
        Args:
            station_ids: Lista de station_fk a contar
        
        Returns:
            Número total de filas
        """
        if self.conn is None:
            self.connect()
        
        cursor = self.conn.cursor()
        
        try:
            station_ids_str = ','.join(str(sid) for sid in station_ids)
            cursor.execute(f"""
                SELECT COUNT(*)
                FROM {self.config.schema}.{self.config.table}
                WHERE station_fk IN ({station_ids_str})
            """)
            
            return cursor.fetchone()[0]
        finally:
            cursor.close()
    
    def update_corrections(
        self, 
        corrections: List[Dict[str, Any]]
    ) -> None:
        """
        Actualiza las correcciones en la base de datos dentro de una transacción.
        
        Args:
            corrections: Lista de diccionarios con pk y las columnas a actualizar
        
        Raises:
            psycopg2.Error: Si la actualización falla
        """
        if not corrections:
            return
        
        if self.conn is None:
            self.connect()
        
        cursor = self.conn.cursor()
        
        try:
            error_value = self.config.ERROR_VALUE
            
            for correction in corrections:
                pk = correction['pk']
                updates = []
                values = []
                conditions = []
                
                # Solo actualizar columnas que están en el diccionario de corrección
                for col, new_value in correction.items():
                    if col == 'pk':
                        continue
                    updates.append(f"{col} = %s")
                    values.append(new_value)
                    conditions.append(f"{col} = %s")
                    values.append(error_value)
                
                if updates:
                    values.append(pk)
                    # Solo actualizar si el valor actual es ERROR_VALUE (idempotencia)
                    # Usar AND para asegurar que todas las columnas a actualizar tengan el valor de error
                    query = f"""
                        UPDATE {self.config.schema}.{self.config.table}
                        SET {', '.join(updates)}
                        WHERE pk = %s AND ({' AND '.join(conditions)})
                    """
                    cursor.execute(query, values)
            
            self.conn.commit()
        except psycopg2.Error as e:
            self.conn.rollback()
            raise RuntimeError(f"Error al actualizar correcciones: {e}")
        finally:
            cursor.close()
    
    def get_valid_neighbors(
        self, 
        station_fk: int, 
        column: str, 
        current_pk: int, 
        current_date_time: Any,
        limit_previous: int = 1,
        limit_next: int = 1
    ) -> Tuple[List[float], List[float]]:
        """
        Obtiene valores válidos anterior y posterior para una columna y estación.
        
        Args:
            station_fk: ID de la estación
            column: Nombre de la columna
            current_pk: PK de la fila actual
            current_date_time: Fecha/hora de la fila actual
            limit_previous: Número de valores anteriores a buscar
            limit_next: Número de valores siguientes a buscar
        
        Returns:
            Tupla (valores_anteriores, valores_siguientes)
        """
        if self.conn is None:
            self.connect()
        
        # Usar la conexión existente
        cursor = self.conn.cursor()
        
        try:
            error_value = self.config.ERROR_VALUE
            
            # Obtener valores anteriores
            cursor.execute(f"""
                SELECT {column}
                FROM {self.config.schema}.{self.config.table}
                WHERE station_fk = %s
                  AND {column} != %s
                  AND (
                    date_time < %s OR 
                    (date_time = %s AND pk < %s)
                  )
                ORDER BY date_time DESC, pk DESC
                LIMIT %s
            """, (station_fk, error_value, current_date_time, current_date_time, current_pk, limit_previous))
            
            previous_values = [row[0] for row in cursor.fetchall()]
            
            # Obtener valores siguientes
            cursor.execute(f"""
                SELECT {column}
                FROM {self.config.schema}.{self.config.table}
                WHERE station_fk = %s
                  AND {column} != %s
                  AND (
                    date_time > %s OR 
                    (date_time = %s AND pk > %s)
                  )
                ORDER BY date_time ASC, pk ASC
                LIMIT %s
            """, (station_fk, error_value, current_date_time, current_date_time, current_pk, limit_next))
            
            next_values = [row[0] for row in cursor.fetchall()]
            
            return (previous_values, next_values)
        finally:
            cursor.close()
    
    def get_station_avg(
        self, 
        station_fk: int, 
        column: str
    ) -> Optional[float]:
        """
        Obtiene el promedio de valores válidos para una estación y columna.
        
        Args:
            station_fk: ID de la estación
            column: Nombre de la columna
        
        Returns:
            Promedio o None si no hay valores válidos
        """
        if self.conn is None:
            self.connect()
        
        cursor = self.conn.cursor()
        
        try:
            error_value = self.config.ERROR_VALUE
            cursor.execute(f"""
                SELECT AVG({column})
                FROM {self.config.schema}.{self.config.table}
                WHERE station_fk = %s
                  AND {column} != %s
            """, (station_fk, error_value))
            
            result = cursor.fetchone()[0]
            return float(result) if result is not None else None
        finally:
            cursor.close()

