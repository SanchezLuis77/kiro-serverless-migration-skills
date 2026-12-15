"""
compute_templates.py — Skill 03 (C03.4): IaC de Fargate y App Runner.

Módulo hermano de `generate_strangler.py` (D-3): `main` lo importa por la ruta del propio script y lo
invoca solo si el manifiesto tiene endpoints con ese destino (R12.1 a R12.3).

    ComputeTemplateBuilder.targets(manifest)        destinos presentes en el manifiesto (`fargate`, `app_runner`)
    ComputeTemplateBuilder.fargate(manifest)        texto de `compute/template-fargate.yaml`
    ComputeTemplateBuilder.app_runner(manifest)     texto de `compute/template-app-runner.yaml`
    ComputeTemplateBuilder.omitted_notice(manifest) aviso de omisión (consola y guía) o '' si hay algún destino

Los métodos son funciones puras: el mismo manifiesto da el mismo texto (UTF-8, saltos de línea LF, sin BOM y
sin fecha). Quien escribe el archivo debe hacerlo con `newline="\\n"` para que Windows no convierta los saltos.

Qué genera (design.md, «Skill 03», y las decisiones del orquestador de la tarea 10.18):

  Fargate (R12.1)
    Clúster ECS, definición de tarea (Fargate, `awsvpc`, imagen y puerto como parámetros), servicio Fargate, grupo de
    logs y grupo de destino. Subredes (`PrivateSubnet1`, `PrivateSubnet2`), grupo de seguridad (`LambdaSG`) y VPC
    (`VPCId`) son parámetros que se llaman como las salidas de `template-vpc.yaml` del Skill 02, sin el prefijo del
    entorno. ECS rechaza en el despliegue un servicio que referencia un grupo de destino no asociado a un balanceador,
    así que la plantilla incluye un NLB interno propio y mínimo (balanceador, listener TCP y grupo de destino) y exporta
    su DNS y su ARN para un VPC Link futuro. El grupo de seguridad `LambdaSG` no admite tráfico de entrada, de modo que
    el servicio lleva además un grupo de seguridad propio que admite solo el puerto del contenedor desde el CIDR de la VPC.

  App Runner (R12.2)
    `AWS::AppRunner::Service` con su `AWS::AppRunner::ObservabilityConfiguration` (trazado X-Ray) y un
    `AWS::AppRunner::VpcConnector` con las mismas subredes y el mismo grupo de seguridad, para que el servicio alcance
    el RDS Proxy dentro de la VPC privada.

  Mínimo privilegio (R12.5, R28.3)
    Solo roles con sentencias explícitas (sin políticas administradas). El rol de ejecución concede la extracción de la
    imagen (`ecr:GetAuthorizationToken` sobre `*`, porque la acción no admite recurso; el resto sobre el ARN del
    repositorio), la escritura de logs (Fargate, sobre el grupo de logs de la plantilla) y `ssm:GetParameters` sobre
    exactamente los parámetros SSM que la plantilla entrega al servicio. Salidas de «únicamente»: el rol de instancia
    de App Runner también concede `xray:PutTraceSegments` y `xray:PutTelemetryRecords`, que AWS exige para que la
    observabilidad X-Ray funcione, y su rol de acceso (`build.apprunner.amazonaws.com`) concede además
    `ecr:DescribeImages`, que incluye la política administrada `AWSAppRunnerServicePolicyForECRAccess` (la que
    App Runner indica adjuntar a ese rol). Las cinco acciones de ECR de la política administrada van aquí como
    sentencias propias y, salvo `ecr:GetAuthorizationToken`, sobre el ARN concreto del repositorio (`ImageRepositoryArn`),
    más estricto que la política administrada, que las concede con `Resource: '*'`. El rol de ejecución de Fargate
    no necesita `ecr:DescribeImages` (`AmazonECSTaskExecutionRolePolicy` no la incluye) y no la recibe.

Qué NO hace: no construye la imagen, no escribe secretos, no aloja el monolito (P-8) y no integra el API Gateway
con estos servicios (queda diferido: los endpoints siguen enrutados al monolito). Los permisos que la aplicación
necesite en ejecución (por ejemplo leer el secreto de la base) los agrega el desarrollador.

Solo biblioteca estándar (Python 3.9+).
"""

import unicodedata
from typing import Any, Dict, Iterable, List, Mapping

# Advertencia de revisión profesional (R28.4, D-2, D-18). Es una copia del bloque común que llevan los scripts de
# los Skills: cada Skill es independiente (no importa código de otro Skill ni de las pruebas) y una prueba
# comprueba que las copias entre los marcadores coinciden. Va como primer comentario de cada plantilla YAML.
# BEGIN common:professional-review
PROFESSIONAL_REVIEW_WARNING = (
    "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. "
    "Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de "
    "IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación."
)
# END common:professional-review

FARGATE = "fargate"
APP_RUNNER = "app_runner"

#: Destinos de cómputo que genera este módulo, en el orden en que se escriben.
COMPUTE_TARGETS = (FARGATE, APP_RUNNER)

#: Ruta de cada plantilla bajo el directorio de salida del Skill (design.md, «Skill 03 / Contrato»).
COMPUTE_TEMPLATE_FILES: Dict[str, str] = {
    FARGATE: "compute/template-fargate.yaml",
    APP_RUNNER: "compute/template-app-runner.yaml",
}


# ---------------------------------------------------------------------------
# Plantilla de Fargate
# ---------------------------------------------------------------------------

_FARGATE_BODY = r"""AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: 'ECS Fargate con un NLB interno para los endpoints con compute_target = fargate - Skill 03'

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'
    Description: 'Nombre del ambiente (el mismo de template-vpc.yaml)'
    AllowedPattern: '[a-zA-Z]([a-zA-Z0-9-]*[a-zA-Z0-9])?'
    MaxLength: 16
    ConstraintDescription: 'Letras, numeros y guiones; empieza con una letra, no termina en guion y tiene hasta 16 caracteres'

  ImageUri:
    Type: String
    Description: 'URI de la imagen del contenedor en ECR, con etiqueta o digest. Sin valor por defecto: el Skill no construye ni publica la imagen'

  ImageRepositoryArn:
    Type: String
    Description: 'ARN del repositorio de ECR que contiene la imagen. El rol de ejecucion solo puede leer ese repositorio. Sin valor por defecto'
    AllowedPattern: 'arn:aws[a-z-]*:ecr:[a-z0-9-]+:[0-9]{12}:repository/.+'
    ConstraintDescription: 'El ARN de un repositorio de ECR, por ejemplo arn:aws:ecr:<region>:<cuenta>:repository/<nombre>'

  ContainerPort:
    Type: Number
    MinValue: 1
    MaxValue: 65535
    Description: 'Puerto en el que escucha el contenedor; el NLB escucha en el mismo puerto. Sin valor por defecto: depende de la imagen'

  DesiredCount:
    Type: Number
    Default: 1
    MinValue: 1
    Description: 'Cantidad de tareas del servicio'

  TaskCpu:
    Type: String
    Default: '256'
    AllowedValues: ['256', '512', '1024', '2048', '4096']
    Description: 'Unidades de CPU de la tarea Fargate'

  TaskMemory:
    Type: String
    Default: '512'
    AllowedPattern: '[0-9]+'
    Description: 'Memoria de la tarea Fargate en MiB; debe ser una combinacion valida con TaskCpu'

  LogRetentionInDays:
    Type: Number
    Default: 30
    AllowedValues: [7, 14, 30, 60, 90, 180, 365]
    Description: 'Dias de retencion del grupo de logs del contenedor'

  VPCId:
    Type: AWS::EC2::VPC::Id
    Description: 'Salida <entorno>-VPCId de template-vpc.yaml (Skill 02)'

  VpcCidr:
    Type: String
    Default: '10.0.0.0/16'
    Description: 'CIDR /16 de la VPC; el mismo valor de VpcCidr de template-vpc.yaml. Solo desde este rango se admite trafico hacia el contenedor'
    AllowedPattern: '(\d{1,3}\.){3}\d{1,3}/16'
    ConstraintDescription: 'Un CIDR IPv4 /16, por ejemplo 10.0.0.0/16'

  PrivateSubnet1:
    Type: AWS::EC2::Subnet::Id
    Description: 'Salida <entorno>-PrivateSubnet1 de template-vpc.yaml (Skill 02)'

  PrivateSubnet2:
    Type: AWS::EC2::Subnet::Id
    Description: 'Salida <entorno>-PrivateSubnet2 de template-vpc.yaml (Skill 02)'

  LambdaSG:
    Type: AWS::EC2::SecurityGroup::Id
    Description: 'Salida <entorno>-LambdaSG de template-vpc.yaml (Skill 02): el grupo con acceso al RDS Proxy'

Resources:
  Cluster:
    Type: AWS::ECS::Cluster
    Properties:
      ClusterName: !Sub '${EnvironmentName}-fargate'
      Tags:
        - Key: ManagedBy
          Value: 'Skill-03-Strangler'

  # Grupo de logs concreto: el rol de ejecucion solo puede escribir en este.
  LogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: !Sub '/ecs/${EnvironmentName}-fargate'
      RetentionInDays: !Ref LogRetentionInDays

  # Rol de ejecucion (el que usa ECS para arrancar la tarea): solo extraccion de la imagen, escritura de logs y
  # lectura de los parametros SSM que la tarea recibe en Secrets. Sin politicas administradas.
  # ecr:GetAuthorizationToken no admite permisos a nivel de recurso (Resource '*'); las demas acciones de ECR
  # se limitan al repositorio. Los permisos que la aplicacion necesite en ejecucion (por ejemplo leer el secreto
  # de la base de datos) los agrega el desarrollador en un rol de tarea propio.
  TaskExecutionRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: ecs-tasks.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: ExecutionAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: EcrAuthorization
                Effect: Allow
                Action: ecr:GetAuthorizationToken
                Resource: '*'
              - Sid: EcrImagePull
                Effect: Allow
                Action:
                  - ecr:BatchCheckLayerAvailability
                  - ecr:BatchGetImage
                  - ecr:GetDownloadUrlForLayer
                Resource: !Ref ImageRepositoryArn
              - Sid: LogsWrite
                Effect: Allow
                Action:
                  - logs:CreateLogStream
                  - logs:PutLogEvents
                Resource: !GetAtt LogGroup.Arn
              - Sid: SsmRead
                Effect: Allow
                Action: ssm:GetParameters
                Resource:
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/proxy-endpoint'
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/name'
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/secret-arn'
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/port'

  TaskDefinition:
    Type: AWS::ECS::TaskDefinition
    Properties:
      Family: !Sub '${EnvironmentName}-fargate'
      Cpu: !Ref TaskCpu
      Memory: !Ref TaskMemory
      NetworkMode: awsvpc
      RequiresCompatibilities:
        - FARGATE
      ExecutionRoleArn: !GetAtt TaskExecutionRole.Arn
      ContainerDefinitions:
        - Name: app
          Image: !Ref ImageUri
          Essential: true
          PortMappings:
            - ContainerPort: !Ref ContainerPort
              Protocol: tcp
          Environment:
            - Name: ENVIRONMENT
              Value: !Ref EnvironmentName
          # Parametros SSM de template-ssm.yaml (Skill 02). Son referencias a la base de datos, no contrasenas:
          # DB_SECRET_ARN es el ARN del secreto, no su contenido.
          Secrets:
            - Name: DB_PROXY_ENDPOINT
              ValueFrom: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/proxy-endpoint'
            - Name: DB_NAME
              ValueFrom: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/name'
            - Name: DB_SECRET_ARN
              ValueFrom: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/secret-arn'
            - Name: DB_PORT
              ValueFrom: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/port'
          LogConfiguration:
            LogDriver: awslogs
            Options:
              awslogs-group: !Ref LogGroup
              awslogs-region: !Ref AWS::Region
              awslogs-stream-prefix: app

  # LambdaSG (RDS Proxy) no tiene reglas de entrada, de modo que el servicio no recibiria ni las comprobaciones de
  # salud del NLB. Este grupo admite solo el puerto del contenedor y solo desde la VPC; LambdaSG se conserva para
  # que el servicio alcance el RDS Proxy.
  ServiceSecurityGroup:
    Type: AWS::EC2::SecurityGroup
    Properties:
      GroupDescription: 'Admite trafico TCP del NLB interno hacia el puerto del contenedor'
      VpcId: !Ref VPCId
      SecurityGroupIngress:
        - IpProtocol: tcp
          FromPort: !Ref ContainerPort
          ToPort: !Ref ContainerPort
          CidrIp: !Ref VpcCidr
          Description: 'Trafico y comprobaciones de salud del NLB interno dentro de la VPC'
      Tags:
        - Key: Name
          Value: !Sub '${EnvironmentName}-fargate-sg'
        - Key: ManagedBy
          Value: 'Skill-03-Strangler'

  # Balanceador interno propio y minimo: ECS rechaza al crear el servicio un grupo de destino que no esta asociado
  # a un balanceador. Lo usara un VPC Link del API Gateway; esa integracion no la genera este Skill.
  LoadBalancer:
    Type: AWS::ElasticLoadBalancingV2::LoadBalancer
    Properties:
      Name: !Sub '${EnvironmentName}-fargate-nlb'
      Type: network
      Scheme: internal
      Subnets:
        - !Ref PrivateSubnet1
        - !Ref PrivateSubnet2
      Tags:
        - Key: ManagedBy
          Value: 'Skill-03-Strangler'

  TargetGroup:
    Type: AWS::ElasticLoadBalancingV2::TargetGroup
    Properties:
      Name: !Sub '${EnvironmentName}-fargate-tg'
      Port: !Ref ContainerPort
      Protocol: TCP
      TargetType: ip
      VpcId: !Ref VPCId
      HealthCheckEnabled: true
      HealthCheckProtocol: TCP
      HealthCheckIntervalSeconds: 30
      Tags:
        - Key: ManagedBy
          Value: 'Skill-03-Strangler'

  Listener:
    Type: AWS::ElasticLoadBalancingV2::Listener
    Properties:
      LoadBalancerArn: !Ref LoadBalancer
      Port: !Ref ContainerPort
      Protocol: TCP
      DefaultActions:
        - Type: forward
          TargetGroupArn: !Ref TargetGroup

  Service:
    Type: AWS::ECS::Service
    DependsOn: Listener
    Properties:
      ServiceName: !Sub '${EnvironmentName}-fargate'
      Cluster: !Ref Cluster
      TaskDefinition: !Ref TaskDefinition
      DesiredCount: !Ref DesiredCount
      LaunchType: FARGATE
      HealthCheckGracePeriodSeconds: 60
      DeploymentConfiguration:
        DeploymentCircuitBreaker:
          Enable: true
          Rollback: true
      NetworkConfiguration:
        AwsvpcConfiguration:
          AssignPublicIp: DISABLED
          Subnets:
            - !Ref PrivateSubnet1
            - !Ref PrivateSubnet2
          SecurityGroups:
            - !Ref LambdaSG
            - !Ref ServiceSecurityGroup
      LoadBalancers:
        - ContainerName: app
          ContainerPort: !Ref ContainerPort
          TargetGroupArn: !Ref TargetGroup

Outputs:
  FargateLoadBalancerDns:
    Description: 'DNS del NLB interno del servicio Fargate'
    Value: !GetAtt LoadBalancer.DNSName
    Export:
      Name: !Sub '${EnvironmentName}-FargateLoadBalancerDns'

  FargateLoadBalancerArn:
    Description: 'ARN del NLB interno del servicio Fargate (destino de un VPC Link del API Gateway)'
    Value: !Ref LoadBalancer
    Export:
      Name: !Sub '${EnvironmentName}-FargateLoadBalancerArn'
"""


# ---------------------------------------------------------------------------
# Plantilla de App Runner
# ---------------------------------------------------------------------------

_APP_RUNNER_BODY = r"""AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: 'AWS App Runner para los endpoints con compute_target = app_runner - Skill 03'

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'
    Description: 'Nombre del ambiente (el mismo de template-vpc.yaml)'
    AllowedPattern: '[a-zA-Z]([a-zA-Z0-9-]*[a-zA-Z0-9])?'
    MaxLength: 16
    ConstraintDescription: 'Letras, numeros y guiones; empieza con una letra, no termina en guion y tiene hasta 16 caracteres'

  ImageUri:
    Type: String
    Description: 'URI de la imagen del contenedor en ECR (repositorio privado), con etiqueta o digest. Sin valor por defecto: el Skill no construye ni publica la imagen'

  ImageRepositoryArn:
    Type: String
    Description: 'ARN del repositorio de ECR que contiene la imagen. El rol de acceso solo puede leer ese repositorio. Sin valor por defecto'
    AllowedPattern: 'arn:aws[a-z-]*:ecr:[a-z0-9-]+:[0-9]{12}:repository/.+'
    ConstraintDescription: 'El ARN de un repositorio de ECR, por ejemplo arn:aws:ecr:<region>:<cuenta>:repository/<nombre>'

  ContainerPort:
    Type: Number
    MinValue: 1
    MaxValue: 65535
    Description: 'Puerto en el que escucha el contenedor. Sin valor por defecto: depende de la imagen'

  PrivateSubnet1:
    Type: AWS::EC2::Subnet::Id
    Description: 'Salida <entorno>-PrivateSubnet1 de template-vpc.yaml (Skill 02)'

  PrivateSubnet2:
    Type: AWS::EC2::Subnet::Id
    Description: 'Salida <entorno>-PrivateSubnet2 de template-vpc.yaml (Skill 02)'

  LambdaSG:
    Type: AWS::EC2::SecurityGroup::Id
    Description: 'Salida <entorno>-LambdaSG de template-vpc.yaml (Skill 02): el grupo con acceso al RDS Proxy'

Resources:
  # Rol de acceso (lo asume App Runner para extraer la imagen de un ECR privado): solo extraccion de la imagen.
  # Las cinco acciones de ECR son las de la politica administrada AWSAppRunnerServicePolicyForECRAccess (la que App
  # Runner indica adjuntar a este rol), escritas aqui como sentencias propias sin adjuntar esa politica. Esta plantilla
  # limita cuatro de ellas al ARN del repositorio (ImageRepositoryArn), mas estricto que la politica administrada,
  # que las concede todas con Resource '*'. Solo ecr:GetAuthorizationToken queda en '*': no admite permisos a nivel
  # de recurso. ecr:DescribeImages es exclusiva de este rol: sin ella App Runner podria no resolver la imagen al
  # crear el servicio; el rol de ejecucion de Fargate no la necesita. Sin politicas administradas.
  AccessRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: build.apprunner.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: EcrImagePull
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: EcrAuthorization
                Effect: Allow
                Action: ecr:GetAuthorizationToken
                Resource: '*'
              - Sid: EcrImagePull
                Effect: Allow
                Action:
                  - ecr:BatchCheckLayerAvailability
                  - ecr:BatchGetImage
                  - ecr:DescribeImages
                  - ecr:GetDownloadUrlForLayer
                Resource: !Ref ImageRepositoryArn

  # Rol de instancia (lo asume el contenedor en ejecucion): lectura de los parametros SSM que el servicio recibe
  # en RuntimeEnvironmentSecrets. Excepcion unica al «solo extraccion de imagen, logs y SSM» de R12.5: AWS exige
  # xray:PutTraceSegments y xray:PutTelemetryRecords en el rol de instancia para que la observabilidad X-Ray
  # funcione; ninguna de las dos acciones admite permisos a nivel de recurso (Resource '*'). Los permisos que la
  # aplicacion necesite ademas (por ejemplo leer el secreto de la base de datos) los agrega el desarrollador.
  InstanceRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: tasks.apprunner.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: RuntimeAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: SsmRead
                Effect: Allow
                Action: ssm:GetParameters
                Resource:
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/proxy-endpoint'
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/name'
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/secret-arn'
                  - !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/port'
              - Sid: XrayWrite
                Effect: Allow
                Action:
                  - xray:PutTelemetryRecords
                  - xray:PutTraceSegments
                Resource: '*'

  Observability:
    Type: AWS::AppRunner::ObservabilityConfiguration
    Properties:
      ObservabilityConfigurationName: !Sub '${EnvironmentName}-app-runner-obs'
      TraceConfiguration:
        Vendor: AWSXRAY

  # App Runner no llega a recursos de una VPC privada sin un conector: las consultas del servicio al RDS Proxy
  # salen por estas subredes y con LambdaSG, el grupo que el RDS Proxy admite.
  VpcConnector:
    Type: AWS::AppRunner::VpcConnector
    Properties:
      VpcConnectorName: !Sub '${EnvironmentName}-app-runner-vpc'
      Subnets:
        - !Ref PrivateSubnet1
        - !Ref PrivateSubnet2
      SecurityGroups:
        - !Ref LambdaSG

  Service:
    Type: AWS::AppRunner::Service
    Properties:
      ServiceName: !Sub '${EnvironmentName}-app-runner'
      SourceConfiguration:
        AutoDeploymentsEnabled: false
        AuthenticationConfiguration:
          AccessRoleArn: !GetAtt AccessRole.Arn
        ImageRepository:
          ImageIdentifier: !Ref ImageUri
          ImageRepositoryType: ECR
          ImageConfiguration:
            Port: !Ref ContainerPort
            RuntimeEnvironmentVariables:
              - Name: ENVIRONMENT
                Value: !Ref EnvironmentName
            # Parametros SSM de template-ssm.yaml (Skill 02). Son referencias a la base de datos, no contrasenas:
            # DB_SECRET_ARN es el ARN del secreto, no su contenido.
            RuntimeEnvironmentSecrets:
              - Name: DB_PROXY_ENDPOINT
                Value: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/proxy-endpoint'
              - Name: DB_NAME
                Value: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/name'
              - Name: DB_SECRET_ARN
                Value: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/secret-arn'
              - Name: DB_PORT
                Value: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter/${EnvironmentName}/db/port'
      InstanceConfiguration:
        InstanceRoleArn: !GetAtt InstanceRole.Arn
      NetworkConfiguration:
        EgressConfiguration:
          EgressType: VPC
          VpcConnectorArn: !GetAtt VpcConnector.VpcConnectorArn
        IngressConfiguration:
          IsPubliclyAccessible: true
      ObservabilityConfiguration:
        ObservabilityEnabled: true
        ObservabilityConfigurationArn: !GetAtt Observability.ObservabilityConfigurationArn

Outputs:
  AppRunnerServiceUrl:
    Description: 'Dominio por defecto del servicio de App Runner (sin esquema)'
    Value: !GetAtt Service.ServiceUrl

  AppRunnerServiceArn:
    Description: 'ARN del servicio de App Runner'
    Value: !GetAtt Service.ServiceArn
"""


# ---------------------------------------------------------------------------
# === ComputeTemplateBuilder ===
# ---------------------------------------------------------------------------

def _endpoints(manifest: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    """Endpoints del manifiesto con el nombre de su módulo, en el orden del manifiesto."""
    for module in manifest.get("modules") or []:
        if not isinstance(module, Mapping):
            continue
        for endpoint in module.get("endpoints") or []:
            if isinstance(endpoint, Mapping):
                yield {**endpoint, "_module": module.get("name")}


def _comment_text(value: Any) -> str:
    """
    Texto de una sola línea apto para un comentario YAML. Los valores del manifiesto son datos: un salto de línea
    o un carácter de control no debe permitir que el texto salga del comentario y se lea como YAML.
    """
    text = "".join(
        "?" if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp") else char for char in str(value)
    )
    return " ".join(text.split())[:200]


def _endpoint_comment(manifest: Mapping[str, Any], target: str) -> List[str]:
    """Líneas de comentario con los endpoints del manifiesto cuyo destino es `target`."""
    selected = [endpoint for endpoint in _endpoints(manifest) if endpoint.get("compute_target") == target]
    lines = [f"# Endpoints del manifiesto con compute_target = {target} ({len(selected)}):"]
    for endpoint in selected:
        detail = f"módulo {_comment_text(endpoint.get('_module'))}"
        rule = endpoint.get("compute_target_rule")
        if rule:
            detail += f", regla {_comment_text(rule)}"
        lines.append(
            f"#   - {_comment_text(endpoint.get('method'))} {_comment_text(endpoint.get('path'))} ({detail})")
    return lines


def _render(manifest: Mapping[str, Any], target: str, title: str, notes: List[str], body: str) -> str:
    """Advertencia de revisión profesional, encabezado explicativo, endpoints del manifiesto y cuerpo de la plantilla."""
    header = [f"# {PROFESSIONAL_REVIEW_WARNING}", "#", f"# {title}"]
    header += [f"# {note}" for note in notes]
    header += ["#"] + _endpoint_comment(manifest, target)
    return "\n".join(header) + "\n" + body


class ComputeTemplateBuilder:
    """
    Genera las plantillas de Fargate y de App Runner (R12.1 y R12.2) y el aviso de omisión (R12.3).

    Todos los métodos son estáticos y puros: reciben el manifiesto ya cargado y devuelven texto. Escribir el archivo
    (en `COMPUTE_TEMPLATE_FILES[destino]`) y decidir si hace falta es cosa de `main`, que consulta `targets`.
    """

    @staticmethod
    def targets(manifest: Mapping[str, Any]) -> List[str]:
        """Destinos de `COMPUTE_TARGETS` con al menos un endpoint en el manifiesto, en el orden de esa tupla."""
        present = {endpoint.get("compute_target") for endpoint in _endpoints(manifest)}
        return [target for target in COMPUTE_TARGETS if target in present]

    @staticmethod
    def fargate(manifest: Mapping[str, Any]) -> str:
        """Texto de `compute/template-fargate.yaml`: clúster ECS, tarea, servicio Fargate, NLB interno, grupo de destino y logs."""
        return _render(
            manifest, FARGATE,
            "Plantilla de ECS Fargate - Skill 03 (Strangler Fig).",
            [
                "Despliegue: primero template-vpc.yaml y template-ssm.yaml del Skill 02; los parámetros VPCId,",
                "PrivateSubnet1, PrivateSubnet2 y LambdaSG toman los valores de las salidas <entorno>-VPCId,",
                "<entorno>-PrivateSubnet1, <entorno>-PrivateSubnet2 y <entorno>-LambdaSG de esa plantilla.",
                "ImageUri, ImageRepositoryArn y ContainerPort no tienen valor por defecto: el Skill no construye la imagen.",
                "La integración del API Gateway con este servicio no la genera el Skill: los endpoints siguen enrutados",
                "al monolito y se enrutan cambiando MonolithURL (un VPC Link puede apuntar al NLB que exporta esta plantilla).",
            ],
            _FARGATE_BODY,
        )

    @staticmethod
    def app_runner(manifest: Mapping[str, Any]) -> str:
        """Texto de `compute/template-app-runner.yaml`: servicio de App Runner con observabilidad X-Ray y conector de VPC."""
        return _render(
            manifest, APP_RUNNER,
            "Plantilla de AWS App Runner - Skill 03 (Strangler Fig).",
            [
                "Despliegue: primero template-vpc.yaml y template-ssm.yaml del Skill 02; los parámetros PrivateSubnet1,",
                "PrivateSubnet2 y LambdaSG toman los valores de las salidas <entorno>-PrivateSubnet1,",
                "<entorno>-PrivateSubnet2 y <entorno>-LambdaSG de esa plantilla.",
                "ImageUri, ImageRepositoryArn y ContainerPort no tienen valor por defecto: el Skill no construye la imagen.",
                "El servicio es público (IsPubliclyAccessible: true) porque App Runner se asigna a módulos de solo lectura públicos.",
                "La integración del API Gateway con este servicio no la genera el Skill: los endpoints siguen enrutados",
                "al monolito y se enrutan cambiando MonolithURL.",
            ],
            _APP_RUNNER_BODY,
        )

    @staticmethod
    def omitted_notice(manifest: Mapping[str, Any]) -> str:
        """
        Aviso de omisión de R12.3, para la consola y para la guía: texto de una sola línea sin salto final cuando el
        manifiesto no tiene endpoints `fargate` ni `app_runner`, y cadena vacía si tiene alguno de los dos.
        """
        if ComputeTemplateBuilder.targets(manifest):
            return ""
        return (
            "Ningún endpoint del manifiesto requiere Fargate ni App Runner (0 endpoints con "
            "compute_target = fargate o app_runner): se omiten "
            f"{COMPUTE_TEMPLATE_FILES[FARGATE]} y {COMPUTE_TEMPLATE_FILES[APP_RUNNER]}."
        )
