"""
generate_persistence.py — Skill 02: Migrador de Persistencia

Genera la infraestructura de persistencia serverless para un monolito Flask migrado. Salida
(todas las rutas bajo --output):
  - template-vpc.yaml           VPC, subredes públicas y privadas, NAT Gateway y grupos de seguridad
  - template-rds.yaml           Aurora Serverless v2 + RDS Proxy + secreto de credenciales generado
  - template-ssm.yaml           Parámetros de SSM Parameter Store con la conexión (solo referencias)
  - DEPLOYMENT_GUIDE.md         Guía de despliegue
  - sql-portability-report.json Informe de funciones SQL no portables (recomienda, no reescribe)
  - db-layer/                   Copias adaptadas de los modelos (SQLAlchemy puro) y connection.py
  - alembic/                    Entorno Alembic con la revisión inicial del esquema

Consume el migration-manifest.json del Skill 01 y los modelos SQLAlchemy del monolito.

Principios de diseño:
  - Sin dependencias externas: usa exclusivamente módulos de la biblioteca estándar
    de Python 3.9+ (json, os, sys, pathlib, argparse, typing, ast, re, ipaddress)
  - Plantillas AWS SAM (Transform: AWS::Serverless-2016-10-31) como cadenas de texto (no
    requiere PyYAML)
  - Análisis AST de modelos para detectar funciones SQLite no portables
  - No abre conexiones, no ejecuta Alembic, no lee DATABASE_URL y no mueve datos
  - Salida determinista: mismo input → mismo output, salvo la línea de la guía que empieza
    por "Fecha de generación:" (D-16)
  - Ningún valor secreto se escribe en los archivos: el stack de RDS genera el secreto en
    Secrets Manager

Uso:
    python generate_persistence.py --manifest <ruta_manifest> --monolith <ruta_monolito>
    python generate_persistence.py --manifest <ruta> --monolith <ruta> --output <dir>
    python generate_persistence.py --manifest <ruta> --monolith <ruta> --db-name inventario --vpc-cidr 10.1.0.0/16

Opciones validadas antes de escribir nada:
    --db-name   debe cumplir ^[A-Za-z][A-Za-z0-9_]{0,62}$ (nombre de base de datos de PostgreSQL)
    --vpc-cidr  debe ser un CIDR IPv4 /16 canónico (por ejemplo 10.0.0.0/16): las cuatro
                subredes se derivan de él con Fn::Cidr

Códigos de salida:
    0 — Generación exitosa; infraestructura lista para desplegar
    1 — El archivo manifest no existe o no es válido
    2 — El directorio del monolito no existe
    3 — Ciclo de claves foráneas entre los modelos: no hay un orden válido para crear las tablas
    4 — Valor inválido de --db-name o de --vpc-cidr (no se escribe ningún archivo)

Proyecto: Trabajo de Grado — Maestría en Ingeniería de Software
          Pontificia Universidad Javeriana Cali
Autor:    Luis Gerardo Sánchez Ordóñez
Director: Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
"""

import json
import os
import sys
import re
import ast
import argparse
import ipaddress
from pathlib import Path
from typing import Optional, Dict, List, Any
from datetime import datetime, timezone

# Módulos hermanos del propio Skill (C02.1 a C02.3): se importan desde la carpeta de este script para que el
# Skill funcione copiado solo a .kiro/skills/skill-02-persistence/.
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
from model_adapter import ModelAdapter  # noqa: E402
from sql_portability import SqlPortabilityReporter  # noqa: E402
from alembic_scaffold import AlembicScaffolder, ForeignKeyCycleError  # noqa: E402

# Los Skills imprimen emojis. Con la codificación por defecto de una consola de Windows
# (cp1252) o de una tubería, print() lanzaría UnicodeEncodeError y abortaría la generación.
# errors="replace" garantiza que la salida nunca detenga el Skill.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

# ---------------------------------------------------------------------------
# Constantes globales
# ---------------------------------------------------------------------------

SKILL_VERSION = "1.1.0"
DEFAULT_DB_NAME = "taller_db"
DEFAULT_VPC_CIDR = "10.0.0.0/16"
DEFAULT_OUTPUT_DIR = "serverless-output/persistence"

# Versión del motor de Aurora PostgreSQL de template-rds.yaml (D-10).
#
# D-10 exige que PostgreSQL_Prueba (imagen `postgres:15.4` de las pruebas y de la CI) y Aurora
# compartan la versión MAYOR (15); no exige que la versión menor sea la misma. La versión menor
# 15.4 ya no existe en AWS: `aws rds describe-db-engine-versions --engine aurora-postgresql`
# lista hoy solo 15.10, 15.12, 15.13, 15.14, 15.15, 15.17, 15.18 y 15.19, todas `available`, y
# consultar 15.4 devuelve una lista vacía, así que un clúster con '15.4' no se podría crear.
# cfn-lint 1.61.0 (regla W3690) marca '15.4' como obsoleta y no marca ninguna de esas ocho. Se
# elige la más alta, 15.19 (verificada además con `describe-orderable-db-instance-options`:
# admite la clase `db.serverless` en clústeres), porque AWS retira primero las versiones menores
# más antiguas.
#
# Las versiones menores de Aurora se retiran con el tiempo: revisa la versión antes de cada
# despliegue (el comando anterior lista las vigentes). POSTGRES_IMAGE y la CI no cambian.
AURORA_ENGINE_VERSION = "15.19"

# Opciones del CLI que se escriben en las plantillas (código de salida 4 si no cumplen).
DB_NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,62}")
VPC_CIDR_PREFIX_LENGTH = 16

# Advertencia de revisión profesional (R28.4) y nota de dependencia de servicios propietarios
# (R28.5), D-2 y D-18. Es una copia del bloque común que llevan los scripts de los Skills: cada
# Skill es independiente (no importa código de otro Skill ni de las pruebas) y los textos son
# los de `skills/_test_support/policy.py`. La advertencia va también como comentario al inicio de
# cada plantilla YAML; la guía lleva las dos.
# BEGIN common:professional-review
PROFESSIONAL_REVIEW_WARNING = (
    "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. "
    "Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de "
    "IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación."
)

PROPRIETARY_DEPENDENCY_NOTE = (
    "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios "
    "propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y "
    "Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura."
)
# END common:professional-review

# Mapeo de tipos SQLite → PostgreSQL
SQLITE_TO_POSTGRES_TYPES = {
    "INTEGER": "INTEGER",
    "TEXT": "TEXT",
    "REAL": "DOUBLE PRECISION",
    "BLOB": "BYTEA",
    "NUMERIC": "NUMERIC",
    # SQLAlchemy types
    "String": "VARCHAR",
    "Integer": "INTEGER",
    "Float": "DOUBLE PRECISION",
    "Boolean": "BOOLEAN",
    "DateTime": "TIMESTAMP",
    "Date": "DATE",
    "Time": "TIME",
    "Text": "TEXT",
    "LargeBinary": "BYTEA",
}

# Funciones SQLite que deben reemplazarse en PostgreSQL
SQLITE_FUNCTIONS_TO_REPLACE = {
    "strftime": "to_char",
    "datetime": "to_timestamp",
    "julianday": "EXTRACT(EPOCH FROM {}) / 86400",
}

# Subdirectorios que no forman parte del código de aplicación a migrar.
SCAN_EXCLUDED_DIRS = {
    "__pycache__", "tests", "test", ".venv", "venv", "env", "node_modules",
    "serverless_taller",
}

# Funciones SQLite escritas dentro de SQL crudo, e.g. text("... strftime('%Y', f) ...").
_SQLITE_RAW_SQL_RE = re.compile(
    r"\b(" + "|".join(SQLITE_FUNCTIONS_TO_REPLACE) + r")\s*\(", re.IGNORECASE
)

# Llamadas cuyo argumento string se interpreta como SQL.
_RAW_SQL_CALLEES = {"text", "execute", "exec_driver_sql"}


def _format_replacement(replacement: str) -> str:
    """Muestra el reemplazo PostgreSQL; agrega '()' solo si es un nombre de función."""
    return replacement if "(" in replacement else f"{replacement}()"


# ---------------------------------------------------------------------------
# === ManifestLoader ===
# Responsabilidad: cargar y validar el migration-manifest.json
# ---------------------------------------------------------------------------

class ManifestLoader:
    """
    Carga y valida el migration-manifest.json generado por Skill 01.
    """

    def __init__(self, manifest_path: Path) -> None:
        self.manifest_path = manifest_path
        self.warnings: List[str] = []

    def load(self) -> Dict[str, Any]:
        """
        Carga el manifest desde disco y valida que contenga las claves requeridas.
        Retorna el dict del manifest o lanza FileNotFoundError.
        """
        if not self.manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found: {self.manifest_path}")

        try:
            with open(self.manifest_path, 'r', encoding='utf-8-sig') as f:
                manifest = json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in manifest: {exc}")

        # Validar estructura mínima
        required_keys = ["metadata", "summary", "modules", "lambda_layers"]
        missing = [k for k in required_keys if k not in manifest]
        if missing:
            raise ValueError(f"Manifest missing required keys: {missing}")

        return manifest


# ---------------------------------------------------------------------------
# === ModelAnalyzer ===
# Responsabilidad: analizar modelos SQLAlchemy y detectar funciones SQLite
# ---------------------------------------------------------------------------

class ModelAnalyzer:
    """
    Analiza los archivos de modelos SQLAlchemy para extraer metadatos y detectar
    funciones SQLite no portables a PostgreSQL.
    """

    def __init__(
        self,
        models_dir: Path,
        scan_root: Optional[Path] = None,
        project_root: Optional[Path] = None,
    ) -> None:
        self.models_dir = models_dir
        # Directorio donde se buscan funciones SQLite. Las consultas con
        # func.strftime viven en los routes.py de los blueprints, no en los
        # modelos, por eso main() pasa el directorio app/ completo. Si no se
        # indica, se conserva el comportamiento original (solo models_dir).
        self.scan_root = scan_root if scan_root is not None else models_dir
        self.project_root = (
            project_root if project_root is not None else models_dir.parent.parent
        )
        self.warnings: List[str] = []
        self.models_found: List[str] = []
        self.sqlite_patterns_detected: List[Dict[str, Any]] = []

    def analyze(self) -> Dict[str, Any]:
        """
        Recorre el directorio de modelos (clases db.Model) y el directorio de
        escaneo (funciones SQLite) y devuelve un resumen del análisis.
        """
        if self.models_dir.exists():
            for py_file in sorted(self.models_dir.rglob("*.py")):
                if py_file.name == "__init__.py":
                    continue
                self._analyze_file(py_file)
        else:
            self.warnings.append(f"Models directory not found: {self.models_dir}")

        self._scan_sqlite_usage()

        return {
            "total_models": len(self.models_found),
            "models": self.models_found,
            "sqlite_patterns": self.sqlite_patterns_detected,
            "warnings": self.warnings,
        }

    def _analyze_file(self, py_file: Path) -> None:
        """
        Analiza un archivo Python para detectar clases que heredan de db.Model
        y funciones SQLite en queries.
        """
        try:
            source = py_file.read_text(encoding='utf-8', errors='replace')
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError as exc:
            self.warnings.append(f"SyntaxError in {py_file}: {exc}")
            return

        # Detectar clases que heredan de db.Model
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                if self._inherits_from_model(node):
                    self.models_found.append(node.name)



    @staticmethod
    def _inherits_from_model(class_node: ast.ClassDef) -> bool:
        """
        Verifica si una clase hereda de db.Model.
        """
        for base in class_node.bases:
            if isinstance(base, ast.Attribute) and base.attr == "Model":
                return True
            if isinstance(base, ast.Name) and base.id == "Model":
                return True
        return False

    # ------------------------------------------------------------------
    # Detección de funciones SQLite (AST)
    # ------------------------------------------------------------------

    def _scan_sqlite_usage(self) -> None:
        """
        Recorre scan_root y registra cada uso de funciones SQLite no portables.
        Omite directorios que no son código de aplicación (tests, venv, código
        serverless ya generado).
        """
        if not self.scan_root.exists():
            self.warnings.append(f"Scan directory not found: {self.scan_root}")
            return

        for py_file in sorted(self.scan_root.rglob("*.py")):
            relative_parts = py_file.relative_to(self.scan_root).parts[:-1]
            if any(part in SCAN_EXCLUDED_DIRS for part in relative_parts):
                continue
            try:
                source = py_file.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(source, filename=str(py_file))
            except SyntaxError as exc:
                self.warnings.append(f"SyntaxError in {py_file}: {exc}")
                continue
            self._detect_sqlite_functions(py_file, tree)

    def _detect_sqlite_functions(self, py_file: Path, tree: ast.AST) -> None:
        """
        Registra usos de funciones SQLite mediante análisis AST. Reconoce dos formas:

          1. Llamadas SQLAlchemy ``func.<nombre>(...)`` (también ``db.func.<nombre>``).
             No marca ``fecha.strftime(...)`` de la biblioteca estándar de Python,
             porque ahí el receptor no es ``func``.
          2. SQL crudo: argumentos string de ``text(...)``, ``execute(...)`` o
             ``exec_driver_sql(...)`` que contengan ``<nombre>(``.
        """
        try:
            display_path = str(py_file.relative_to(self.project_root))
        except ValueError:
            display_path = str(py_file)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue

            name = self._sqlalchemy_func_name(node)
            if name in SQLITE_FUNCTIONS_TO_REPLACE:
                self._record(display_path, name, node.lineno, "func")

            if self._callee_name(node) in _RAW_SQL_CALLEES:
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        for match in _SQLITE_RAW_SQL_RE.finditer(arg.value):
                            self._record(
                                display_path, match.group(1).lower(), node.lineno, "raw_sql"
                            )

    @staticmethod
    def _sqlalchemy_func_name(call: ast.Call) -> Optional[str]:
        """Devuelve 'strftime' para func.strftime(...) / db.func.strftime(...); None si no aplica."""
        target = call.func
        if not isinstance(target, ast.Attribute):
            return None
        receiver = target.value
        if isinstance(receiver, ast.Name) and receiver.id == "func":
            return target.attr
        if isinstance(receiver, ast.Attribute) and receiver.attr == "func":
            return target.attr
        return None

    @staticmethod
    def _callee_name(call: ast.Call) -> Optional[str]:
        """Nombre simple del invocable: text(...) → 'text'; db.session.execute(...) → 'execute'."""
        if isinstance(call.func, ast.Name):
            return call.func.id
        if isinstance(call.func, ast.Attribute):
            return call.func.attr
        return None

    def _record(self, file: str, function: str, line: int, kind: str) -> None:
        entry = {
            "file": file.replace("\\", "/"),
            "line": line,
            "function": function,
            "kind": kind,
            "replacement": SQLITE_FUNCTIONS_TO_REPLACE[function],
        }
        if entry not in self.sqlite_patterns_detected:
            self.sqlite_patterns_detected.append(entry)


# ---------------------------------------------------------------------------
# === Validación de opciones y escritura de archivos ===
# Responsabilidad: rechazar antes de escribir nada los valores de --db-name y --vpc-cidr
# que no son un nombre de base de datos ni un CIDR /16 válidos, y escribir los archivos
# generados en UTF-8 sin BOM y con finales de línea LF en cualquier sistema.
# ---------------------------------------------------------------------------

def validate_db_name(value: str) -> str:
    """
    Devuelve `value` si es un nombre de base de datos válido (^[A-Za-z][A-Za-z0-9_]{0,62}$).
    Lanza ValueError si no: el valor se escribe en la plantilla de RDS, de modo que un nombre
    con comillas o saltos de línea dejaría un YAML inválido.
    """
    if not isinstance(value, str) or DB_NAME_PATTERN.fullmatch(value) is None:
        raise ValueError(
            f"--db-name: {value!r} no es un nombre de base de datos válido. Debe empezar por una "
            "letra y contener solo letras, números y guion bajo, hasta 63 caracteres "
            "(^[A-Za-z][A-Za-z0-9_]{0,62}$)."
        )
    return value


def validate_vpc_cidr(value: str) -> str:
    """
    Devuelve `value` si es un CIDR IPv4 /16 en su forma canónica (por ejemplo 10.0.0.0/16).
    Lanza ValueError si no. La plantilla de VPC deriva sus cuatro subredes /24 del CIDR con
    Fn::Cidr, y eso solo está garantizado para un /16 con los bits de host en cero.
    """
    network = None
    try:
        network = ipaddress.ip_network(value, strict=True)
    except (ValueError, TypeError):
        pass
    if (
        not isinstance(network, ipaddress.IPv4Network)
        or network.prefixlen != VPC_CIDR_PREFIX_LENGTH
        or str(network) != value
    ):
        raise ValueError(
            f"--vpc-cidr: {value!r} no es un CIDR IPv4 /16 válido. Debe tener la forma "
            "A.B.0.0/16 (por ejemplo 10.0.0.0/16)."
        )
    return value


def _write_text(path: Path, text: str) -> None:
    """Escribe UTF-8 sin BOM y con finales de línea LF en cualquier sistema."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _template_header() -> str:
    """Comentario inicial de cada plantilla YAML: la advertencia de revisión profesional (R28.4)."""
    return f"# {PROFESSIONAL_REVIEW_WARNING}\n"


# ---------------------------------------------------------------------------
# === VPCTemplateGenerator ===
# Responsabilidad: generar template-vpc.yaml
# ---------------------------------------------------------------------------

# Plantilla AWS SAM (Transform: AWS::Serverless-2016-10-31, R28.1). El CIDR es el parámetro
# VpcCidr (R28.2) y las cuatro subredes /24 se derivan de él con Fn::Cidr: con el CIDR por
# defecto resultan 10.0.1.0/24, 10.0.2.0/24 (públicas), 10.0.11.0/24 y 10.0.12.0/24 (privadas).
# Es una cadena sin formato (r"""): los `\d` de AllowedPattern no son secuencias de escape.
_VPC_TEMPLATE = r"""AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: 'VPC + Networking para migración serverless - Skill 02'

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'
    Description: 'Nombre del ambiente'

  VpcCidr:
    Type: String
    Default: '@VPC_CIDR@'
    Description: 'CIDR /16 de la VPC; las cuatro subredes /24 se derivan de él con Fn::Cidr'
    AllowedPattern: '(\d{1,3}\.){3}\d{1,3}/16'
    ConstraintDescription: 'Un CIDR IPv4 /16, por ejemplo 10.0.0.0/16'

Resources:
  # VPC Principal
  VPC:
    Type: AWS::EC2::VPC
    Properties:
      CidrBlock: !Ref VpcCidr
      EnableDnsHostnames: true
      EnableDnsSupport: true
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-vpc'
        - Key: ManagedBy
          Value: 'Skill-02-Persistence'

  # Internet Gateway
  InternetGateway:
    Type: AWS::EC2::InternetGateway
    Properties:
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-igw'

  AttachGateway:
    Type: AWS::EC2::VPCGatewayAttachment
    Properties:
      VpcId: !Ref VPC
      InternetGatewayId: !Ref InternetGateway

  # Subnets Públicas (para NAT Gateway)
  PublicSubnet1:
    Type: AWS::EC2::Subnet
    Properties:
      VpcId: !Ref VPC
      CidrBlock: !Select [1, !Cidr [!Ref VpcCidr, 16, 8]]
      AvailabilityZone: !Select [0, !GetAZs '']
      MapPublicIpOnLaunch: true
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-public-subnet-1'

  PublicSubnet2:
    Type: AWS::EC2::Subnet
    Properties:
      VpcId: !Ref VPC
      CidrBlock: !Select [2, !Cidr [!Ref VpcCidr, 16, 8]]
      AvailabilityZone: !Select [1, !GetAZs '']
      MapPublicIpOnLaunch: true
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-public-subnet-2'

  # Subnets Privadas (para RDS y Lambdas)
  PrivateSubnet1:
    Type: AWS::EC2::Subnet
    Properties:
      VpcId: !Ref VPC
      CidrBlock: !Select [11, !Cidr [!Ref VpcCidr, 16, 8]]
      AvailabilityZone: !Select [0, !GetAZs '']
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-private-subnet-1'

  PrivateSubnet2:
    Type: AWS::EC2::Subnet
    Properties:
      VpcId: !Ref VPC
      CidrBlock: !Select [12, !Cidr [!Ref VpcCidr, 16, 8]]
      AvailabilityZone: !Select [1, !GetAZs '']
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-private-subnet-2'

  # NAT Gateway (para que Lambdas accedan a internet)
  NATGatewayEIP:
    Type: AWS::EC2::EIP
    DependsOn: AttachGateway
    Properties:
      Domain: vpc

  NATGateway:
    Type: AWS::EC2::NatGateway
    Properties:
      AllocationId: !GetAtt NATGatewayEIP.AllocationId
      SubnetId: !Ref PublicSubnet1
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-nat-gateway'

  # Route Tables
  PublicRouteTable:
    Type: AWS::EC2::RouteTable
    Properties:
      VpcId: !Ref VPC
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-public-rt'

  PublicRoute:
    Type: AWS::EC2::Route
    DependsOn: AttachGateway
    Properties:
      RouteTableId: !Ref PublicRouteTable
      DestinationCidrBlock: 0.0.0.0/0
      GatewayId: !Ref InternetGateway

  PublicSubnet1RouteTableAssociation:
    Type: AWS::EC2::SubnetRouteTableAssociation
    Properties:
      SubnetId: !Ref PublicSubnet1
      RouteTableId: !Ref PublicRouteTable

  PublicSubnet2RouteTableAssociation:
    Type: AWS::EC2::SubnetRouteTableAssociation
    Properties:
      SubnetId: !Ref PublicSubnet2
      RouteTableId: !Ref PublicRouteTable

  PrivateRouteTable:
    Type: AWS::EC2::RouteTable
    Properties:
      VpcId: !Ref VPC
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-private-rt'

  PrivateRoute:
    Type: AWS::EC2::Route
    Properties:
      RouteTableId: !Ref PrivateRouteTable
      DestinationCidrBlock: 0.0.0.0/0
      NatGatewayId: !Ref NATGateway

  PrivateSubnet1RouteTableAssociation:
    Type: AWS::EC2::SubnetRouteTableAssociation
    Properties:
      SubnetId: !Ref PrivateSubnet1
      RouteTableId: !Ref PrivateRouteTable

  PrivateSubnet2RouteTableAssociation:
    Type: AWS::EC2::SubnetRouteTableAssociation
    Properties:
      SubnetId: !Ref PrivateSubnet2
      RouteTableId: !Ref PrivateRouteTable

  # Security Groups
  LambdaSecurityGroup:
    Type: AWS::EC2::SecurityGroup
    Properties:
      GroupDescription: 'Security group para Lambdas'
      VpcId: !Ref VPC
      SecurityGroupEgress:
        - IpProtocol: -1
          CidrIp: 0.0.0.0/0
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-lambda-sg'

  RDSSecurityGroup:
    Type: AWS::EC2::SecurityGroup
    Properties:
      GroupDescription: 'Security group para RDS Aurora'
      VpcId: !Ref VPC
      SecurityGroupIngress:
        - IpProtocol: tcp
          FromPort: 5432
          ToPort: 5432
          SourceSecurityGroupId: !Ref LambdaSecurityGroup
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-rds-sg'

  # Regla de entrada del RDS Proxy hacia el clúster. El RDS Proxy y el clúster Aurora usan este mismo
  # grupo (exportado como <ENTORNO>-RDSSG), así que el grupo debe admitir tráfico desde sí mismo. Va en
  # un recurso aparte porque, escrita dentro del grupo, el grupo dependería de sí mismo. No abre ningún
  # CIDR. La descripción de una regla solo admite ASCII (sin tildes ni eñes).
  RDSSecurityGroupSelfIngress:
    Type: AWS::EC2::SecurityGroupIngress
    Properties:
      GroupId: !Ref RDSSecurityGroup
      IpProtocol: tcp
      FromPort: 5432
      ToPort: 5432
      SourceSecurityGroupId: !Ref RDSSecurityGroup
      Description: 'Permite PostgreSQL (TCP 5432) desde el RDS Proxy hacia el cluster Aurora, que comparten este grupo de seguridad'

Outputs:
  VPCId:
    Description: 'VPC ID'
    Value: !Ref VPC
    Export:
      Name: !Sub '${EnvironmentName}-VPCId'

  PrivateSubnet1Id:
    Description: 'Private Subnet 1 ID'
    Value: !Ref PrivateSubnet1
    Export:
      Name: !Sub '${EnvironmentName}-PrivateSubnet1'

  PrivateSubnet2Id:
    Description: 'Private Subnet 2 ID'
    Value: !Ref PrivateSubnet2
    Export:
      Name: !Sub '${EnvironmentName}-PrivateSubnet2'

  LambdaSecurityGroupId:
    Description: 'Security Group para Lambdas'
    Value: !Ref LambdaSecurityGroup
    Export:
      Name: !Sub '${EnvironmentName}-LambdaSG'

  RDSSecurityGroupId:
    Description: 'Security Group para RDS'
    Value: !Ref RDSSecurityGroup
    Export:
      Name: !Sub '${EnvironmentName}-RDSSG'
"""


class VPCTemplateGenerator:
    """
    Genera el template AWS SAM para VPC + networking (Transform: AWS::Serverless-2016-10-31).
    """

    @staticmethod
    def generate(vpc_cidr: str = DEFAULT_VPC_CIDR) -> str:
        """
        Genera el template YAML para la VPC. `vpc_cidr` es el valor por defecto del parámetro
        VpcCidr (un CIDR /16; ValueError si no lo es).
        """
        validate_vpc_cidr(vpc_cidr)
        return _template_header() + _VPC_TEMPLATE.replace("@VPC_CIDR@", vpc_cidr)


# ---------------------------------------------------------------------------
# === RDSTemplateGenerator ===
# Responsabilidad: generar template-rds.yaml
# ---------------------------------------------------------------------------

# Plantilla AWS SAM (R28.1) para Aurora Serverless v2 y RDS Proxy.
#
# Credenciales (R5.4, MET-3): el stack GENERA el secreto en Secrets Manager con
# GenerateSecretString. El clúster lee usuario y contraseña con referencias dinámicas
# ({{resolve:secretsmanager:...}}) y un SecretTargetAttachment enlaza el secreto con el clúster.
# No hay parámetros de usuario ni de contraseña: ningún valor secreto viaja por parámetros,
# por la línea de comandos ni por archivos, y la plantilla se despliega sin parámetros
# obligatorios. Esta forma (y no un parámetro `NoEcho`) es la que cfn-lint acepta sin avisos
# W1030 y W1011, de modo que `sam validate --lint` termina con código 0.
# El usuario no puede ser `admin`: es una palabra reservada de Aurora PostgreSQL.
#
# El rol del RDS Proxy solo necesita leer el secreto: la política administrada
# `AmazonRDSProxyExecutionRole` que usaba la versión anterior no existe en AWS y habría hecho
# fallar la creación del rol (comprobado con `aws iam get-policy`).
_RDS_TEMPLATE = r"""AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: 'RDS Aurora Serverless v2 + RDS Proxy - Skill 02'

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'
    Description: 'Nombre del ambiente'

  DBName:
    Type: String
    Default: '@DB_NAME@'
    Description: 'Nombre de la base de datos'
    AllowedPattern: '[A-Za-z][A-Za-z0-9_]{0,62}'
    ConstraintDescription: 'Empieza por una letra; solo letras, números y guion bajo (máximo 63 caracteres)'

Resources:
  # Secreto con las credenciales del usuario master. Lo genera el stack (la contraseña no se
  # escribe en ningún archivo ni se pasa como parámetro). Sin signos de puntuación: la
  # contraseña sirve tal cual en una URL de conexión (DATABASE_URL).
  DBSecret:
    Type: AWS::SecretsManager::Secret
    Properties:
      Name: !Sub '${EnvironmentName}-rds-secret'
      Description: 'Credenciales del usuario master de Aurora, generadas por el stack'
      GenerateSecretString:
        SecretStringTemplate: '{"username": "dbadmin"}'
        GenerateStringKey: 'password'
        PasswordLength: 32
        ExcludePunctuation: true

  # DB Subnet Group
  DBSubnetGroup:
    Type: AWS::RDS::DBSubnetGroup
    Properties:
      DBSubnetGroupName: !Sub '${EnvironmentName}-db-subnet-group'
      DBSubnetGroupDescription: 'Subnet group para RDS Aurora'
      SubnetIds:
        - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
        - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-db-subnet-group'

  # Aurora Serverless v2 Cluster
  # EngineVersion: versión menor 15.x vigente al generar el Skill (misma versión mayor que la
  # imagen de PostgreSQL de las pruebas). AWS retira versiones menores con el tiempo: revísala
  # antes de cada despliegue con
  #   aws rds describe-db-engine-versions --engine aurora-postgresql --engine-version @ENGINE_VERSION@
  DBCluster:
    Type: AWS::RDS::DBCluster
    Properties:
      Engine: aurora-postgresql
      EngineMode: provisioned
      EngineVersion: '@ENGINE_VERSION@'
      DatabaseName: !Ref DBName
      MasterUsername: !Sub '{{resolve:secretsmanager:${DBSecret}:SecretString:username}}'
      MasterUserPassword: !Sub '{{resolve:secretsmanager:${DBSecret}:SecretString:password}}'
      DBSubnetGroupName: !Ref DBSubnetGroup
      VpcSecurityGroupIds:
        - Fn::ImportValue: !Sub '${EnvironmentName}-RDSSG'
      ServerlessV2ScalingConfiguration:
        MinCapacity: 0.5
        MaxCapacity: 2
      BackupRetentionPeriod: 7
      PreferredBackupWindow: '03:00-04:00'
      PreferredMaintenanceWindow: 'sun:04:00-sun:05:00'
      StorageEncrypted: true
      EnableHttpEndpoint: false
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-aurora-cluster'

  # Enlaza el secreto con el clúster (agrega host, puerto y motor al JSON del secreto)
  DBSecretAttachment:
    Type: AWS::SecretsManager::SecretTargetAttachment
    Properties:
      SecretId: !Ref DBSecret
      TargetId: !Ref DBCluster
      TargetType: AWS::RDS::DBCluster

  # Aurora Instance (Serverless v2)
  DBInstance1:
    Type: AWS::RDS::DBInstance
    Properties:
      Engine: aurora-postgresql
      DBClusterIdentifier: !Ref DBCluster
      DBInstanceClass: db.serverless
      PubliclyAccessible: false
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-aurora-instance-1'

  # RDS Proxy
  DBProxy:
    Type: AWS::RDS::DBProxy
    Properties:
      DBProxyName: !Sub '${EnvironmentName}-rds-proxy'
      EngineFamily: POSTGRESQL
      Auth:
        - AuthScheme: SECRETS
          SecretArn: !Ref DBSecret
          IAMAuth: DISABLED
      RoleArn: !GetAtt DBProxyRole.Arn
      VpcSubnetIds:
        - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
        - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
      VpcSecurityGroupIds:
        - Fn::ImportValue: !Sub '${EnvironmentName}-RDSSG'
      RequireTLS: true
      IdleClientTimeout: 1800
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-rds-proxy'

  # El destino del proxy se registra cuando el clúster ya tiene su instancia de escritura
  DBProxyTargetGroup:
    Type: AWS::RDS::DBProxyTargetGroup
    DependsOn: DBInstance1
    Properties:
      DBProxyName: !Ref DBProxy
      TargetGroupName: default
      DBClusterIdentifiers:
        - !Ref DBCluster

  # IAM Role para RDS Proxy: solo lee el secreto de credenciales
  DBProxyRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: rds.amazonaws.com
            Action: 'sts:AssumeRole'
      Policies:
        - PolicyName: DBProxySecretsAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action:
                  - 'secretsmanager:GetSecretValue'
                Resource: !Ref DBSecret

Outputs:
  DBClusterEndpoint:
    Description: 'Aurora Cluster Endpoint'
    Value: !GetAtt DBCluster.Endpoint.Address
    Export:
      Name: !Sub '${EnvironmentName}-DBClusterEndpoint'

  DBProxyEndpoint:
    Description: 'RDS Proxy Endpoint (usar este en Lambdas)'
    Value: !GetAtt DBProxy.Endpoint
    Export:
      Name: !Sub '${EnvironmentName}-DBProxyEndpoint'

  DBSecretArn:
    Description: 'ARN del Secret con credenciales'
    Value: !Ref DBSecret
    Export:
      Name: !Sub '${EnvironmentName}-DBSecretArn'

  DBName:
    Description: 'Nombre de la base de datos'
    Value: !Ref DBName
    Export:
      Name: !Sub '${EnvironmentName}-DBName'
"""


class RDSTemplateGenerator:
    """
    Genera el template AWS SAM para RDS Aurora Serverless v2 + RDS Proxy.
    """

    @staticmethod
    def generate(db_name: str = DEFAULT_DB_NAME) -> str:
        """
        Genera el template YAML para RDS Aurora + RDS Proxy. `db_name` es el valor por defecto
        del parámetro DBName (ValueError si no es un nombre de base de datos válido).
        """
        validate_db_name(db_name)
        return _template_header() + (
            _RDS_TEMPLATE
            .replace("@DB_NAME@", db_name)
            .replace("@ENGINE_VERSION@", AURORA_ENGINE_VERSION)
        )


# ---------------------------------------------------------------------------
# === SSMTemplateGenerator ===
# Responsabilidad: generar template-ssm.yaml
# ---------------------------------------------------------------------------

# Parámetros de SSM Parameter Store con la configuración de conexión (R5.1, R5.4). Los valores
# son SOLO referencias: importan las exportaciones del stack de template-rds.yaml (punto de
# enlace del RDS Proxy, nombre de la base y ARN del secreto) y el puerto estándar de PostgreSQL.
# Ningún valor secreto se escribe aquí: el secreto se lee de Secrets Manager con su ARN.
_SSM_TEMPLATE = r"""AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: 'Parámetros de SSM Parameter Store con la conexión a la base de datos - Skill 02'

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'
    Description: 'Nombre del ambiente (el mismo de template-vpc.yaml y template-rds.yaml)'

Resources:
  DBProxyEndpointParameter:
    Type: AWS::SSM::Parameter
    Properties:
      Name: !Sub '/${EnvironmentName}/db/proxy-endpoint'
      Type: String
      Description: 'Punto de enlace del RDS Proxy (usar este en las Lambdas)'
      Value:
        Fn::ImportValue: !Sub '${EnvironmentName}-DBProxyEndpoint'

  DBNameParameter:
    Type: AWS::SSM::Parameter
    Properties:
      Name: !Sub '/${EnvironmentName}/db/name'
      Type: String
      Description: 'Nombre de la base de datos'
      Value:
        Fn::ImportValue: !Sub '${EnvironmentName}-DBName'

  DBSecretArnParameter:
    Type: AWS::SSM::Parameter
    Properties:
      Name: !Sub '/${EnvironmentName}/db/secret-arn'
      Type: String
      Description: 'ARN del secreto de Secrets Manager con las credenciales (referencia; no contiene la contraseña)'
      Value:
        Fn::ImportValue: !Sub '${EnvironmentName}-DBSecretArn'

  DBPortParameter:
    Type: AWS::SSM::Parameter
    Properties:
      Name: !Sub '/${EnvironmentName}/db/port'
      Type: String
      Description: 'Puerto de PostgreSQL'
      Value: '5432'
"""


class SSMTemplateGenerator:
    """
    Genera el template AWS SAM con los parámetros de SSM Parameter Store de la conexión.
    """

    @staticmethod
    def generate() -> str:
        """
        Genera el template YAML con /${EnvironmentName}/db/proxy-endpoint, /db/name, /db/secret-arn
        y /db/port. Solo referencias: ningún valor secreto.
        """
        return _template_header() + _SSM_TEMPLATE


# ---------------------------------------------------------------------------
# === Main Orchestrator ===
# ---------------------------------------------------------------------------

def main():
    """
    Punto de entrada principal del script.
    """
    parser = argparse.ArgumentParser(
        description="Skill 02: Genera infraestructura de persistencia serverless"
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="Ruta al migration-manifest.json (generado por Skill 01)"
    )
    parser.add_argument(
        "--monolith",
        type=Path,
        required=True,
        help="Ruta al directorio raíz del monolito Flask"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directorio de salida (default: {DEFAULT_OUTPUT_DIR})"
    )
    parser.add_argument(
        "--db-name",
        type=str,
        default=DEFAULT_DB_NAME,
        help=(
            f"Nombre de la base de datos (default: {DEFAULT_DB_NAME}); empieza por una letra y "
            "solo lleva letras, números y guion bajo, hasta 63 caracteres"
        )
    )
    parser.add_argument(
        "--vpc-cidr",
        type=str,
        default=DEFAULT_VPC_CIDR,
        help=(
            f"CIDR /16 para la VPC (default: {DEFAULT_VPC_CIDR}); las subredes se derivan de él "
            "en la plantilla"
        )
    )

    args = parser.parse_args()

    # Validar las opciones que se escriben en las plantillas antes de leer o escribir nada: un
    # valor inválido no se ignora ni deja un YAML roto con código 0, termina con código 4.
    try:
        validate_db_name(args.db_name)
        validate_vpc_cidr(args.vpc_cidr)
    except ValueError as exc:
        print(f"❌ Error: {exc}", file=sys.stderr)
        sys.exit(4)

    # Validar que manifest existe
    if not args.manifest.exists():
        print(f"❌ Error: Manifest not found: {args.manifest}", file=sys.stderr)
        print(f"   Ejecuta primero el Skill 01 (Analizador de Monolito)", file=sys.stderr)
        sys.exit(1)

    # Validar que monolith existe
    if not args.monolith.exists():
        print(f"❌ Error: Monolith directory not found: {args.monolith}", file=sys.stderr)
        sys.exit(2)

    # Cargar manifest
    print(f"📖 Cargando manifest desde: {args.manifest}")
    loader = ManifestLoader(args.manifest)
    try:
        manifest = loader.load()
        print(f"✅ Manifest cargado exitosamente")
        print(f"   Total endpoints: {manifest['metadata']['total_endpoints']}")
    except Exception as exc:
        print(f"❌ Error cargando manifest: {exc}", file=sys.stderr)
        sys.exit(1)

    # Analizar modelos
    models_dir = args.monolith / "app" / "models"
    print(f"\n🔍 Analizando modelos en: {models_dir}")
    # Las funciones SQLite se buscan en todo app/ (models, blueprints, utils),
    # no solo en los modelos: func.strftime vive en los routes.py.
    scan_root = args.monolith / "app"
    analyzer = ModelAnalyzer(
        models_dir,
        scan_root=scan_root if scan_root.exists() else args.monolith,
        project_root=args.monolith,
    )
    model_analysis = analyzer.analyze()
    print(f"✅ Modelos encontrados: {model_analysis['total_models']}")
    if model_analysis['sqlite_patterns']:
        print(f"⚠️  Patrones SQLite detectados: {len(model_analysis['sqlite_patterns'])}")
        for pattern in model_analysis['sqlite_patterns']:
            print(
                f"   - {pattern['file']}:{pattern['line']}: "
                f"{pattern['function']}() → {_format_replacement(pattern['replacement'])}"
            )
    for warning in model_analysis['warnings']:
        print(f"⚠️  {warning}")

    # Entorno Alembic (C02.3, D-15): se renderiza a partir de las especificaciones de modelos antes de
    # escribir nada. Un ciclo de claves foráneas entre tablas detiene la generación (código 3) y no deja
    # ningún archivo escrito. No abre conexiones ni ejecuta Alembic.
    adapter = ModelAdapter(models_dir, project_root=args.monolith)
    adapter.adapt()
    scaffolder = AlembicScaffolder(adapter.specs)
    try:
        alembic_environment = scaffolder.render()
    except ForeignKeyCycleError as exc:
        print(f"❌ Error: {exc}", file=sys.stderr)
        sys.exit(3)

    # Crear directorio de salida
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n📁 Directorio de salida: {output_dir.resolve()}")

    # Generar templates
    print(f"\n🏗️  Generando templates de infraestructura...")

    # Los archivos generados se escriben en UTF-8 sin BOM y con finales de línea LF.

    # 1. VPC Template
    vpc_template = VPCTemplateGenerator.generate(args.vpc_cidr)
    vpc_path = output_dir / "template-vpc.yaml"
    _write_text(vpc_path, vpc_template)
    print(f"   ✅ {vpc_path.name}")

    # 2. RDS Template
    rds_template = RDSTemplateGenerator.generate(args.db_name)
    rds_path = output_dir / "template-rds.yaml"
    _write_text(rds_path, rds_template)
    print(f"   ✅ {rds_path.name}")

    # 3. SSM Template: parámetros con la conexión (solo referencias a las exportaciones del stack RDS)
    ssm_template = SSMTemplateGenerator.generate()
    ssm_path = output_dir / "template-ssm.yaml"
    _write_text(ssm_path, ssm_template)
    print(f"   ✅ {ssm_path.name}")

    # 3b. Deployment Guide
    guide_content = generate_deployment_guide(args.db_name, args.vpc_cidr, model_analysis)
    guide_path = output_dir / "DEPLOYMENT_GUIDE.md"
    _write_text(guide_path, guide_content)
    print(f"   ✅ {guide_path.name}")

    # 4. Modelos adaptados (C02.1, D-15): db-layer/models/ y db-layer/connection.py.
    #    Solo lee el monolito. Un archivo que no se puede adaptar no detiene la generación:
    #    queda listado en adaptation_warnings.
    db_layer_files = adapter.write_package(output_dir)
    print(f"   ✅ db-layer/ ({len(db_layer_files)} archivos)")
    for warning in adapter.adaptation_warnings:
        print(f"⚠️  {warning['file']}:{warning['line']}: [{warning['rule']}] {warning['message']}")

    # 4b. Entorno Alembic (C02.3): alembic.ini, env.py, script.py.mako y la revisión inicial estática.
    alembic_files = scaffolder.write(output_dir, alembic_environment)
    print(f"   ✅ alembic/ ({len(alembic_files)} archivos)")
    for warning in scaffolder.warnings:
        print(f"⚠️  {warning['file']}:{warning['line']}: [{warning['rule']}] {warning['message']}")

    # 5. Informe de portabilidad SQL (C02.2, D-12): archivo, línea y función de cada uso, los
    #    formatos resueltos de func.strftime con su expresión PostgreSQL, y `adaptation_warnings`.
    #    Solo lee el monolito: el Skill recomienda el reemplazo y no reescribe su código (ALC-X).
    portability = SqlPortabilityReporter(args.monolith)
    report = portability.build_report(
        models_detected=model_analysis["total_models"],
        patterns=model_analysis["sqlite_patterns"],
        adaptation_warnings=adapter.adaptation_warnings,
    )
    report_path = portability.write_report(output_dir, report)
    print(f"   ✅ {report_path.name}")
    for pattern in report["patterns"]:
        if pattern.get("manual_review"):
            print(
                f"⚠️  {pattern['file']}:{pattern['line']}: {pattern['function']}() requiere "
                f"revisión manual ({pattern['manual_review_reason']})"
            )

    # Summary
    print(f"\n✨ Generación completada exitosamente!")
    print(f"\n📦 Archivos generados:")
    print(f"   - template-vpc.yaml    (VPC + networking)")
    print(f"   - template-rds.yaml    (Aurora Serverless v2 + RDS Proxy)")
    print(f"   - template-ssm.yaml    (parámetros de SSM con la conexión)")
    print(f"   - DEPLOYMENT_GUIDE.md  (guía de despliegue)")
    print(f"   - db-layer/            (modelos adaptados y conexión)")
    print(f"   - alembic/             (entorno Alembic con la revisión inicial)")
    print(f"   - sql-portability-report.json")
    print(f"\n🚀 Siguiente paso:")
    print(f"   cd {output_dir}")
    print(f"   # Revisar templates y seguir DEPLOYMENT_GUIDE.md")

    sys.exit(0)


def _render_sqlite_section(patterns: List[Dict[str, Any]]) -> str:
    """Tabla Markdown con los usos de funciones SQLite detectados (o mensaje de ausencia)."""
    if not patterns:
        return "\n✅ No se detectaron funciones SQLite incompatibles con PostgreSQL.\n"
    lines = [
        "",
        "Los siguientes usos de funciones SQLite NO son compatibles con PostgreSQL:",
        "",
        "| Archivo | Línea | Función SQLite | Reemplazo PostgreSQL |",
        "|---------|-------|----------------|----------------------|",
    ]
    for p in patterns:
        lines.append(
            f"| `{p['file']}` | {p['line']} | `{p['function']}()` | "
            f"`{_format_replacement(p['replacement'])}` |"
        )
    lines.append("")
    if any(p["function"] == "strftime" for p in patterns):
        lines.append(
            "**Nota:** los códigos de formato también cambian. `strftime('%Y-%m', col)` "
            "equivale a `to_char(col, 'YYYY-MM')`."
        )
        lines.append("")
    lines.append(
        "**Acción requerida:** reescribe estas consultas antes de conectar la aplicación "
        "a Aurora PostgreSQL. El Skill solo las reporta; no modifica el código de la aplicación."
    )
    return "\n".join(lines) + "\n"


# Guía de despliegue (R7.5, R28.2 a R28.5, ALC-X). Cadenas sin formato (r"""): los `\` de las
# continuaciones de línea de bash no son secuencias de escape. Los marcadores @NOMBRE@ los
# sustituye `generate_deployment_guide`.
#
# Región y entorno son variables de los comandos (`$AWS_REGION`, `$ENVIRONMENT`) y nunca valores
# fijos (R28.2). El secreto de la base lo genera el stack de RDS: la guía no pide contraseñas. El
# Skill no mueve datos de producción: el procedimiento de datos es una recomendación manual.
_GUIDE_HEAD = r"""# Deployment Guide — Skill 02: Migrador de Persistencia

Fecha de generación: @GENERATED_AT@  
**Base de datos:** @DB_NAME@  
**VPC CIDR:** @VPC_CIDR@  
**Skill Version:** @SKILL_VERSION@

> @PROFESSIONAL_REVIEW_WARNING@
>
> @PROPRIETARY_DEPENDENCY_NOTE@

---

## 📋 Resumen

Este directorio contiene la infraestructura de persistencia serverless para tu aplicación Flask migrada:

- **VPC** (`template-vpc.yaml`): subnets públicas y privadas, NAT Gateway y security groups
- **Aurora Serverless v2** (PostgreSQL 15) y **RDS Proxy** (`template-rds.yaml`): connection pooling desde Lambdas
- **Secrets Manager**: el stack de RDS genera el secreto con las credenciales; ninguna contraseña se escribe en archivos ni se pasa como parámetro
- **Parámetros de SSM Parameter Store** (`template-ssm.yaml`): punto de enlace del RDS Proxy, nombre de la base, ARN del secreto y puerto (solo referencias)
- **Entorno Alembic** (`alembic/`): revisión inicial que crea las tablas de los modelos
- **Modelos adaptados** (`db-layer/`): copias de los modelos en SQLAlchemy puro (sin Flask) y `connection.py`
- **Informe de portabilidad SQL** (`sql-portability-report.json`)

**Modelos migrados:** @TOTAL_MODELS@  
**Patrones SQLite detectados:** @SQLITE_PATTERNS@

El Skill solo genera archivos: no abre conexiones, no ejecuta Alembic, no despliega nada y no mueve datos.

---

## 🚀 Pasos de Despliegue

El orden importa: cada plantilla importa exportaciones de la anterior. Despliega en este orden y elimina en el inverso (ver «Limpieza»).

| Paso | Plantilla | Parámetros (todos con valor por defecto) | Exporta o crea |
|------|-----------|------------------------------------------|----------------|
| 1 | `template-vpc.yaml` | `EnvironmentName`, `VpcCidr` | `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG`, `-RDSSG` |
| 2 | `template-rds.yaml` | `EnvironmentName`, `DBName` | `<ENTORNO>-DBClusterEndpoint`, `-DBProxyEndpoint`, `-DBSecretArn`, `-DBName` |
| 3 | `template-ssm.yaml` | `EnvironmentName` | parámetros `/<ENTORNO>/db/proxy-endpoint`, `/db/name`, `/db/secret-arn` y `/db/port` |
| 4 | `alembic/` | `DATABASE_URL` (variable de entorno) | tablas de los modelos (ver «Esquema de la base de datos») |

### Antes de empezar

Los comandos usan sintaxis bash. Define la región y el nombre del entorno una sola vez; usa el mismo `EnvironmentName` en las tres plantillas y en las de los demás Skills:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
```

Necesitas credenciales de AWS con permiso para crear los recursos de las tres plantillas (EC2 y VPC, RDS, Secrets Manager, IAM y SSM). En PowerShell, reemplaza `\` por el acento grave y `$VAR` por `$env:VAR`.

### Paso 1: Desplegar la VPC (primero)

```bash
aws cloudformation deploy \
  --template-file template-vpc.yaml \
  --stack-name "$ENVIRONMENT-vpc" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" VpcCidr=@VPC_CIDR@ \
  --region "$AWS_REGION"
```

`VpcCidr` debe ser un CIDR /16: las cuatro subnets se derivan de él.

**Tiempo estimado:** 3-5 minutos

**Validar:** el stack debe quedar en `CREATE_COMPLETE`:
```bash
aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-vpc" \
  --query "Stacks[0].StackStatus" \
  --output text \
  --region "$AWS_REGION"
```

### Paso 2: Desplegar Aurora y el RDS Proxy (después de la VPC)

El stack **genera** el secreto de credenciales en Secrets Manager (usuario `dbadmin` y una contraseña aleatoria de 32 caracteres). No hay parámetros de usuario ni de contraseña: no escribas ninguna contraseña en la línea de comandos.

```bash
aws cloudformation deploy \
  --template-file template-rds.yaml \
  --stack-name "$ENVIRONMENT-rds" \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" DBName=@DB_NAME@ \
  --region "$AWS_REGION"
```

**Tiempo estimado:** 10-15 minutos

**Versión del motor:** `template-rds.yaml` fija `EngineVersion: '@ENGINE_VERSION@'` (Aurora PostgreSQL 15). AWS retira versiones menores con el tiempo: antes de desplegar, comprueba que sigue vigente. Si el comando no devuelve nada, elige una versión 15.x de la lista y cámbiala en la plantilla:
```bash
aws rds describe-db-engine-versions \
  --engine aurora-postgresql \
  --engine-version @ENGINE_VERSION@ \
  --query "DBEngineVersions[].EngineVersion" \
  --region "$AWS_REGION"

aws rds describe-db-engine-versions \
  --engine aurora-postgresql \
  --query "DBEngineVersions[?starts_with(EngineVersion, '15.')].EngineVersion" \
  --region "$AWS_REGION"
```

**Validar:** el stack debe quedar en `CREATE_COMPLETE`:
```bash
aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].StackStatus" \
  --output text \
  --region "$AWS_REGION"
```

### Paso 3: Desplegar los parámetros de SSM (después de RDS)

`template-ssm.yaml` importa las exportaciones del stack de RDS y crea cuatro parámetros: solo referencias (punto de enlace, nombre de la base, ARN del secreto y puerto), nunca la contraseña.

```bash
aws cloudformation deploy \
  --template-file template-ssm.yaml \
  --stack-name "$ENVIRONMENT-ssm" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" \
  --region "$AWS_REGION"
```

**Validar:** los cuatro parámetros existen:
```bash
aws ssm get-parameters-by-path \
  --path "/$ENVIRONMENT/db" \
  --query "Parameters[].Name" \
  --output text \
  --region "$AWS_REGION"
```

### Paso 4: Obtener los puntos de enlace

```bash
# RDS Proxy Endpoint (USAR ESTE en Lambdas)
export DB_PROXY_ENDPOINT=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].Outputs[?OutputKey=='DBProxyEndpoint'].OutputValue" \
  --output text)

# ARN del secreto con las credenciales
export DB_SECRET_ARN=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].Outputs[?OutputKey=='DBSecretArn'].OutputValue" \
  --output text)

# Aurora Cluster Endpoint (conexión directa, no recomendada desde Lambda)
export DB_CLUSTER_ENDPOINT=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].Outputs[?OutputKey=='DBClusterEndpoint'].OutputValue" \
  --output text)
```

El siguiente paso del orden de despliegue, crear las tablas con Alembic, se describe en el capítulo «Esquema de la base de datos».

---

## 🗄️ Esquema de la base de datos (Alembic)

El directorio `alembic/` contiene la revisión inicial (`versions/0001_initial.py`), que crea las tablas de los modelos con sus claves primarias y foráneas, y su reversión. Solo crea y elimina tablas: no copia datos.

**Desde dónde se ejecuta.** El RDS Proxy y el clúster están en subnets privadas de la VPC y no son accesibles desde Internet. Ejecuta Alembic desde un equipo con acceso a la VPC de la base de datos: una instancia EC2 en la VPC (bastión), una conexión VPN o Direct Connect, o una sesión de AWS Systems Manager Session Manager con reenvío de puertos. El Skill no crea el bastión ni la VPN. Ese equipo debe poder llegar al puerto 5432: el security group de la base (`<ENTORNO>-RDSSG`) solo admite el tráfico del security group de las Lambdas (`<ENTORNO>-LambdaSG`), de modo que asigna ese grupo al bastión o añade una regla de entrada propia.

En ese equipo, instala las dependencias y define `DATABASE_URL`, que apunta al punto de enlace del RDS Proxy (o al del clúster, `$DB_CLUSTER_ENDPOINT`). La contraseña la genera el stack de RDS: léela de Secrets Manager (requiere `jq` y el permiso `secretsmanager:GetSecretValue` sobre el secreto) y no la escribas en el historial del terminal:

```bash
pip install alembic psycopg2-binary "SQLAlchemy>=2.0"

DB_SECRET=$(aws secretsmanager get-secret-value \
  --region "$AWS_REGION" \
  --secret-id "$DB_SECRET_ARN" \
  --query SecretString \
  --output text)
export DATABASE_URL="postgresql://$(echo "$DB_SECRET" | jq -r .username):$(echo "$DB_SECRET" | jq -r .password)@$DB_PROXY_ENDPOINT:5432/@DB_NAME@?sslmode=require"
```

Si abres una terminal nueva, repite el Paso 4 para recuperar `$DB_PROXY_ENDPOINT` y `$DB_SECRET_ARN`. El RDS Proxy exige TLS (`sslmode=require`).

**Aplicar la revisión inicial** (desde el directorio de esta guía):

```bash
alembic -c alembic/alembic.ini upgrade head
```

**Revertir la última revisión**, en línea (elimina las tablas que creó y los datos que contengan: haz una copia antes):

```bash
alembic -c alembic/alembic.ini downgrade -1
```

**Vista previa del SQL, sin conexión.** Con `--sql` Alembic imprime el SQL sin conectarse a ninguna base y sin leer `DATABASE_URL`, así que se puede ejecutar en cualquier equipo. En este modo `downgrade` exige un rango (`head:base`); `-1` solo funciona en línea.

Vista previa del SQL de la creación del esquema (sin conexión):

```bash
alembic -c alembic/alembic.ini upgrade head --sql
```

Vista previa del SQL de la reversión completa (sin conexión):

```bash
alembic -c alembic/alembic.ini downgrade head:base --sql
```

---

## 🔧 Configuración de Lambdas

### Variables de entorno requeridas

Cada Lambda que acceda a la base de datos debe tener estas variables (`db-layer/connection.py` las lee). Los valores salen de las exportaciones del stack de RDS; los mismos valores están en los parámetros de SSM del Paso 3:

```yaml
Environment:
  Variables:
    DB_PROXY_ENDPOINT:
      Fn::ImportValue: !Sub '${EnvironmentName}-DBProxyEndpoint'
    DB_NAME:
      Fn::ImportValue: !Sub '${EnvironmentName}-DBName'
    DB_SECRET_ARN:
      Fn::ImportValue: !Sub '${EnvironmentName}-DBSecretArn'
    DB_PORT: '5432'
```

### VPC Configuration

Las Lambdas DEBEN desplegarse en las subnets privadas de la VPC:

```yaml
VpcConfig:
  SecurityGroupIds:
    - Fn::ImportValue: !Sub '${EnvironmentName}-LambdaSG'
  SubnetIds:
    - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
    - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
```

### IAM Policy requerida

El RDS Proxy se crea con `IAMAuth: DISABLED`: las credenciales llegan por Secrets Manager y la política no concede `rds-db:connect`. El permiso de lectura se limita al ARN del secreto; las acciones de interfaces de red no admiten permisos a nivel de recurso, por eso conservan `Resource: '*'`.

```yaml
Policies:
  - Statement:
      - Effect: Allow
        Action:
          - secretsmanager:GetSecretValue
        Resource:
          Fn::ImportValue: !Sub '${EnvironmentName}-DBSecretArn'
      - Effect: Allow
        Action:
          - ec2:CreateNetworkInterface
          - ec2:DescribeNetworkInterfaces
          - ec2:DeleteNetworkInterface
        Resource: '*'
```

---

## 💾 Migración de Datos

**El Skill no mueve datos de producción.** Genera el esquema (Alembic) y el informe de portabilidad, pero no lee tu base SQLite ni copia filas a Aurora. Los procedimientos siguientes son una recomendación manual para el desarrollador: los ejecutas tú, con tus propias herramientas y bajo tu responsabilidad.

### Opción A: Export/Import manual (recomendada para datos de desarrollo)

1. **Exportar datos de SQLite:**
```bash
sqlite3 <RUTA_A_TU_BASE_SQLITE> .dump > dump.sql
```

2. **Editar dump.sql:** reemplazar la sintaxis SQLite por PostgreSQL. Crea primero las tablas con Alembic (capítulo anterior) y deja en `dump.sql` solo los `INSERT`.

3. **Importar a Aurora**, desde un equipo con acceso a la VPC y con `DATABASE_URL` definida como en el capítulo anterior:
```bash
psql "$DATABASE_URL" -f dump.sql
```

### Opción B: ETL programático (recomendada para producción)

Crear un script Python que:
1. Lee de SQLite con SQLAlchemy
2. Escribe en PostgreSQL con SQLAlchemy (puedes usar los modelos de `db-layer/models/`)
3. Maneja conversiones de tipos y funciones

---

## 🧪 Testing de Conexión

### Test desde un equipo con acceso a la VPC

```python
import json
import boto3
import psycopg2

def get_db_credentials():
    secrets_client = boto3.client('secretsmanager')
    secret_arn = "<DBSecretArn>"
    response = secrets_client.get_secret_value(SecretId=secret_arn)
    return json.loads(response['SecretString'])

def test_connection():
    creds = get_db_credentials()
    conn = psycopg2.connect(
        host="<DBProxyEndpoint>",
        port=5432,
        database="@DB_NAME@",
        user=creds['username'],
        password=creds['password'],
        sslmode="require"
    )
    cur = conn.cursor()
    cur.execute("SELECT version();")
    print(cur.fetchone())
    conn.close()

if __name__ == "__main__":
    test_connection()
```

---

## 💰 Estimación de Costos

Precios de lista aproximados, en dólares de EE. UU. Varían por región: verifica los de la tuya antes de desplegar.

### Costos fijos mensuales
- **NAT Gateway:** ~$0.045/hora × 730 horas = **~$33/mes**
- **NAT Gateway data:** ~$0.045/GB procesado

### Costos variables (pago por uso)
- **RDS Proxy:** sobre Aurora Serverless v2 se factura por ACU-hora consumida por la base, en incrementos de 1 segundo y con un mínimo de facturación de 10 minutos tras crear, iniciar o modificar el proxy. Según fuentes secundarias, el proxy se factura como mínimo por 8 ACU. No se da una cifra mensual: confirma la tarifa y ese mínimo en la [página oficial de precios de RDS Proxy](https://aws.amazon.com/rds/proxy/pricing/) y en la calculadora de precios de AWS antes de desplegar. Como esta guía crea un entorno de prueba, elimina la infraestructura al terminar (capítulo «Limpieza»).
- **Aurora Serverless v2:** ~$0.12/ACU-hora (0.5-2 ACU configurados)
  - Mínimo (~0.5 ACU 24/7): ~$44/mes
  - Promedio (~1 ACU): ~$88/mes
  - Pico (~2 ACU): ~$175/mes
- **Storage:** $0.10/GB-mes
- **Backup storage:** $0.021/GB-mes

**Total estimado:** no se da una cifra. Depende de la región, del consumo de ACU de la base y de la facturación del RDS Proxy descrita arriba; calcúlalo con la calculadora de precios de AWS.

---

## 🧹 Limpieza

Los recursos de esta guía generan costos mientras existen (NAT Gateway, Aurora, RDS Proxy). Para eliminarlos, borra los stacks en el orden inverso al de despliegue; cada stack debe terminar antes de borrar el siguiente. El stack de RDS elimina también el secreto de credenciales. Si Secrets Manager lo deja programado para eliminación (ventana de recuperación) y vuelves a desplegar con el mismo `EnvironmentName`, la creación puede fallar porque el nombre `<ENTORNO>-rds-secret` sigue reservado: elimina el secreto de inmediato con `aws secretsmanager delete-secret --secret-id "$ENVIRONMENT-rds-secret" --force-delete-without-recovery --region "$AWS_REGION"` o usa otro `EnvironmentName`.

```bash
aws cloudformation delete-stack --stack-name "$ENVIRONMENT-ssm" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-ssm" --region "$AWS_REGION"

aws cloudformation delete-stack --stack-name "$ENVIRONMENT-rds" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-rds" --region "$AWS_REGION"

aws cloudformation delete-stack --stack-name "$ENVIRONMENT-vpc" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-vpc" --region "$AWS_REGION"
```

---

## 🛠️ Troubleshooting

### Lambda no puede conectar a RDS

**Síntomas:** `Timeout` o `Connection refused`

**Causas comunes:**
1. Lambda no está en subnets privadas de la VPC
2. Security group de Lambda no tiene egress en puerto 5432
3. Security group de RDS no permite ingress desde SG de Lambda

**Solución:**
```bash
# Verificar configuración VPC de Lambda
aws lambda get-function-configuration --function-name <nombre> --query VpcConfig

# Verificar security groups
aws ec2 describe-security-groups --group-ids <LambdaSG>
aws ec2 describe-security-groups --group-ids <RDSSG>
```

### Alembic no conecta (timeout)

**Causa:** el equipo desde el que ejecutas Alembic no tiene acceso a la VPC de la base de datos, o el security group de la base no admite su tráfico en el puerto 5432.

**Solución:** ejecuta Alembic desde un bastión, una VPN o una sesión de Session Manager dentro de la VPC (capítulo «Esquema de la base de datos») y comprueba la regla de entrada del security group de la base.

### Error "too many connections"

**Causa:** Lambdas están abriendo conexiones sin cerrarlas

**Solución:**
- Usa RDS Proxy (ya configurado)
- Asegúrate de cerrar conexiones en finally blocks
- Configura `max_overflow=0` en SQLAlchemy Engine

### Cold start alto (>3 segundos)

**Causa:** Lambda cargando dependencias + estableciendo conexión DB

**Solución:**
- Usa Provisioned Concurrency (costo adicional)
- Mantén conexiones DB warm con keepalive queries
- Considera connection pooling en la Lambda (no en el handler)

---

## ⚠️ Patrones SQLite Detectados

"""

_GUIDE_TAIL = r"""

---

## 📚 Referencias

- [Aurora Serverless v2 Pricing](https://aws.amazon.com/rds/aurora/pricing/)
- [RDS Proxy Best Practices](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-planning.html)
- [Lambda VPC Configuration](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc.html)
- [PostgreSQL vs SQLite Functions](https://www.postgresql.org/docs/current/functions.html)

---

**Generado por:** Skill 02 — Migrador de Persistencia  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali
"""


def generate_deployment_guide(db_name: str, vpc_cidr: str, model_analysis: Dict) -> str:
    """
    Genera la guía de despliegue en Markdown.

    La única línea que depende del reloj es la que empieza por `Fecha de generación:` (D-16): dos
    ejecuciones con las mismas opciones dan la misma guía salvo esa línea.
    """
    validate_db_name(db_name)
    validate_vpc_cidr(vpc_cidr)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    replacements = {
        "@GENERATED_AT@": generated_at,
        "@DB_NAME@": db_name,
        "@VPC_CIDR@": vpc_cidr,
        "@SKILL_VERSION@": SKILL_VERSION,
        "@ENGINE_VERSION@": AURORA_ENGINE_VERSION,
        "@TOTAL_MODELS@": str(model_analysis['total_models']),
        "@SQLITE_PATTERNS@": str(len(model_analysis['sqlite_patterns'])),
        "@PROFESSIONAL_REVIEW_WARNING@": PROFESSIONAL_REVIEW_WARNING,
        "@PROPRIETARY_DEPENDENCY_NOTE@": PROPRIETARY_DEPENDENCY_NOTE,
    }

    def fill(text: str) -> str:
        for marker, value in replacements.items():
            text = text.replace(marker, value)
        return text

    guide = fill(_GUIDE_HEAD)
    guide += _render_sqlite_section(model_analysis['sqlite_patterns'])
    guide += fill(_GUIDE_TAIL)
    return guide


if __name__ == "__main__":
    main()
