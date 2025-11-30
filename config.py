"""
Módulo de configuración y CLI.
Maneja la lectura de parámetros de conexión a PostgreSQL y configuración del programa.
"""

import argparse
import os
import sys
from typing import Dict, Optional


class Config:
    """Configuración del programa."""
    
    # Valores por defecto
    DEFAULT_HOST = "localhost"
    DEFAULT_PORT = 5432
    DEFAULT_DATABASE = "postgres"
    DEFAULT_USER = "postgres"
    DEFAULT_PASSWORD = ""
    DEFAULT_PROCESSES = 4
    DEFAULT_CHUNK_SIZE = 5000
    DEFAULT_SCHEMA = "meteo"
    DEFAULT_TABLE = "observations"
    
    # Valor marcador de error
    ERROR_VALUE = -32768
    
    def __init__(self):
        """Inicializa la configuración desde CLI, env y valores por defecto."""
        parser = self._create_parser()
        args = parser.parse_args()
        
        # Parámetros de conexión
        self.host = args.host or os.getenv("PGHOST", self.DEFAULT_HOST)
        self.port = int(args.port or os.getenv("PGPORT", self.DEFAULT_PORT))
        self.database = args.database or os.getenv("PGDATABASE", self.DEFAULT_DATABASE)
        self.user = args.user or os.getenv("PGUSER", self.DEFAULT_USER)
        self.password = args.password or os.getenv("PGPASSWORD", self.DEFAULT_PASSWORD)
        
        # Configuración del procesamiento
        self.num_processes = int(args.processes or self.DEFAULT_PROCESSES)
        self.chunk_size = int(args.chunk_size or self.DEFAULT_CHUNK_SIZE)
        self.verbose = args.verbose
        self.diagnostic = args.diagnostic
        
        # Esquema y tabla
        self.schema = self.DEFAULT_SCHEMA
        self.table = self.DEFAULT_TABLE
        
        # Validación
        self._validate()
    
    def _create_parser(self) -> argparse.ArgumentParser:
        """Crea el parser de argumentos de línea de comandos."""
        parser = argparse.ArgumentParser(
            description="Corrige valores -32768 en la tabla observations usando procesamiento paralelo.",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""
Ejemplos:
  python main.py --host localhost --user postgres --database meteo_db
  python main.py --processes 8 --chunk-size 10000
  python main.py --verbose --diagnostic

Variables de entorno soportadas:
  PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD
            """
        )
        
        # Parámetros de conexión
        parser.add_argument(
            "--host",
            type=str,
            help=f"Host de PostgreSQL (default: {self.DEFAULT_HOST} o PGHOST)"
        )
        parser.add_argument(
            "--port",
            type=int,
            help=f"Puerto de PostgreSQL (default: {self.DEFAULT_PORT} o PGPORT)"
        )
        parser.add_argument(
            "--database",
            type=str,
            help=f"Nombre de la base de datos (default: {self.DEFAULT_DATABASE} o PGDATABASE)"
        )
        parser.add_argument(
            "--user",
            type=str,
            help=f"Usuario de PostgreSQL (default: {self.DEFAULT_USER} o PGUSER)"
        )
        parser.add_argument(
            "--password",
            type=str,
            help="Contraseña de PostgreSQL (default: PGPASSWORD)"
        )
        
        # Configuración del procesamiento
        parser.add_argument(
            "--processes",
            type=int,
            help=f"Número de procesos paralelos (default: {self.DEFAULT_PROCESSES})"
        )
        parser.add_argument(
            "--chunk-size",
            type=int,
            help=f"Tamaño de bloque para lectura de filas (default: {self.DEFAULT_CHUNK_SIZE})"
        )
        parser.add_argument(
            "--verbose",
            action="store_true",
            help="Modo verbose (más información de progreso)"
        )
        parser.add_argument(
            "--diagnostic",
            action="store_true",
            help="Modo diagnóstico (logs detallados de errores y filas problemáticas)"
        )
        
        return parser
    
    def _validate(self) -> None:
        """Valida los parámetros de configuración."""
        errors = []
        
        if not self.host or not self.host.strip():
            errors.append("Host no puede estar vacío")
        
        if self.port <= 0 or self.port > 65535:
            errors.append(f"Puerto inválido: {self.port}")
        
        if not self.database or not self.database.strip():
            errors.append("Nombre de base de datos no puede estar vacío")
        
        if not self.user or not self.user.strip():
            errors.append("Usuario no puede estar vacío")
        
        if self.num_processes <= 0:
            errors.append(f"Número de procesos debe ser mayor a 0: {self.num_processes}")
        
        if self.chunk_size <= 0:
            errors.append(f"Tamaño de bloque debe ser mayor a 0: {self.chunk_size}")
        
        if errors:
            print("Errores de configuración:", file=sys.stderr)
            for error in errors:
                print(f"  - {error}", file=sys.stderr)
            sys.exit(1)
    
    def get_connection_params(self) -> Dict[str, any]:
        """Retorna los parámetros de conexión como diccionario."""
        return {
            "host": self.host,
            "port": self.port,
            "database": self.database,
            "user": self.user,
            "password": self.password
        }
    
    def __repr__(self) -> str:
        """Representación de la configuración (sin mostrar contraseña)."""
        return (
            f"Config(host={self.host}, port={self.port}, database={self.database}, "
            f"user={self.user}, password={'***' if self.password else 'None'}, "
            f"processes={self.num_processes}, chunk_size={self.chunk_size}, "
            f"verbose={self.verbose}, diagnostic={self.diagnostic})"
        )


